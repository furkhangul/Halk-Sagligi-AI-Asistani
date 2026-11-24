<div align="center">

<img src="docs/gorseller/karsilama.png" alt="Halk Sağlığı Asistanı karşılama ekranı" width="100%">

# Halk Sağlığı AI Asistanı

**Tamamen bilgisayarınızda çalışan, internet gerektirmeyen, kendi dokümanlarınızla beslenebilen halk sağlığı asistanı.**

![Ollama](https://img.shields.io/badge/Ollama-yerel%20LLM-0f1c18?style=flat-square)
![Model](https://img.shields.io/badge/Gemma%204-E4B%20QAT-10b981?style=flat-square)
![RAG](https://img.shields.io/badge/RAG-bge--m3-0e7490?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.9%2B-3776ab?style=flat-square)
![Platform](https://img.shields.io/badge/macOS-Apple%20Silicon-555?style=flat-square)
![Gizlilik](https://img.shields.io/badge/veri-bilgisayardan%20%C3%A7%C4%B1kmaz-16a34a?style=flat-square)

</div>

---

## İçindekiler
- [Özellikler](#özellikler)
- [Ekran görüntüleri](#ekran-görüntüleri)
- [Nasıl çalışır?](#nasıl-çalışır)
- [Kurulum](#kurulum)
- [Kullanım](#kullanım)
- [Kendi dokümanlarınızı ekleyin](#kendi-dokümanlarınızı-ekleyin)
- [Özelleştirme](#özelleştirme)
- [Model seçimi ve performans](#model-seçimi-ve-performans)
- [Proje yapısı](#proje-yapısı)
- [Güvenlik ilkeleri](#güvenlik-ilkeleri)

## Özellikler

| | |
|---|---|
| 🔒 **Tamamen yerel** | Model, dokümanlar ve sohbet geçmişi bilgisayarınızda kalır. İnternet gerekmez. |
| 📚 **Doküman destekli cevaplar (RAG)** | `dokumanlar/` klasörüne koyduğunuz PDF, Word, TXT ve MD dosyalarından ilgili bölümleri bulur, cevabı onlara dayandırır ve kaynağı gösterir. |
| 🩺 **Halk sağlığına özel sistem prompt'u** | Kanıta dayalı, sade dilde, kısa cevaplar. Tanı koymaz, ilaç dozu önermez. |
| 🚨 **Acil durum algılama** | Göğüs ağrısı, zehirlenme gibi durumlarda cevap "112'yi arayın" uyarısıyla başlar. Arayüz bunu kırmızı bir kutu ve arama düğmesiyle gösterir. |
| ⚡ **Hızlı** | 16 GB RAM'li bir M1'de cevaplar ~10–25 saniyede gelir ve yazıldıkça ekrana akar. |
| 💬 **Modern arayüz** | Sohbet geçmişi, arama, açık/koyu tema, mobil uyum, kopyala/yeniden oluştur, tablo ve liste biçimlendirmesi. |

## Ekran görüntüleri

<table>
  <tr>
    <td width="50%"><img src="docs/gorseller/sohbet-acik.png" alt="Açık tema sohbet ekranı"></td>
    <td width="50%"><img src="docs/gorseller/sohbet-koyu.png" alt="Koyu tema sohbet ekranı"></td>
  </tr>
  <tr>
    <td align="center"><b>Açık tema</b>: acil durum uyarısı ve biçimli cevap</td>
    <td align="center"><b>Koyu tema</b></td>
  </tr>
</table>

<table>
  <tr>
    <td width="25%"><img src="docs/gorseller/mobil-karsilama.png" alt="Mobil karşılama ekranı"></td>
    <td width="25%"><img src="docs/gorseller/mobil.png" alt="Mobil sohbet ekranı"></td>
    <td width="50%"><img src="docs/gorseller/dokumanlar.png" alt="Bilgi kaynakları penceresi"></td>
  </tr>
  <tr>
    <td align="center" colspan="2"><b>Mobil görünüm</b></td>
    <td align="center"><b>Bilgi kaynakları</b> penceresi</td>
  </tr>
</table>

> Ekran görüntülerindeki cevapların tamamı modelin gerçek çıktısıdır; düzenlenmemiştir.

## Nasıl çalışır?

<img src="docs/gorseller/mimari.svg" alt="Mimari şema: Web arayüzü, RAG sunucusu, vektör indeksi ve Ollama" width="100%">

1. **Soru** tarayıcıdaki arayüzden yerel sunucuya (`app.py`) gelir.
2. Sunucu soruyu **bge-m3** ile vektöre çevirir ve doküman indeksinde en benzer **5 parçayı** bulur (alaka eşiği: 0,45).
3. Bulunan parçalar soruyla birlikte, sistem prompt'u gömülü **`halk-sagligi`** modeline gönderilir.
4. Cevap **akış hâlinde** arayüze gelir; kullanılan dokümanlar cevabın altında etiket olarak görünür.

Sunucu yalnızca Python standart kütüphanesini kullanır. PDF ve Word okumak için `pypdf` ve `python-docx` gerekir. Arayüz tek bir HTML dosyasıdır, hiçbir dış kütüphane ya da font yüklemez.

## Kurulum

**Gereksinimler:** macOS (Apple Silicon önerilir), en az 16 GB RAM, ~10 GB boş disk, Python 3.9+

```bash
# 1) Ollama'yı kurun: https://ollama.com/download  (Uygulamalar klasörüne sürükleyip açın)

# 2) Projeyi indirin
git clone https://github.com/furkhangul/Halk-Sagligi-AI-Asistani.git
cd Halk-Sagligi-AI-Asistani

# 3) Modelleri indirip asistanı oluşturun (~7,5 GB indirme)
./kurulum.command
```

`kurulum.command` şunları yapar:
1. Ana modeli (`gemma4:e4b-it-qat`) ve arama modelini (`bge-m3`) indirir.
2. `sistem_prompt.txt` ve parametrelerden bir `Modelfile` üretip **`halk-sagligi`** modelini oluşturur.
3. PDF/Word okumak için `.venv` içine `pypdf` ve `python-docx` kurar.

> İndirme sırasında bağlantı koparsa komutu tekrar çalıştırın, kaldığı yerden devam eder.

## Kullanım

```bash
./baslat.command          # tarayıcıda http://localhost:8765 açılır
```

Finder'da `baslat.command` dosyasına çift tıklamak da yeterlidir. macOS "açılamıyor" derse dosyaya sağ tıklayıp **Aç**'ı seçin.

| Kısayol | İşlev |
|---|---|
| <kbd>Enter</kbd> / <kbd>⇧ Enter</kbd> | Gönder / yeni satır |
| <kbd>⌘ K</kbd> | Yeni sohbet |
| <kbd>Esc</kbd> | Cevabı durdur |
| <kbd>/</kbd> | Yazma alanına odaklan |

Terminalden doğrudan sohbet etmek için `ollama run halk-sagligi` komutunu kullanabilirsiniz. Bu yolla sistem prompt'u geçerli olur, dokümanlar kullanılmaz.

## Kendi dokümanlarınızı ekleyin

1. Sağlık Bakanlığı rehberleri, aşı takvimi, DSÖ raporları, kurum prosedürleri gibi dosyaları **`dokumanlar/`** klasörüne koyun (`.pdf`, `.docx`, `.txt`, `.md`; alt klasörler de olur).
2. Arayüzde **Bilgi kaynakları → Dokümanları yenile**'ye basın.

Yalnızca yeni ya da değişen dosyalar yeniden indekslenir. Taranmış (resim olarak kaydedilmiş) PDF'lerden metin okunamaz.

> 💡 Aşı takvimi, tarama yaşları ve mevzuat gibi **kesin bilgiler** için resmi dokümanları eklemeniz önerilir. Model bunları ezberden verirken yanılabilir; dokümanda olduğunda doğru bilgiyi kaynağıyla verir.

`dokumanlar/` içeriği `.gitignore` ile repodan hariç tutulur, kurumsal belgeleriniz GitHub'a gitmez.

## Özelleştirme

**Sistem prompt'u:** `sistem_prompt.txt` dosyasını düzenleyip `./kurulum.command` komutunu tekrar çalıştırın. Modeller yeniden inmez.

**`ayarlar.json`:**

| Ayar | Varsayılan | Açıklama |
|---|---|---|
| `base_model` | `gemma4:e4b-it-qat` | Asistanın dayandığı model (değiştirince `kurulum.command` çalıştırın) |
| `embed_model` | `bge-m3` | Doküman arama modeli |
| `top_k` | `5` | Her soruda kullanılacak doküman parçası sayısı |
| `min_score` | `0.45` | Alaka eşiği (0–1). Düşürürseniz daha çok, ama daha alakasız parça gelir |
| `think` | `false` | Modelin gizli "düşünme" adımı. Açınca zor sorularda biraz daha dikkatli olur, ~3,5 kat yavaşlar |
| `keep_alive` | `"60m"` | Modelin bellekte kalma süresi |
| `port` | `8765` | Arayüzün çalıştığı port |

## Model seçimi ve performans

16 GB RAM'li Apple M1 üzerinde ölçülmüştür:

| Model | Boyut | Üretim hızı | Tipik cevap | Not |
|---|---|---|---|---|
| **`gemma4:e4b-it-qat`** ✅ | 6,1 GB | ~10 token/sn | **10–25 sn** | Varsayılan: hız ve kalite dengesi |
| `gemma4:12b-it-qat` | 7,2 GB | ~3 token/sn | ~7,5 dk (ölçülen) | Daha bilgili, ama 16 GB'ta diske taşar (swap) |
| `gemma4:e2b-it-qat` | 4,3 GB | (ölçülmedi) | | Daha hafif |
| `qwen3.5:9b` | 6,6 GB | (ölçülmedi) | | Alternatif |

Hız için yapılan ayarlar:
- **Gizli düşünme adımı kapalı:** Tek başına ~3,5 kat hızlandırdı (92,7 sn → 25,4 sn).
- **Kısa cevap kuralı:** En fazla ~120 kelime.
- **Model bellekte tutuluyor:** 60 dakika boyunca yeniden yükleme beklemesi olmuyor.
- **Ön yükleme:** Uygulama açılırken model hazırlanıyor, ilk soru beklemiyor.

26B/31B modeller 16 GB RAM'de çalışmaz. Apple'a özel MLX sürümleri bu boyuttaki modellerde daha büyük olduğu için tercih edilmedi.

## Proje yapısı

```
Halk-Sagligi-AI-Asistani/
├── app.py               # RAG sunucusu: indeksleme, arama, Ollama'ya akış
├── arayuz.html          # Tek dosyalık web arayüzü (dış bağımlılık yok)
├── sistem_prompt.txt    # Asistanın rolü, üslubu ve güvenlik kuralları
├── ayarlar.json         # Model ve arama ayarları
├── kurulum.command      # Modelleri indirir, halk-sagligi modelini oluşturur
├── baslat.command       # Uygulamayı başlatır
├── dokumanlar/          # Kendi dokümanlarınız (repoya dahil edilmez)
└── docs/gorseller/      # README görselleri
```

Kurulumdan sonra oluşan `Modelfile`, `.venv/` ve `veri/indeks.json` dosyaları da repoya dahil edilmez.

## Güvenlik ilkeleri

Asistan sistem prompt'u gereği:
- Kişiye özel **tanı koymaz**, **reçete yazmaz**, **ilaç dozu önermez**; hekime veya eczacıya yönlendirir.
- Acil durumlarda **112**'ye, zehirlenmede **114 Ulusal Zehir Danışma Merkezi**'ne yönlendirir.
- Birinci basamakta **aile hekimini** ve **ALO 184**'ü önerir.
- Kişisel sağlık verisi istemez. Sohbet geçmişi yalnızca kullandığınız tarayıcıda saklanır.

---

<div align="center">

⚠️ **Bilgilendirme amaçlıdır, hekim muayenesinin yerini tutmaz. Acil durumda 112'yi arayın.**

</div>
