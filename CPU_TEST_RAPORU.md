# Halk Sağlığı AI Asistanı — CPU Tabanlı Sunucu Performans, Kalite ve Hazırlık Raporu

**Proje:** [Halk-Sagligi-AI-Asistani](https://github.com/furkhangul/Halk-Sagligi-AI-Asistani) (`main` @ `c711bcb` + yerel OCR/kaynak dizini araçları)  
**Test Tarihi:** 25 Aralık 2026  
**Test Yöntemi:** Ollama `llamacpp` motoru üzerinde `num_gpu = 0` zorlamasıyla **doğrulanmış %100 CPU** ölçümleri + aynı makinede GPU (Metal) baz çizgisi karşılaştırması  
**Test Aracı, Ham Veri ve Çıktılar:**
- Test betiği: `araclar/cpu_test.py` (sunucuda `--skip-gpu` ile doğrudan yeniden çalıştırılabilir)
- Ham ölçüm verisi: `veri/cpu_test_sonuclari.json`
- Word raporu (grafikli): `Halk_Sagligi_AI_CPU_GPU_Test_Raporu.docx`
- PowerPoint sunumu (12 slayt, grafikli): `Halk_Sagligi_AI_CPU_GPU_Sunum.pptx`
- Yüksek çözünürlüklü grafikler (300 DPI): `docs/cpu_test_grafikler/`

---

## 1. Yönetici Özeti (Executive Summary)

Bu rapor, **Halk Sağlığı AI Asistanı** projesinin GPU bulunmayan, **CPU tabanlı bir kurum sunucusunda** çalıştırılabilirliğini, yanıt sürelerini, bellek (RAM) gereksinimlerini, cevap doğruluğunu, büyük doküman arşivindeki ölçeklenebilirliğini ve Linux sunucu uyumluluğunu gerçek ölçümlerle değerlendirmektedir.

### Temel Bulgular ve Karar Önerisi

1. **Varsayılan model (`gemma4:12b-it-qat`, 11.9B) CPU sunucuda doğrulukta lider (%100), ancak hız açısından etkileşimli kullanıma uygun değildir:**
   - **%100 CPU** üzerinde tek bir doküman destekli sorunun tamamlanması ortalama **72,8 sn** (doğrulama hariç **43,0 sn**, soğuk önbellekte **128,8–159 sn**) sürmektedir.
   - Acil durum sorusunda (`Q4_acil`) sistem promptundaki dinamik ek nedeniyle KV-cache kaybı yaşanmış, ilk kelimenin görünmesi (**TTFT**) **58,5 sn**'ye çıkmıştır.
   - `bge-m3` ile birlikte **9,59 GB** Ollama RAM tüketir. 2'den fazla eşzamanlı kullanıcı geldiğinde sunucunun 180 sn kuyruk sınırına ve Cloudflare/Nginx proxy zaman aşımlarına (60–100 sn) takılma riski yüksektir.

2. **CPU tabanlı sunucu için en dengeli önerilen model `gemma4:e4b-it-qat` (7.5B PLE)'dir:**
   - Doküman destekli gerçek RAG sorularında **%100 olgu doğruluğu** ve **%100 doğru kaynak atıfı (`[Kaynak: ...]`)** sağlamış; kod tabanlı kaynak+sayı denetiminden **4/4** tam puan almıştır.
   - `gemma4:12b`'ye kıyasla **3,7× daha hızlıdır**: sıcak önbellekte **TTFT 1,7–2,8 sn**, cevap üretimi **11,5 sn** (14,7–15,0 tok/sn), ikinci geçiş LLM doğrulama dâhil **19,6 sn**'de tamamlanır.
   - Yerleşik **görsel (vision)** desteğine sahiptir (fotoğraflı sorular için ikinci model yüklemeye gerek bırakmaz) ve `bge-m3` ile birlikte yalnızca **7,05 GB** RAM tüketir.

3. **Düşük kaynaklı / yüksek eşzamanlılıklı CPU sunucu alternatifi `gemma4:e2b-it-qat` (4.6B PLE)'dir:**
   - **%100 CPU**'da **27,3–28,4 tok/sn** hızına ulaşır; ilk yanıt **0,6–1,3 sn**, doğrulamasız toplam yanıt **5,5 sn**, LLM doğrulamalı **8,1 sn** sürer (`12B`'den **9× hızlı**).
   - `bge-m3` ile toplam **5,02 GB** RAM harcar, görsel destekler ve doküman sorularında %100 olgu doğruluğu + doğru kaynak atıfı verir; ancak Türkçe üslup rafineliği `e4b`/`12b`'ye göre daha zayıftır.

4. **`bilge-9b-kivilcim` Türkçe token verimliliğinde rakipsizdir (%35,2 daha az token), ancak mevcut prompt/doğrulama hattında kritik uyumluluk sorunları tespit edilmiştir:**
   - Türkçe metni 5,61 karakter/token ile işleyerek (`gemma4`: 3,63 kar/tok) bağlamı çok verimli kullanır ve doğal Türkçe üretir.
   - **Ancak** hiçbir doküman cevabında `[Kaynak: ...]` etiketi üretmemiş (**0/3**), bu durum kod tabanlı sayı denetiminin (`hs/denetim.py`) sessizce atlanmasına yol açmıştır. Ayrıca LLM doğrulayıcı rolünde **0/4** (tüm doğru cevapları hatalı biçimde "desteklenmiyor" işaretleme) vermiş, soğuk prefill süresi **74,0 sn**'ye çıkmış ve `num_ctx=12288`'de en yüksek KV-cache bellek artışını (**+1,30 GB**) göstermiştir. Görsel desteği de yoktur.

5. **RAG ve Uygulama Katmanı CPU'da Son Derece Verimlidir, Ancak 296 Belgelik Büyük Arşivde İndeksleme Süresi ve Linux Uyumluluğu Planlanmalıdır:**
   - 50.000 parçalık (296 gerçek mevzuat belgesine karşılık gelen) ölçekte dahi hibrit arama (**NumPy + Türkçe BM25**) saf CPU'da yalnızca **69,6 ms** sürer; `bge-m3` tek sorgu gömmesi CPU'da **86,3 ms**'dir.
   - Buna karşılık 296 belgenin (~50.138 parça) tamamının CPU'da sıfırdan indekslenmesi `bge-m3` (2,33 parça/sn) ile **~6,0 saat** sürer ve `rag.py`'nin her dosyada tüm `indeks.json` (~290 MB) dosyasını baştan yazması ciddi disk I/O oluşturur.
   - **Kritik Taşınabilirlik Bulgusu:** Projede 3 noktada macOS'a özgü ikili çağrısı (`/usr/bin/sips`, `/usr/bin/textutil`, `veri/pdf_ocr` Swift/Vision) bulunmaktadır; kurum sunucusu **Linux** ise bunların Linux eşdeğerleriyle değiştirilmesi zorunludur.

