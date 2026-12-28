// PDF'yi sayfa sayfa okur: metin katmanı varsa PDFKit ile alır, yoksa (taranmış sayfa) sayfayı
// görüntüye çevirip macOS Vision ile Türkçe OCR yapar. Çıktı: [{"sayfa":1,"yontem":"metin|ocr","metin":"..."}]
// Derleme: swiftc -O araclar/pdf_ocr.swift -o araclar/pdf_ocr
// Kullanım: araclar/pdf_ocr girdi.pdf > cikti.json
import Foundation
import PDFKit
import Vision

guard CommandLine.arguments.count >= 2, let doc = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1])) else {
    FileHandle.standardError.write("PDF açılamadı\n".data(using: .utf8)!)
    exit(1)
}
let esik = 80   // bu kadar karakterden azsa sayfa taranmış sayılır

func ocr(_ sayfa: PDFPage) -> String {
    let kutu = sayfa.bounds(for: .mediaBox)
    let olcek: CGFloat = 2.5   // ~180 dpi: küçük punto tablolar için yeterli
    let w = Int(kutu.width * olcek), h = Int(kutu.height * olcek)
    guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                              space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
    else { return "" }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
    ctx.scaleBy(x: olcek, y: olcek)
    sayfa.draw(with: .mediaBox, to: ctx)
    guard let resim = ctx.makeImage() else { return "" }
    let istek = VNRecognizeTextRequest()
    istek.recognitionLevel = .accurate
    istek.recognitionLanguages = ["tr-TR", "en-US"]
    istek.usesLanguageCorrection = true
    try? VNImageRequestHandler(cgImage: resim, options: [:]).perform([istek])
    // Vision satırları yukarıdan aşağı döndürür; aynı satırdaki parçaları birleştirir
    let gozlemler = (istek.results ?? []).sorted {
        abs($0.boundingBox.midY - $1.boundingBox.midY) > 0.01 ? $0.boundingBox.midY > $1.boundingBox.midY
                                                              : $0.boundingBox.minX < $1.boundingBox.minX
    }
    var satirlar: [String] = []
    var sonY: CGFloat = -1
    for g in gozlemler {
        guard let metin = g.topCandidates(1).first?.string else { continue }
        if sonY >= 0 && abs(g.boundingBox.midY - sonY) < 0.01, let son = satirlar.popLast() {
            satirlar.append(son + "  " + metin)
        } else {
            satirlar.append(metin)
        }
        sonY = g.boundingBox.midY
    }
    return satirlar.joined(separator: "\n")
}

var sonuc: [[String: Any]] = []
for i in 0..<doc.pageCount {
    guard let sayfa = doc.page(at: i) else { continue }
    let metin = (sayfa.string ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    if metin.count >= esik {
        sonuc.append(["sayfa": i + 1, "yontem": "metin", "metin": metin])
    } else {
        sonuc.append(["sayfa": i + 1, "yontem": "ocr", "metin": ocr(sayfa)])
    }
}
let veri = try! JSONSerialization.data(withJSONObject: sonuc, options: [])
FileHandle.standardOutput.write(veri)