### GPU vs CPU Kıyaslama Özeti (Aynı Donanım: Apple M1 — `%100 CPU` vs `GPU Metal`, `num_ctx=8192`)

| Model | Prefill CPU / GPU (tok/sn) | Decode CPU / GPU (tok/sn) | Soğuk RAG CPU / GPU | Sıcak RAG CPU / GPU | LLM Verify CPU / GPU |
|---|---:|---:|---:|---:|---:|
| **`gemma4:e2b-it-qat`** | 293 / 472 (1,6×) | 17,8 / 21,2 (1,2×) | 11,9s / 9,0s (1,3×) | 7,8s / 6,3s (1,2×) | 2,5s / 1,5s (1,6×) |
| **`gemma4:e4b-it-qat`** ⭐ | 87 / 211 (2,4×) | 11,4 / 15,2 (1,3×) | 42,3s / 22,2s (1,9×) | 16,1s / 11,3s (1,4×) | 10,6s / 3,8s (2,8×) |
| **`bilge-9b-kivilcim`** | 22 / 64 (2,9×) | 6,5 / 8,0 (1,2×) | 83,3s / 33,0s (2,5×) | 12,3s / 5,2s (2,3×) | 19,7s / 13,3s (1,5×) |
| **`gemma4:12b-it-qat`** | 22 / 44 (2,0×) | 4,6 / 5,8 (1,3×) | 128,8s / 70,4s (1,8×) | 39,8s / 25,5s (1,6×) | 30,1s / 15,7s (1,9×) |
| **`bge-m3` (Embed)** | Tekli: 86,3 / 50,1 ms (1,7×) | 296 belge (~50K parça) | **359 dk (~6,0 sa)** / 144 dk (~2,4 sa) **(2,5×)** | — | — |

![CPU vs GPU RAG ve Doğrulama Süreleri](docs/cpu_test_grafikler/01_cpu_vs_gpu_rag_sure.png)

![CPU vs GPU Prefill ve Decode Hızı](docs/cpu_test_grafikler/02_cpu_vs_gpu_hiz_toks.png)

### Model Karşılaştırma Özeti (%100 CPU, `num_ctx = 8192`, `bge-m3` Dahil)

| Model | Parametre / Nicemleme | Toplam RAM (`+bge-m3`) | Soğuk RAG TTFT | Sıcak RAG TTFT | Üretim Hızı (CPU) | Uçtan Uca Süre (Doğrulamasız) | Uçtan Uca Süre (LLM Doğrulamalı) | Olgu Doğruluğu | `[Kaynak:]` Uyumu | Kod / LLM Doğrulama | Vision | CPU Sunucu Önerisi |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| **`gemma4:e2b-it-qat`** | 4.6B / Q4_0 (PLE) | **5,02 GB** | 8,2 sn | **0,6–1,3 sn** | **27,5 tok/sn** | **5,5 sn** | **8,1 sn** | %100 (dok.) | 3/3 | 4/4 / 1/4 | Var | Düşük CPU / Çoklu kullanıcı |
| **`gemma4:e4b-it-qat`** ⭐ | 7.5B / Q4_0 (PLE) | **7,05 GB** | 27,5 sn | **1,7–2,8 sn** | **14,7 tok/sn** | **11,5 sn** | **19,6 sn** | **%100 (dok.)** | **3/3** | **4/4** / 1/4* | **Var** | **En dengeli CPU önerisi** |
| **`bilge-9b-kivilcim`** | 9.0B / Q4_K_M | 7,87 GB | 74,0 sn | 4,3–7,8 sn | 7,3 tok/sn | 16,6 sn | 32,0 sn | %100 (dok.) | **0/3** ⚠️ | 4/4† / **0/4** | Yok | Prompt uyumu düzeltilmeden önerilmez |
| **`gemma4:12b-it-qat`** | 11.9B / Q4_0 | 9,59 GB | **107,7 sn** | 8,0–15,2 sn | 4,5 tok/sn | 43,0 sn | **72,8 sn** | **%100 (5/5)** | **3/3** | **4/4 / 4/4** | Var | Yalnızca yüksek bant genişlikli Xeon/EPYC veya GPU |

*\* `gemma4:e4b` LLM doğrulayıcıdaki 3 uyarının tamamı yanlış pozitif (genel "hekime danışın / takvim güncellenebilir" cümlelerini işaretleme) kaynaklıdır; gerçek olgusal hata yoktur.*  
*† `bilge-9b` `[Kaynak: ...]` yazmadığı için `denetim.check_numbers()` sayı kontrolü cümleleri atlayarak sahte `ok` üretmiştir (bkz. Bölüm 5.2).*

---

## 2. Proje Mimarisinin İncelenmesi

**Halk Sağlığı AI Asistanı**, dışa kapalı (on-premise) çalışan, kurum dokümanlarına dayalı (RAG) ve çok katmanlı halüsinasyon denetimli bir web uygulamasıdır.

```mermaid
flowchart LR
    U["Tarayıcı (saf HTML/CSS/JS)"] -->|"HTTP / NDJSON Akış"| APP["app.py (ThreadingHTTPServer)"]
    APP -->|"Sorgu Gömme (1024-d)"| BGE["Ollama: bge-m3"]
    APP -->|"Kosinüs + Türkçe BM25 + RRF"| RAG["hs/rag.py (veri/indeks.json)"]
    APP -->|"Token Bütçesi + Prompt"| CHAT["hs/sohbet.py + sistem_prompt.txt"]
    CHAT -->|"Akışlı Üretim (LLM_SLOTS=2)"| LLM["Ollama: Sohbet Modeli"]
    LLM -->|"1. Kaynak Etiketi + 2. Sayı Kontrolü"| CODE["hs/denetim.py (Kod, <1 ms)"]
    CODE -->|"3. İkinci Geçiş JSON Doğrulama"| VER["Ollama: LLM Verify (T=0)"]
    APP -->|"Kullanıcı / Ayar / Olaylar"| DB["SQLite WAL (veri/sistem.db)"]
```

### İncelenen Bileşenler ve Mevcut Durum

- **Sunucu ve Güvenlik (`app.py`, `hs/guvenlik.py`, `hs/kimlik.py`, `hs/vt.py`):** Python standart kütüphanesi (`ThreadingHTTPServer`, `sqlite3` WAL modu). PBKDF2-HMAC-SHA256 (600.000 tur), CSRF (`X-HS` + `Origin` + `Sec-Fetch-Site`), katı CSP, SSRF korumalı SMTP, ZIP bombası/XXE denetimi ve eşzamanlı üretim için `LLM_SLOTS = BoundedSemaphore(2)` sınırı içerir.
- **Mevcut Test Sağlığı:** `.venv/bin/python3 -m unittest discover -s tests -v` çalıştırılmış, **46/46 birim ve entegrasyon testi 12,27 saniyede hatasız geçmiştir** (`tests/test_cekirdek.py` + `tests/test_sunucu.py`).
- **RAG ve Doküman İşleme (`hs/rag.py`, `hs/okuyucular.py`, `hs/tokenlar.py`):** 13 dosya biçimini okur; `bge-m3` tokenizer ile `320` token parça / `50` token örtüşme üretir; NumPy kosinüs benzerliği + Türkçe 5-harf gövdeleme BM25 + RRF birleşimi yapar.
- **Gerçek Korpus Ölçeği:** Depoda örnek 4 belge (5 parça) yüklü olmakla birlikte, yerel `veri/kaynak_metin/` altında **296 gerçek halk sağlığı mevzuat/rehber belgesi (20.333 sayfa/bölüm, 43.757.675 karakter)** bulunmaktadır. Ölçekleme testleri bu gerçek arşive göre yapılmıştır.
- **Geçmiş GPU Kullanım Baz Çizgisi (`veri/sistem.db`):** Uygulamanın kendi veritabanındaki 29 geçmiş sohbet kaydı (Apple M1 Metal GPU üzerinde `gemma4:12b` ile) incelendiğinde doküman destekli soruların medyan **27,7 sn** (ort. **35,6 sn**, aralık **6,9–83,0 sn**), genel bilgi sorularının medyan **19,9 sn** sürdüğü görülmüştür.

---

## 3. Test Ortamı ve Metodoloji

### Donanım ve Yazılım Özellikleri

| Bileşen | Değer |
|---|---|
| İşlemci (CPU) | Apple M1 (ARM64), 8 fiziksel çekirdek (**4 Performans + 4 Verimlilik**) |
| Bellek (RAM) | 16,0 GB Birleşik Bellek (~68 GB/sn toplam bant genişliği; CPU efektif ~45–55 GB/sn) |
| İşletim Sistemi | macOS 26.6.2 (Darwin 25.6.0 arm64) |
| Yazılım Yığını | Python 3.9.6, NumPy 2.0.2, Ollama 0.40.19 (`llamacpp` runner) |
| CPU İzolasyonu | Tüm CPU testlerinde Ollama API'sine `"num_gpu": 0` gönderilmiş ve her ölçüm sonrası `/api/ps` üzerinden `size_vram == 0` (`100.0% CPU`) olduğu doğrulanmıştır. |
| Temiz Ortam Kontrolü | Her model/yapılandırma geçişinde önceki modeller `keep_alive: 0` ile bellekten tamamen boşaltılmış, sistem %78 serbest bellek ile (swap baskısı olmadan) test edilmiştir. |

### Kurumsal x86_64 CPU Sunuculara Projeksiyon Çerçevesi

LLM çıkarımında **token üretimi (decode)** neredeyse tamamen **bellek bant genişliği bağımlı (memory-bandwidth bound)**, **istem değerlendirmesi (prefill)** ise **CPU SIMD/matris hesaplama bağımlı (compute bound: AVX2 / AVX-512 / Intel AMX)** bir iş yüküdür:

- **Mütevazı CPU Sunucu / VM (8–16 vCPU, çift kanal DDR4 ~35–45 GB/sn, AVX2):** Apple M1 CPU ölçümünün yaklaşık **0,75× – 0,95×** hızında çalışması beklenir (yaklaşık %10–25 daha yavaş).
- **Orta-Üst Kurumsal Sunucu (16–32 fiziksel çekirdekli Xeon/EPYC, 4–8 kanal DDR4/DDR5 ~100–200 GB/sn, AVX-512/VNNI):** Apple M1 CPU ölçümüne kıyasla decode'da **1,8× – 3,0×**, prefill'de **2,0× – 4,0× daha hızlı** performans beklenir.
- **Doğrudan Doğrulama:** Bu raporla birlikte oluşturulan `araclar/cpu_test.py --skip-gpu` betiği doğrudan kurumun CPU sunucusunda çalıştırılarak sunucunun kesin rakamları aynı formatta alınabilir.

---

## 4. Detaylı CPU Test Sonuçları

### 4.1. Türkçe Tokenizer Verimliliği (`SAMPLE_TR`, 505 karakter)

`hs/llm.py` içindeki Türkçe örnek metin (505 karakter, `bge-m3` = 121 token) her modelde %100 CPU üzerinden ölçülmüştür:

| Model | Mimari | Disk Boyutu | `SAMPLE_TR` Token | `bge-m3` Oranı | Karakter / Token | `sistem_prompt.txt` Tahmini Token |
|---|---|---:|---:|---:|---:|---:|
| `bilge-9b-kivilcim:latest` | Qwen3 (9.0B, Q4_K_M) | 5,15 GB | **90** | **0,744** | **5,61** | **~1.344** |
| `gemma4:e2b-it-qat` | Gemma 4 (4.6B, Q4_0) | 4,04 GB | 139 | 1,149 | 3,63 | ~2.076 |
| `gemma4:e4b-it-qat` | Gemma 4 (7.5B, Q4_0) | 5,72 GB | 139 | 1,149 | 3,63 | ~2.076 |
| `gemma4:12b-it-qat` | Gemma 4 (11.9B, Q4_0) | 6,66 GB | 139 | 1,149 | 3,63 | ~2.076 |

> **Önemli Çıkarım:** Proje sistem promptu (`sistem_prompt.txt`, 7.489 bayt) Gemma 4 modellerinde tek başına **~2.076 token**, Bilge 9B'de **~1.344 token** yer kaplar. CPU sunucuda uzun sistem promptu soğuk prefill maliyetini doğrudan büyütür.

---

### 4.2. Model Bazlı %100 CPU vs GPU ve KV-Cache Önek Önbellek Testi

Tüm modellerde aynı parametreler (`num_ctx=8192`, `temperature=0.1`, `num_predict=160`, `think=False`) ve gerçek proje `sistem_prompt.txt` + doküman parçaları kullanılmıştır.

| Model | Mod | Soğuk Yükleme | Kısa Prompt Decode | Soğuk RAG #1 Prefill (Token / Süre / Hız) | Soğuk RAG #1 Toplam | Sıcak Önek RAG #2 TTFT / Toplam | LLM Verify Süresi | Verify Sonrası RAG #3 TTFT |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`gemma4:e2b-it-qat`** | **%100 CPU** | 3,38 sn | **29,1 tok/sn** | 2.393 tok / **8,18 sn** (292,7 tok/sn) | **11,87 sn** | **0,66 sn** / 7,79 sn | **2,47 sn** | **1,03 sn** |
| `gemma4:e2b-it-qat` | GPU (Metal) | 2,36 sn | 28,2 tok/sn | 2.393 tok / 5,07 sn (471,8 tok/sn) | 8,98 sn | 0,38 sn / 6,32 sn | 1,52 sn | 0,58 sn |
| **`gemma4:e4b-it-qat`** | **%100 CPU** | 10,13 sn | **10,6 tok/sn** | 2.393 tok / **27,42 sn** (87,3 tok/sn) | **42,29 sn** | **2,07 sn** / 16,14 sn | **10,65 sn** | **4,60 sn** |
| `gemma4:e4b-it-qat` | GPU (Metal) | 4,39 sn | 17,0 tok/sn | 2.393 tok / 11,34 sn (211,1 tok/sn) | 22,21 sn | 0,75 sn / 11,27 sn | 3,82 sn | 1,09 sn |
| **`bilge-9b-kivilcim`** | **%100 CPU** | 9,13 sn | **9,5 tok/sn** | 1.632 tok / **74,02 sn** (22,1 tok/sn) | **83,34 sn** | **4,50 sn** / 12,29 sn | **19,68 sn** | **6,25 sn** |
| `bilge-9b-kivilcim` | GPU (Metal) | 3,85 sn | 11,2 tok/sn | 1.632 tok / 25,41 sn (64,2 tok/sn) | 32,96 sn | 1,62 sn / 5,24 sn | 13,30 sn | 2,76 sn |
| **`gemma4:12b-it-qat`** | **%100 CPU** | 7,97 sn | **6,3 tok/sn** | 2.397 tok / **107,63 sn** (22,3 tok/sn) | **128,80 sn** | **9,06 sn** / 39,75 sn | **30,07 sn** | **11,06 sn** |
| `gemma4:12b-it-qat` | GPU (Metal) | 5,17 sn | 6,9 tok/sn | 2.397 tok / 54,62 sn (43,9 tok/sn) | 70,39 sn | 4,18 sn / 25,47 sn | 15,66 sn | 4,92 sn |

#### Kritik Gözlemler

- **CPU vs GPU Maliyet Oranı:** Yoğun modellerde (9B–12B) CPU cezası özellikle **prefill (istem okuma)** aşamasında belirgindir: CPU, GPU'ya göre prefill'de **2,0×–2,9×**, doğrulama geçişinde **1,9×–2,8×** daha yavaştır. Gemma 4 E2B/E4B modellerinde Per-Layer Embeddings (PLE) mimarisi sayesinde aktif hesaplama yükü çok düşük kaldığı için CPU verimliliği olağanüstüdür (`e4b` prefill'de `bilge-9b` ve `12b`'den **4× daha hızlı**: 87,3 vs 22,1 tok/sn).
- **KV-Cache Önek Önbelleği Hayati Önemdedir:** `sistem_prompt.txt` belleğe bir kez işlendiğinde sonraki sorularda TTFT dramatik biçimde düşer:
  - `gemma4:e2b`: 8,20 sn → **0,66 sn** (**12,4× hızlanma**)
  - `gemma4:e4b`: 27,46 sn → **2,07 sn** (**13,3× hızlanma**)
  - `bilge-9b`: 74,04 sn → **4,50 sn** (**16,5× hızlanma**)
  - `gemma4:12b`: 107,65 sn → **9,06 sn** (**11,9× hızlanma**)
- **LLM Doğrulama (`VERIFY_PROMPT`) Önbellek Etkisi:** Ollama 0.40 `llama-server` çoklu prompt önbelleğini kısmen koruduğu için `VERIFY_PROMPT` sonrası soğuk prefill kadar ağır bir çöküş olmasa da, tüm modellerde bir sonraki sorunun prefill süresi **%16 – %126 artmıştır** (`e4b`: 1,99 sn → 4,49 sn; `bilge-9b`: 4,49 sn → 6,20 sn). Buna ek olarak `VERIFY_PROMPT`'un kendisi `e4b`'de **+10,7 sn**, `bilge-9b`'de **+19,7 sn**, `12b`'de **+30,1 sn** eklemektedir.
- **Sunucu Isıtma (`warm_up`) ve `keep_alive` Zorunluluğu:** Mevcut `ayarlar.py`'deki `keep_alive: "60m"` ayarı CPU sunucuda **kesinlikle azaltılmamalı**, ideal olarak `-1` (sürekli bellekte tut) yapılmalıdır; model bellekten düşerse bir sonraki ilk kullanıcı `12b`'de **~116 sn**, `bilge-9b`'de **~83 sn** bekler.

---

### 4.3. CPU İş Parçacığı (`num_thread`) Ölçekleme Testi

![CPU Thread Ölçekleme](docs/cpu_test_grafikler/04_thread_olcekleme.png)

Orta boy (~220–302 token) Türkçe halk sağlığı RAG istemi üzerinde `num_thread` = 1, 2, 4, 6, 8 taranmıştır (`num_gpu=0`, `num_ctx=4096`):

| `num_thread` | `gemma4:e4b` Prefill | `gemma4:e4b` Decode | `gemma4:e4b` Toplam | `bilge-9b` Prefill | `bilge-9b` Decode | `bilge-9b` Toplam |
|---:|---:|---:|---:|---:|---:|---:|
| **1** | 46,5 tok/sn | 8,7 tok/sn | 16,81 sn | 10,8 tok/sn | 4,7 tok/sn | 35,55 sn |
| **2** | 79,3 tok/sn | **12,3 tok/sn** | **11,10 sn** | 18,7 tok/sn | 7,3 tok/sn | 21,57 sn |
| **4** (Fiziksel P-çekirdek) | 87,7 tok/sn | 11,7 tok/sn | **11,13 sn** | 28,2 tok/sn | **8,7 tok/sn** | 16,09 sn |
| **6** | **89,5 tok/sn** | 10,8 tok/sn | 11,74 sn | 33,0 tok/sn | 8,5 tok/sn | **14,05 sn** |
| **8** (Tüm mantıksal/E-çekirdek) | **45,9 tok/sn** ⚠️ | **2,5 tok/sn** ⚠️ | **41,97 sn** ⚠️ | **33,3 tok/sn** | 7,6 tok/sn | 14,87 sn |

> **Kritik Sunucu Ayarı Bulgusu:** `gemma4:e4b`'de `num_thread = 8` verildiğinde decode hızı **12,3 tok/sn'den 2,5 tok/sn'ye (4,9× düşüş)**, toplam süre **11,1 sn'den 42,0 sn'ye** bozulmuştur. Bunun nedeni senkronize matris çarpımı bariyerlerinin yavaş çekirdekleri (hibrit mimaride E-çekirdekler, x86_64 sunucularda ise **Hyper-Threading / SMT sanal çekirdekleri veya çapraz NUMA soketleri**) beklemesidir.  
> **Öneri:** CPU sunucuda `num_thread` **asla mantıksal vCPU sayısına eşitlenmemeli**, fiziksel çekirdek sayısına (ör. 16 fiziksel / 32 vCPU'lu bir Xeon sunucuda `num_thread = 12–16`, çok soketli sunucuda NUMA düğümü başına fiziksel çekirdek sayısı) ayarlanmalıdır.

---

### 4.4. Bağlam Penceresi (`num_ctx`) ve RAM Ayak İzi (%100 CPU)

![RAM ve Bağlam Penceresi](docs/cpu_test_grafikler/05_ram_ve_baglam.png)

Her model tek başına yüklendikten sonra Ollama'nın bildirdiği bellek (`ollama_ram`) ve işletim sisteminin `llama-server` RSS değeri ölçülmüştür (tüm ölçümlerde `CPU% = 100.0`, `VRAM = 0 MB`):

| Model | `num_ctx = 4096` (Ollama / OS RSS) | `num_ctx = 8192` (Ollama / OS RSS) | `num_ctx = 12288` (Ollama / OS RSS) | 4K → 12K KV-Cache Artışı | `+ bge-m3` Toplam RAM (`ctx=12288`) |
|---|---:|---:|---:|---:|---:|
| **`gemma4:e2b-it-qat`** | 3.735 / 4.714 MB | 3.835 / 4.746 MB | 3.843 / 4.769 MB | **+108 MB** | **~5,03 GB** |
| **`gemma4:e4b-it-qat`** | 5.724 / 3.506 MB | 5.866 / 3.634 MB | 5.874 / 3.668 MB | **+150 MB** | **~7,06 GB** |
| **`bilge-9b-kivilcim`** | 5.974 / 5.869 MB | 6.686 / 6.254 MB | 7.270 / 6.787 MB | **+1.296 MB** ⚠️ | **~8,46 GB** |
| **`gemma4:12b-it-qat`** | 8.098 / 7.271 MB | 8.400 / 7.495 MB | 8.408 / 7.561 MB | **+310 MB** | **~9,59 GB** |
| **`bge-m3:latest`** (Embed) | 1.187 / 1.297 MB | — | — | — | (dahil edildi) |

> **Mimari Avantaj:** Gemma 4 ailesi hibrit kayan pencere (sliding-window) + küresel dikkat mimarisi kullandığı için `num_ctx`'i 4096'dan proje varsayılanı olan 12288'e çıkarmak yalnızca **108–310 MB** ek RAM gerektirir. Buna karşılık standart tam-dikkatli Qwen3 tabanlı `bilge-9b` aynı artışta **+1,30 GB** ek RAM harcar.

---

### 4.5. Uçtan Uca Gerçek Proje Pipeline Testi (RAG + Akış + Kod/LLM Doğrulama, %100 CPU)

Projenin gerçek modülleri (`hs.rag`, `hs.sohbet`, `hs.denetim`, `hs.tokenlar`) ve indeksli 4 kurum dokümanı kullanılarak **5 gerçekçi halk sağlığı sorusu** her 4 modelde uçtan uca (%100 CPU: hem `bge-m3` hem sohbet modeli `num_gpu=0`) koşturulmuştur:

- **Q1 (`asi_proseduru.docx`):** KKK aşısı uygulama ayları (12, 48), doz (2) ve soğuk zincir (+2..+8 °C)
- **Q2 (`kuduz.pdf`):** Kuduz şüpheli ısırıkta ilk müdahale (15 dk sabunlu su)
- **Q3 (`tarama_programi.xlsx`):** Meme (40–69 yaş, 2 yıl) ve serviks (30–65 yaş, 5 yıl) taramaları
- **Q4 (`acil`):** Göğüs sıkışması ve nefes darlığı → 112 acil durum yönlendirmesi
- **Q5 (`genel`):** Yetişkinlerde günlük tuz tüketimi (kurum dokümanlarında yok — genel bilgi beklentisi)

#### Süre Kırılımı (Sıcak Sunucu, `warm_up` Sonrası, %100 CPU)

![Uçtan Uca Süre Kırılımı](docs/cpu_test_grafikler/03_e2e_sure_kirilimi.png)

| Model | `warm_up` (Yükle + Prefill) | Q1 (`asi`) TTFT / Yanıt / +Verify | Q2 (`kuduz`) TTFT / Yanıt / +Verify | Q3 (`tarama`) TTFT / Yanıt / +Verify | Q4 (`acil`) TTFT / Toplam | Q5 (`tuz`) TTFT / Yanıt / +Verify | Doküman Ort. (Verify Yok / Var) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`gemma4:e2b-it-qat`** | 3,4 + 4,5 sn | 1,3 / 4,1 / **5,6 sn** | 0,6 / 5,1 / **7,2 sn** | 0,8 / 6,7 / **8,8 sn** | 3,3 / **8,5 sn** | 1,2 / 6,0 / **10,8 sn** | **5,5 sn / 8,1 sn** |
| **`gemma4:e4b-it-qat`** | 5,7 + 17,4 sn | 2,8 / 12,0 / **21,4 sn** | 1,7 / 12,9 / **20,4 sn** | 2,3 / 14,1 / **20,2 sn** | 11,9 / **21,1 sn** | 3,7 / 7,1 / **16,4 sn** | **11,5 sn / 19,6 sn** |
| **`bilge-9b-kivilcim`** | 9,4 + 53,1 sn | 7,8 / 14,0 / **33,1 sn** | 4,3 / 8,1 / **14,8 sn** | 6,2 / 18,2 / **28,9 sn** | 7,2 / **11,9 sn** | 11,0 / 25,9 / **51,1 sn** | **16,6 sn / 32,0 sn** |
| **`gemma4:12b-it-qat`** | 8,0 + 90,5 sn | 15,2 / 33,7 / **62,0 sn** | 8,0 / 46,7 / **74,8 sn** | 11,8 / 49,8 / **79,8 sn** | **58,5** / **81,3 sn** | 18,5 / 41,8 / **74,5 sn** | **43,0 sn / 72,8 sn** |

*Not: Tüm sorularda `bge-m3` CPU gömme süresi yalnızca **0,10–0,31 sn**, hibrit arama **6–29 ms**, kod doğrulaması **<1 ms** sürmüştür. Gecikmenin >%98'i LLM çıkarımından kaynaklanmaktadır.*

#### Kalite, Kaynak Atıfı ve Doğrulama Sonuçları

| Model | Q1–Q3 Olgu Doğruluğu | Q1–Q3 `[Kaynak:]` | Q4 Acil `112` Ön Eki | Q5 (Tuz) Davranışı | Kod Doğrulama (`kaynak+sayı`) | LLM Doğrulama (`model`) | Gözlemlenen Nitelik Notları |
|---|---:|---:|---|---|---:|---:|---|
| **`gemma4:e2b-it-qat`** | **12/12 (%100)** | **3/3** | ✅ Doğru | Bilgi yok dedi + genel bilgi | 4/4 `ok` | 1/4 `ok` (3 FP) | Q4'te zamir kayması ("Babamın sakin kalmasına"); LLM verify Q2'de doğru bilgiyi FP işaretledi. |
| **`gemma4:e4b-it-qat`** | **12/12 (%100)** | **3/3** | ✅ Doğru | "Kesin bilgim yok" + ALO 184 | **4/4 `ok`** | 1/4 `ok` (3 FP) | Cevap kalitesi çok yüksek ve güvenli; LLM verify yalnızca genel "hekime danışın/güncellenebilir" cümlelerini FP işaretledi. |
| **`bilge-9b-kivilcim`** | **12/12 (%100)** | **0/3** ❌ | ✅ Doğru | Doğru genel bilgi (5 g) | 4/4 `ok` *(baypas!)* | **0/4 `ok`** (4 FP) | Akıcı Türkçe ama `[Kaynak:]` kuralına uymadı (sayı denetimi çalışmadı) ve LLM verify doğru cümleleri reddetti. |
| **`gemma4:12b-it-qat`** | **12/12 (%100)** | **3/3** | ✅ Doğru | "Dokümanda yok" + Genel: 5 g | **4/4 `ok`** | **4/4 `ok`** | Cevap ve doğrulama hassasiyeti kusursuz; tek engel CPU gecikmesi (62–81 sn). |

---

### 4.6. `bge-m3` CPU Gömme ve Büyük Ölçekli RAG (296 Belge / 50.000 Parça) Testi

#### A. Gerçek Korpus Parçalama (`veri/kaynak_metin` — 296 Belge, 20.333 Sayfa, 43,76 MB Metin)
- 20 temsili gerçek belgede (1.529.901 karakter, 690 sayfa) `rag.chunk_segments(size=320, overlap=50)` çalışması **4,69 sn** sürdü (**326.137 karakter/sn**) ve **1.753 parça** üretti.
- 296 belgenin tamamı için kestirim: **~50.138 parça**, saf CPU parçalama süresi yalnızca **~134 sn (~2,2 dk)**.

#### B. `bge-m3` CPU vs GPU Gömme (Embedding) Performansı

![bge-m3 ve 50K RAG Ölçekleme](docs/cpu_test_grafikler/06_bge_m3_ve_rag_olcek.png)

| Metrik (`bge-m3:latest`, 566.7M F16) | %100 CPU (`num_gpu=0`) | GPU (Metal) | CPU/GPU Oranı |
|---|---:|---:|---:|
| Soğuk yükleme süresi | 1,16 sn | 0,88 sn | 1,3× |
| Bellek (RAM) ayak izi | 1.186,5 MB (RSS 1.297 MB) | 657,3 MB VRAM | — |
| Tekli sorgu gömme (medyan) | **86,3 ms** | 50,1 ms | 1,7× |
| Takip sorusu (2 sorgu birlikte) | **183,2 ms** | 98,9 ms | 1,9× |
| Toplu indeksleme (`batch=16`, 96 gerçek parça / 26.270 tok) | **2,33 parça/sn** (637 tok/sn) | 5,82 parça/sn (1.592 tok/sn) | 2,5× |
| **296 Belge (~50.138 Parça) İlk İndeksleme Süresi** | **~359 dk (~6,0 saat)** | ~144 dk (~2,4 saat) | 2,5× |

#### C. Hibrit Arama (NumPy + Türkçe BM25) ve `indeks.json` Ölçekleme (Saf CPU)

| Parça Sayısı | `refresh_search` Kurulumu | Vektör Arama (NumPy) | BM25 (Türkçe) | **Toplam Hibrit Arama** | Vektör Matrisi RAM | `indeks.json` Boyutu | JSON Kaydet / Yükle |
|---:|---:|---:|---:|---:|---:|---:|---:|
| **5** (mevcut örnek) | 3 ms | 0,02 ms | 0,05 ms | **0,07 ms** | <0,1 MB | 0,03 MB | 1 ms / 1 ms |
| **1.000** | 93 ms | 0,15 ms | 0,77 ms | **0,92 ms** | 3,9 MB | 5,8 MB | 24 ms / 21 ms |
| **10.000** | 492 ms | 3,00 ms | 11,06 ms | **14,11 ms** | 39,1 MB | 58,0 MB | 240 ms / 198 ms |
| **50.000** (296 belge) | 2,43 sn | 15,56 ms | 54,20 ms | **69,63 ms** | **195,3 MB** | **~290 MB*** | **~1,20 sn / ~0,99 sn*** |

*\* 10.000 parça gerçek ölçümünden doğrusal kestirim.*

> **Sonuç:** 50.000 parçalık tam kurumsal arşivde dahi sorgu anı toplam RAG süresi (`bge-m3` 86 ms + hibrit arama 70 ms = **~156 ms**) CPU'da son derece hızlıdır. Asıl dikkat edilmesi gereken nokta **tek seferlik ilk indekslemenin ~6 saat sürmesi** ve `hs/rag.py`'nin her dosyadan sonra tüm `indeks.json`'ı yeniden yazmasıdır (296 dosya × ortalama 145 MB ≈ **43 GB gereksiz disk yazımı**).

---

### 4.7. Eşzamanlı Kullanıcı (Concurrency) CPU Stres Testi

![Eşzamanlılık ve Saatlik Kapasite](docs/cpu_test_grafikler/07_eszamanlilik_kapasite.png)

Ollama varsayılan tek yuva (`OLLAMA_NUM_PARALLEL=1`) ile kısa (~80 token) paralel isteklerde test edilmiştir (`num_gpu=0`):

| Model | Paralel İstek | Toplam Parti Süresi | TTFT (Ort. / Maks.) | Yanıt Süresi (Ort. / Maks.) | Toplam Üretim Verimi |
|---|---:|---:|---:|---:|---:|
| **`gemma4:e4b-it-qat`** | 1 | 2,84 sn | 0,57 / 0,57 sn | 2,78 / 2,78 sn | 14,8 tok/sn |
| **`gemma4:e4b-it-qat`** | 2 | 4,76 sn | 1,36 / 2,62 sn | 3,41 / 4,67 sn | 16,2 tok/sn |
| **`gemma4:e4b-it-qat`** | 4 | 11,50 sn | 4,58 / 9,07 sn | 7,26 / 11,43 sn | 15,7 tok/sn |
| **`bilge-9b-kivilcim`** | 1 | 4,88 sn | 1,45 / 1,45 sn | 4,81 / 4,81 sn | 7,4 tok/sn |
| **`bilge-9b-kivilcim`** | 2 | 8,38 sn | 2,57 / 4,32 sn | 6,26 / 8,31 sn | 8,2 tok/sn |
| **`bilge-9b-kivilcim`** | 4 | 20,05 sn | 8,15 / 14,58 sn | 11,82 / 19,98 sn | 7,7 tok/sn |

#### Gerçekçi Eşzamanlı RAG Kapasite Projeksiyonu (Saatlik Soru ve Kuyruk Eşiği)

CPU çıkarımında toplam bellek bant genişliği sabit olduğundan, paralel kullanıcı sayısı arttıkça bekleme süresi doğrusal artar (kuyruklanma). Ölçülen gerçek sıcak RAG sürelerine göre 1 sunucu örneğinin kapasitesi:

| Model (CPU) | Ortalama Süre (Verify Yok / Var) | Maks. Kapasite (Verify Yok) | Maks. Kapasite (Verify Var) | 4 Eşzamanlı Kullanıcıda Son Kişinin Beklemesi (Verify Var) | `app.py` 180 sn Kuyruk Aşımı Riski |
|---|---:|---:|---:|---:|---|
| **`gemma4:e2b-it-qat`** | 5,5 / 8,1 sn | ~650 soru/saat | ~440 soru/saat | ~32 sn | Çok düşük |
| **`gemma4:e4b-it-qat`** | 11,5 / 19,6 sn | ~310 soru/saat | ~180 soru/saat | ~78 sn | Düşük (10+ paralel istekte) |
| **`bilge-9b-kivilcim`** | 16,6 / 32,0 sn | ~215 soru/saat | ~110 soru/saat | ~128 sn | Orta (6+ paralel istekte) |
| **`gemma4:12b-it-qat`** | 43,0 / 72,8 sn | ~84 soru/saat | ~49 soru/saat | **~291 sn** ⚠️ | **Yüksek (3+ paralel istekte 180 sn aşımı!)** |

---

### 4.8. Uygulama Sunucusu, Güvenlik ve Doküman Okuyucu CPU Maliyeti

- **PBKDF2-HMAC-SHA256 (600.000 tur, `hs/guvenlik.py`):** Tek yönetici giriş doğrulaması medyan **181,0 ms**, 4 eşzamanlı giriş (`_PW_SLOTS = 4`) toplam **258,8 ms**. CPU üzerinde güvenli ve hafif.
- **Doküman Okuyucular (`hs/okuyucular.py`):** `asi_proseduru.docx` **53,6 ms**, `tarama_programi.xlsx` **69,4 ms**, `kuduz.pdf` **95,9 ms**, `hijyen_egitimi.pptx` **131,7 ms**.
- **Birim/Entegrasyon Testleri:** 46/46 test **12,27 sn** (CPU'da sıfır hata).

---

## 5. Mimari ve Kod Düzeyinde Tespit Edilen Kritik Bulgular

Proje kaynak kodunun tamamı incelenerek CPU tabanlı (ve büyük olasılıkla Linux) kurum sunucusuna geçişte sorun yaratacak **somut bulgular** tespit edilmiştir:

### 5.1. Linux CPU Sunucu Taşınabilirlik Engelleri (Yüksek Öncelik)

| Dosya ve Satır | Mevcut macOS Bağımlılığı | Linux Sunucudaki Etki | Önerilen Düzeltme |
|---|---|---|---|
| `hs/sohbet.py:79–118` | `/usr/bin/sips` (görsel boyut kontrolü ve JPEG dönüşümü) | Sohbete fotoğraf yükleme **tamamen çalışmaz** (`"Görsel okunamadı"`). | `Pillow` (`PIL.Image`) ile platform bağımsız boyut kontrolü + JPEG dönüşümü ekle. |
| `hs/okuyucular.py:399–413` | `/usr/bin/textutil` (`.doc`, `.rtf`, `.odt` okuyucu) | Bu 3 format yüklenince okunamaz. | Linux'ta `libreoffice --headless --convert-to txt` (veya `odfpy` + `striprtf`) fallback'i ekle. |
| `hs/okuyucular.py:153–166` ve `araclar/pdf_ocr.swift` | macOS `Vision` + `PDFKit` (`swiftc` derlemesi) | Taranmış PDF'ler OCR yapılamaz. | Linux'ta `tesseract-ocr` (`tur`) + `pdftoppm` / `pypdfium2` (veya `ocrmypdf`) fallback'i ekle. |
| `kurulum.command`, `baslat.command` | `zsh`, `open -ga Ollama`, `/Applications/Ollama.app` | Linux sunucuda çalışmaz. | `kurulum.sh` (`bash`) ve `systemd` servis birim dosyası (`halk-sagligi.service`) ekle. |

### 5.2. CPU Performans ve Doğruluk Hataları (Testlerle Kanıtlandı)

1. **Acil Durum Gecikmesi ve KV-Cache Bozulması (`hs/sohbet.py:287–291`):**
   - Acil durum algılandığında `system` mesajının sonuna `NO_DOC_NOTE` ve `EMERGENCY_NOTES` ekleniyor. Testte `Q4_acil` sorusunda bu dinamik sistem metni + önceki `verify` çağrısı nedeniyle `12b` CPU'da **TTFT 58,5 sn**, `e4b`'de **11,9 sn** oldu.
   - **Öneri:** `denetim.emergency_kind()` zaten koduyla anında (`<1 ms`) karar veriyor; `app.py` acil durum tespitinde `emit({"t": denetim.EMERGENCY_LINE + "\n\n"})` satırını LLM'i beklemeden **0. saniyede** akışa vermelidir.

2. **RAG Alaka Eşiği Yanlış Pozitifi (`ayarlar.py`: `min_score = 0.45`):**
   - `Q5_genel` ("günlük tuz tüketimi") sorusu indeksli 4 dokümanda hiç geçmediği hâlde `asi_proseduru.docx` ve `kuduz.pdf` ile `0.45` eşiğini aşarak `mode = "dokuman"` tetikledi ve gereksiz yere `llm_verify` çalıştırdı (`12b`'de **+32,7 sn** boşa CPU!).
   - **Öneri:** `min_score` değerinin `0.52–0.58` aralığına yükseltilmesi ve/veya BM25 skoru sıfıra yakınken yalnızca zayıf kosinüs benzerliğinin elenmesi.

3. **Kimlik Sorularında Gereksiz `bge-m3` Çağrısı (`hs/sohbet.py:266–273`):**
   - `is_identity_question()` kontrolü `rag.search(queries)` çağrısından **sonra** yapılıyor. "Sen kimsin?" gibi sabit cevaplı sorular bile boş yere `bge-m3` embedding çalıştırıyor (veritabanındaki geçmiş loglarda `kimlik` modunun 6–24 sn sürmesinin nedeni budur).
   - **Öneri:** `is_identity_question()` kontrolünü `rag.search()` öncesine alın (yanıt süresi `<5 ms` olur).

4. **Kaynak Etiketi Olmadan Sayı Denetimi Baypası (`hs/denetim.py:89`):**
   - `check_numbers()` yalnızca `[Kaynak: ...]` içeren cümleleri denetliyor. `bilge-9b` gibi kaynak etiketi koymayı unutan bir modelde sayı denetimi hiçbir sayıyı kontrol etmeden `ok` döndürüyor.
   - **Öneri:** `mode == "dokuman"` olduğunda cevapta hiç `[Kaynak: ...]` yoksa doğrudan uyarı üretin veya tüm cümlelerdeki sayıları kaynaklarla karşılaştırın.

5. **Proxy / Reverse Proxy Idle Timeout Riski (`app.py:326–350`):**
   - Cloudflare Tunnel (100 sn) veya Nginx (varsayılan 60 sn) arkasında yavaş bir CPU prefill (ör. 12B'de 107 sn) sırasında veri akmazsa bağlantı düşebilir.
   - **Öneri:** `app.py` akışında ilk token beklenirken (ve `verifying` aşamasında) her 15 sn'de bir `{"phase": "working"}` nabız (heartbeat) satırı gönderilmeli; `sohbet.js` bunu güvenle yok saymalıdır.

6. **Büyük Arşivde `indeks.json` O(N²) Disk Yazımı (`hs/rag.py:336`):**
   - `build_index()` her dosyadan sonra tüm `indeks.json` dosyasını sıfırdan diske yazar. 296 belgede (~290 MB) bu işlem gereksiz yere onlarca GB yazım oluşturur.
   - **Öneri:** İndekslemede her 10–20 dosyada bir kaydetmek veya vektörleri ayrı bir ikili dosyada (`.npy` / SQLite BLOB) artımlı saklamak.

7. **`VERIFY_PROMPT` Yanlış Pozitifleri (`hs/denetim.py:113–128`):**
   - `gemma4:e4b` cevaplarının tamamı olgusal olarak doğru olduğu hâlde, `VERIFY_PROMPT` "Bu bilgiler genel bilgilendirme amaçlıdır / takvimler güncellenebilir" gibi standart uyarıları `desteklenmeyen` listesine ekledi.
   - **Öneri:** `VERIFY_PROMPT` kurallarına *"bilgilerin güncellenebileceği hatırlatmalarını ve genel bilgilendirme/hekime danışma uyarılarını desteklenmeyen iddia sayma"* maddesini ekleyin.

---

## 6. CPU Tabanlı Kurum Sunucusu İçin Somut Öneriler ve Donanım Boyutlandırması

### 6.1. Önerilen Donanım Profilleri (GPU Olmadan)

| Senaryo | Önerilen Model | Minimum Sunucu Donanımı | Önerilen Sunucu Donanımı | Beklenen Yanıt Süresi (Sıcak) |
|---|---|---|---|---|
| **Küçük / Pilot Kurum** (1–3 eşzamanlı kullanıcı) | `gemma4:e2b-it-qat` | 8 fiziksel çekirdek, **16 GB RAM**, 30 GB SSD | 8–16 çekirdek AVX2/AVX-512, 16 GB RAM | **4–9 sn** |
| **Standart Kurumsal Kullanım** ⭐ (3–8 eşzamanlı kullanıcı) | **`gemma4:e4b-it-qat`** | 8–16 fiziksel çekirdek, **16 GB RAM**, 50 GB NVMe | **16–32 çekirdek Xeon/EPYC (AVX-512/DDR5), 32 GB RAM** | **8–20 sn** (Xeon/EPYC'de ~6–12 sn) |
| **Maksimum Doğruluk / Yüksek Bant Genişliği** | `gemma4:12b-it-qat` | 16+ fiziksel çekirdek (4+ kanal DDR4/DDR5), **32 GB RAM** | **32–64 çekirdek EPYC/Xeon (8 kanal DDR5 / Intel AMX), 64 GB RAM** | 25–45 sn (güçlü sunucuda), 60–80 sn (standart CPU'da) |

### 6.2. CPU Sunucusu İçin Önerilen Yazılım ve Ollama Ayarları

1. **Ollama Ortam Değişkenleri (`/etc/systemd/system/ollama.service.d/override.conf`):**
   ```ini
   [Service]
   Environment="OLLAMA_HOST=127.0.0.1:11434"
   Environment="OLLAMA_NUM_PARALLEL=1"
   Environment="OLLAMA_MAX_LOADED_MODELS=2"
   Environment="OLLAMA_KEEP_ALIVE=-1"
   Environment="OLLAMA_FLASH_ATTENTION=1"
   ```
   - `OLLAMA_MAX_LOADED_MODELS=2`: Sohbet modeli + `bge-m3` aynı anda RAM'de kalır; birbirini bellekten düşürmez.
   - `OLLAMA_KEEP_ALIVE=-1`: Modelin bellekten düşüp 27–108 sn'lik soğuk prefill cezası yaratmasını önler.
   - `OLLAMA_NUM_PARALLEL=1`: CPU'da tek isteğe tüm bellek bant genişliğini vererek ilk kullanıcının TTFT'sini korur ve KV-cache RAM'inin 2× şişmesini engeller (`app.py`'de `LLM_SLOTS` da CPU sunucuda `1` veya `2` tutulmalıdır).

2. **Admin Paneli (`/admin` → Ayarlar) CPU Önerisi:**
   - **Cevap modeli:** `gemma4:e4b-it-qat` (daha düşük donanımda `gemma4:e2b-it-qat`)
   - **Bağlam penceresi (`num_ctx`):** `8192` (Gemma 4'te `12288` de neredeyse aynı RAM'i harcar; `8192` güvenli ve hızlı)
   - **Alaka eşiği (`min_score`):** `0.52` (alakasız doküman ve gereksiz doğrulama çağrılarını azaltmak için)
   - **Model ile doğrulama (`verify_answers`):**
     - **Hız öncelikliyse:** Kapatılıp **Katı Mod (`strict_mode = True`) + Kod Tabanlı Doğrulama (kaynak+sayı, <1 ms)** kullanılabilir (`e4b`'de yanıt **19,6 sn → 11,5 sn**'ye düşer!).
     - **Güvenlik öncelikliyse:** Açık bırakılıp `VERIFY_PROMPT` yanlış pozitif düzenlemesi yapılmalıdır (`e4b`'de ~19,6 sn kabul edilebilir bir toplam süredir).

3. **Sunucuda Doğrudan Testi Tekrarlama Komutu:**
   Hocanızın CPU sunucusuna proje kurulduğunda, o sunucunun kesin hızlarını ölçmek için şu tek komut yeterlidir:
   ```bash
   .venv/bin/python3 araclar/cpu_test.py --skip-gpu --out veri/sunucu_cpu_sonuc.json
   ```

---

## 7. Sonuç

**Halk Sağlığı AI Asistanı**, doğru model seçimi ve küçük sunucu ayarlamalarıyla **GPU gerektirmeden, %100 CPU tabanlı bir kurum sunucusunda başarıyla çalıştırılabilir.**

- Varsayılan **`gemma4:12b-it-qat`** modeli CPU'da yüksek gecikme (62–129 sn) nedeniyle standart CPU sunucularda etkileşimli sohbet için önerilmez.
- **`gemma4:e4b-it-qat`** modeli; **1,7–2,8 sn** ilk yanıt süresi, **11,5–19,6 sn** toplam yanıt süresi, **7,05 GB** toplam RAM gereksinimi, yerleşik görsel okuma yeteneği ve **%100 olgusal doğruluk / kaynak atıfı** ile CPU sunucusu için açık ara en uygun adaydır.
- Canlıya geçiş öncesinde **Linux taşınabilirlik yamalarının** (`sips` → Pillow, `textutil` → LibreOffice/odfpy, Swift OCR → Tesseract), **296 belgelik arşiv için çevrimdışı ilk indeksleme planlamasının** (~6 saat CPU) ve **acil durum anlık 112 yanıtı + `min_score` kalibrasyonunun** tamamlanması önerilir.
