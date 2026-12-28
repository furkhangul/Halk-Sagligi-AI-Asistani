<div align="center">

<img src="docs/gorseller/karsilama.png" alt="Halk Sağlığı Asistanı karşılama ekranı" width="100%">

# Halk Sağlığı AI Asistanı

**Kurum dokümanlarınızla çalışan, cevaplarını kaynağıyla veren ve otomatik doğrulayan halk sağlığı asistanı.**
Model ve dokümanlar sizin bilgisayarınızda çalışır; hiçbir bulut yapay zekâ servisine veri gönderilmez.

![Ollama](https://img.shields.io/badge/Ollama-yerel%20LLM-0f1c18?style=flat-square)
![Model](https://img.shields.io/badge/Gemma%204-12B%20QAT-0d9488?style=flat-square)
![RAG](https://img.shields.io/badge/RAG-bge--m3%20%2B%20BM25-0e7490?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.9%2B-3776ab?style=flat-square)
![Platform](https://img.shields.io/badge/macOS-Apple%20Silicon-555?style=flat-square)

</div>

---

## İçindekiler
- [Özellikler](#özellikler)
- [Ekran görüntüleri](#ekran-görüntüleri)
- [Halüsinasyona karşı önlemler](#halüsinasyona-karşı-önlemler)
- [Nasıl çalışır?](#nasıl-çalışır)
- [Kurulum](#kurulum)
- [Yönetim paneli](#yönetim-paneli)
- [Giriş seçenekleri ve e-posta](#giriş-seçenekleri-ve-e-posta)
- [İnternete açma (Cloudflare Tunnel)](#i̇nternete-açma-cloudflare-tunnel)
- [Güvenlik](#güvenlik)
- [Proje yapısı](#proje-yapısı)
- [Testler](#testler)

## Özellikler

| | |
|---|---|
| 📚 **Doküman destekli cevaplar** | Yöneticinin yüklediği PDF, Word, Excel, PowerPoint, CSV, HTML ve metin dosyalarından ilgili bölümleri bulur, cevabı onlara dayandırır ve kaynağı sayfa/başlık/slayt ile gösterir. |
| ✅ **Otomatik doğrulama** | Her cevap kaynak etiketi, sayı ve model kontrolünden geçer; sonuç cevabın altında rozetle gösterilir. Ayrıntılar [aşağıda](#halüsinasyona-karşı-önlemler). |
| 🛠️ **Yönetim paneli** | `/admin`: doküman yükleme, içerik parçalarını görme, silme, yeniden indeksleme; kullanım istatistikleri; kullanıcı yönetimi; model, doğruluk, token ve e-posta ayarları. |
| 🔐 **Giriş seçenekleri** | Google ile giriş, e-postaya gelen 6 haneli kodla giriş ve misafir girişi. ChatGPT'deki gibi her yeni girişte kullanıcıya bildirim e-postası gider. |
| 📎 **Fotoğraf ve dosya ekleme** | Sohbete fotoğraf (ilaç kutusu, broşür vb.) ya da belge eklenebilir; model fotoğrafı okur, belgeyi tarar ve ona göre cevaplar. |
| 🙈 **Kullanıcı yalnızca adları görür** | Sohbet sayfasındaki "Bilgi kaynakları" listesi yalnızca doküman adlarını gösterir. İçerik, indirme ve silme yalnızca yöneticidedir. |
| 🔢 **Token tabanlı parçalama** | Dokümanlar karakterle değil bge-m3 tokenizer'ıyla ölçülerek 320 token'lık, 50 token örtüşen parçalara bölünür; modele giden bağlam token bütçesiyle hesaplanır. |
| 🚨 **Acil durum yönlendirme** | Sohbette tehlikeli bir durum geçerse kodla yakalanır ve türüne göre yönlendirilir: acil belirtilerde (göğüs ağrısı, nefes darlığı…) "112'yi ara" uyarısı, zehirlenmede 112 ile birlikte 114 Zehir Danışma, kendine zarar verme düşüncesinde alarm yerine destekleyici bir mesaj ve 112. |
| ♿ **Erişilebilir** | Klavyeyle tam kullanım, ekran okuyucu duyuruları, iki temada da WCAG AA metin kontrastı, açık/koyu tema, mobil uyum. |
| 🏥 **Halk sağlığı kimliği** | Logo: toplumu ve haneyi simgeleyen çatı altında Asklepios asası (tıbbın evrensel simgesi). Cevaplardaki ifadeler numaralı dipnotlarla alttaki kaynağa bağlanır. |
| 💸 **Ücretsiz** | Model (Gemma 4), Ollama, Gmail SMTP (günde 500 e-posta), Google girişi ve Cloudflare Tunnel ücretsizdir. |

## Ekran görüntüleri

<table>
  <tr>
    <td width="66%"><img src="docs/gorseller/sohbet.png" alt="Soru ve kaynakla doğrulanmış yanıt"></td>
    <td width="34%"><img src="docs/gorseller/mobil.png" alt="Mobil görünüm"></td>
  </tr>
  <tr>
    <td align="center"><b>Sohbet</b>: doğrulama etiketi, numaralı kaynak dipnotları</td>
    <td align="center"><b>Mobil</b></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/gorseller/sohbet-koyu.png" alt="Koyu tema: acil durum uyarısı ve genel bilgi etiketi"></td>
  </tr>
  <tr>
    <td align="center" colspan="2"><b>Koyu tema</b>: acil durum uyarısı ve "Genel bilgi" etiketi</td>
  </tr>
  <tr>
    <td><img src="docs/gorseller/panel-genel.png" alt="Yönetim paneli genel bakış"></td>
    <td><img src="docs/gorseller/giris.png" alt="Giriş penceresi"></td>
  </tr>
  <tr>
    <td align="center"><b>Yönetim paneli</b>: kullanım ve doğrulama istatistikleri</td>
    <td align="center"><b>Giriş</b>: e-posta kodu, Google ya da misafir</td>
  </tr>
  <tr>
    <td><img src="docs/gorseller/panel-dokumanlar.png" alt="Yönetim paneli dokümanlar"></td>
    <td><img src="docs/gorseller/panel-icerik.png" alt="Doküman içeriği penceresi"></td>
  </tr>
  <tr>
    <td align="center"><b>Dokümanlar</b>: yükleme, sayfa/parça/token sayıları</td>
    <td align="center"><b>İçerik</b>: asistanın kullandığı parçalar (yalnızca yönetici)</td>
  </tr>
</table>

> Sohbet ekran görüntülerindeki cevaplar modelin gerçek çıktısıdır. Paneldeki istatistikler ve dokümanlar ekran görüntüsü için hazırlanmış örnek verilerdir.

## Halüsinasyona karşı önlemler

Sağlık bilgisinde yanlış cevap kabul edilemez. Asistan katmanlı bir yaklaşım kullanır:

1. **Kaynağa bağlama.** Model bulunan doküman parçalarına dayanarak cevap verir ve her bilgiyi `[Kaynak: dosya, s. 12]` biçiminde etiketler. Sıcaklık 0,1'dir (tutarlı, temkinli üretim).
2. **Kaynak etiketi kontrolü (kod).** Cevaptaki her kaynak etiketi gerçekten modele verilen dokümanlarla karşılaştırılır. Uydurulmuş kaynak etiketleri cevaptan silinir.
3. **Sayı kontrolü (kod).** Dozlar, aylar, yaşlar gibi her sayının kaynak gösterilen parçalarda geçip geçmediğine bakılır. Geçmeyen sayılar "doğrulanamayan ifade" olarak listelenir.
4. **Model ile doğrulama.** Cevap ikinci bir geçişte (sıcaklık 0) kaynaklarla karşılaştırılır; desteklenmeyen iddialar kullanıcıya gösterilir.
5. **Açık etiketleme.** Dokümanda olmayan sorulara verilen cevaplar bunu baştan söyler ve "Genel bilgi · kurum dokümanlarına dayanmıyor" rozetiyle gösterilir.
6. **Katı mod (isteğe bağlı).** Panelden açıldığında dokümanda olmayan sorulara genel bilgiyle hiç cevap verilmez; "dokümanlarımızda bilgi yok, sağlık kuruluşunuza danışın" denir. **Yanlış bilgi riski en düşük ayar budur.**
7. **Sınırlar.** Kişiye özel tanı, reçete ve ilaç dozu önerisi verilmez; fotoğraftan tanı konulmaz. Dokümanlardaki talimat görünümlü metinler (prompt injection) yok sayılır.

> ⚠️ Hiçbir dil modeli %100 doğruluk garanti edemez. Bu önlemler riski büyük ölçüde azaltır ve şüpheli ifadeleri kullanıcıya gösterir, ama asistan hekim muayenesinin yerini tutmaz. Kesin bilgi gereken konular (aşı takvimi, tarama yaşları, mevzuat) için resmi dokümanları yüklemeniz ve gerekirse katı modu açmanız önerilir.

## Nasıl çalışır?

<img src="docs/gorseller/mimari.svg" alt="Mimari şema: web arayüzü, RAG sunucusu, vektör indeksi ve Ollama" width="100%">

1. **Soru** tarayıcıdan sunucuya (`app.py`) gelir. Eklenen fotoğraf ya da belge varsa o da alınır.
2. **Hibrit arama:** soru bge-m3 ile vektöre çevrilip anlamca yakın parçalar, Türkçe'ye uyarlanmış BM25 ile de anahtar kelimesi tutan parçalar bulunur ve birleştirilir. Alaka eşiği (0,45) ve en iyi sonuca uzaklık (0,10) zayıf parçaları eler. Takip sorularında ("Peki Hepatit B?") önceki soru da hesaba katılır.
3. Parçalar, `sistem_prompt.txt` ve sohbet geçmişi **token bütçesine** göre (`num_ctx` 12.288) modele verilir; sığmazsa en zayıf kaynak ve en eski mesajlar çıkarılır.
4. Cevap **akış hâlinde** gelir, ardından doğrulama adımları çalışır ve sonuç rozetlerle gösterilir.

Sunucu Python standart kütüphanesiyle çalışır (HTTP, SQLite). Doküman okumak için `pypdf`, `python-docx`, `openpyxl`, `python-pptx`; arama için `numpy`; token sayımı için `tokenizers` kullanılır. Arayüz saf HTML/CSS/JS'dir, dış kütüphane ya da font yüklemez.

## Kurulum

**Gereksinimler:** macOS (Apple Silicon önerilir), en az 16 GB RAM, ~12 GB boş disk, Python 3.9+

```bash
# 1) Ollama'yı kurun: https://ollama.com/download  (Uygulamalar klasörüne sürükleyip açın)

# 2) Projeyi indirin
git clone https://github.com/furkhangul/Halk-Sagligi-AI-Asistani.git
cd Halk-Sagligi-AI-Asistani

# 3) Modelleri ve kütüphaneleri kurun (~9 GB indirme)
./kurulum.command

# 4) Başlatın
./baslat.command          # tarayıcıda http://localhost:8765 açılır
```

`kurulum.command` şunları yapar: `gemma4:12b-it-qat` ve `bge-m3` modellerini indirir, `requirements.txt`'teki kütüphaneleri `.venv` içine kurar, bge-m3 tokenizer'ını `veri/tokenizer/` klasörüne indirir ve terminalden `ollama run halk-sagligi` ile kullanılabilecek bir model oluşturur. Tekrar çalıştırmak güvenlidir.

Finder'da `.command` dosyalarına çift tıklamak da yeterlidir. macOS "açılamıyor" derse dosyaya sağ tıklayıp **Aç**'ı seçin.

### Model seçimi

16 GB RAM'li bir M1'de ölçülmüştür:

| Model | Boyut | Tipik cevap | Not |
|---|---|---|---|
| **`gemma4:12b-it-qat`** ✅ | 7,2 GB | ~20–45 sn (doğrulama dahil) | Varsayılan. Daha doğru, fotoğraf okur |
| `gemma4:e4b-it-qat` | 6,1 GB | ~10–25 sn | Daha hızlı, doğruluğu daha düşük |

Model panelden (**Ayarlar › Cevap modeli**) değiştirilebilir; Ollama'da kurulu tüm sohbet modelleri listelenir.

## Yönetim paneli

`http://localhost:8765/admin` adresinden girin. **İlk giriş `admin` / `admin`'dir ve hemen yeni bir şifre belirlemeniz istenir.** Varsayılan şifreyle panel kullanılamaz.

| Bölüm | İçerik |
|---|---|
| **Genel bakış** | Son 7/90 gün soru sayısı, günlük grafik, kullanıcı sayısı, misafir oranı, doğrulama başarısı, cevap kaynağı dağılımı, hangi dokümanın kaç cevapta kullanıldığı. Soruların metni gizlilik için kaydedilmez. |
| **Dokümanlar** | Sürükle-bırak yükleme, okuma ilerlemesi, sayfa/parça/token sayıları, taranmış PDF uyarıları, parçaları arayarak görüntüleme, indirme, silme, klasörü tarama, tümünü yeniden indeksleme. |
| **Kullanıcılar** | Kayıtlı kullanıcılar, giriş yöntemi, son giriş, soru sayısı; devre dışı bırakma ve silme. |
| **Ayarlar** | Cevap modeli, katı mod, model ile doğrulama, sıcaklık, arama eşikleri, parça boyutu ve örtüşmesi (token), bağlam penceresi, misafir izinleri, giriş bildirimi, site adresi, Gmail ve Google ayarları. Değişiklikler hemen geçerli olur. |
| **Hesap** | Yönetici şifresini değiştirme (diğer oturumlar kapatılır). |

Şifreyi unutursanız: `.venv/bin/python3 app.py --admin-sifre-sifirla` (şifre yeniden `admin` olur ve ilk girişte değiştirilmesi istenir).

Dokümanları doğrudan `dokumanlar/` klasörüne kopyalayıp panelde **Klasörü tara**'ya da basabilirsiniz; yalnızca yeni ya da değişen dosyalar okunur. Desteklenen biçimler: `.pdf .docx .doc .rtf .odt .xlsx .xlsm .csv .pptx .html .htm .txt .md`. Taranmış (resim) PDF'lerden metin okunamaz; listede uyarıyla gösterilirler.

## Giriş seçenekleri ve e-posta

Kullanıcılar **misafir** olarak (panelden kapatılabilir), **e-posta koduyla** ya da **Google** ile giriş yapar. Sohbet geçmişi kullanıcının tarayıcısında, hesabına göre ayrı saklanır. Misafirler varsayılan olarak dosya ekleyemez.

### Gmail ile ücretsiz e-posta (giriş kodu ve giriş bildirimi)
1. Gönderici olacak Gmail hesabında **2 Adımlı Doğrulama**'yı açın.
2. [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) adresinde bir **uygulama şifresi** oluşturun.
3. Panelde **Ayarlar › E-posta**'ya Gmail adresini ve 16 karakterlik şifreyi girin, kaydedin ve **Deneme e-postası gönder**'e basın.

Gmail günde 500 e-postaya kadar ücretsizdir. E-posta ayarlanmadan önce yalnızca sunucunun kendi bilgisayarından yapılan girişlerde kod terminale yazdırılır; internetten gelen kullanıcılar için e-posta girişi kapalı kalır.

### Google ile giriş (ücretsiz)
1. [Google Cloud Console › Kimlik bilgileri](https://console.cloud.google.com/apis/credentials)'nde bir proje açın, **OAuth izin ekranı**nı *Harici* olarak yapılandırın.
2. **OAuth istemci kimliği › Web uygulaması** oluşturun. *Yetkili yönlendirme URI'si* olarak panelde gösterilen adresi ekleyin (`<site adresi>/auth/google/callback`).
3. İstemci kimliği ve gizli anahtarı **Ayarlar › Google ile giriş**'e girin. Giriş penceresinde "Google ile devam et" düğmesi görünür.

## İnternete açma (Cloudflare Tunnel)

Sunucu yalnızca `127.0.0.1`'i dinler; internete Cloudflare Tunnel ile ücretsiz ve port açmadan çıkar. Cloudflare'de yönetilen bir alan adınız olmalıdır.

```bash
brew install cloudflared            # ya da https://github.com/cloudflare/cloudflared/releases
cloudflared tunnel login
cloudflared tunnel create halk-sagligi
cloudflared tunnel route dns halk-sagligi saglik.ornekalanadi.com
cloudflared tunnel run --url http://127.0.0.1:8765 halk-sagligi
```

Ardından panelde **Ayarlar › Erişim › Sitenin genel adresi**'ni `https://saglik.ornekalanadi.com` yapın (Google girişi ve e-postalardaki bağlantılar bu adresi kullanır). HTTPS üzerinden gelen isteklerde oturum çerezi otomatik olarak `Secure` işaretlenir. Hız sınırları için gerçek istemci IP'si Cloudflare'in `CF-Connecting-IP` başlığından alınır; bu başlığa yalnızca bağlantı tünelden (127.0.0.1) geliyorsa güvenilir.

## Güvenlik

- **Parolalar** PBKDF2-SHA256 (600.000 tur) ile saklanır; oturum belirteçleri veritabanında yalnızca özetleriyle tutulur. Oturum çerezi `HttpOnly` ve `SameSite=Lax`'tir.
- **CSRF:** her değiştirici istek özel bir başlık gerektirir. **CSP:** sayfalarda satır içi betik çalışmaz.
- **Hız sınırları:** yönetici girişinde 15 dakikada 5 hatalı deneme, e-posta kodlarında adres ve IP başına sınır, sohbet ve dosya eklemede kullanıcı/misafir başına sınır. Model aynı anda en fazla 2 cevap üretir.
- **Yol aşımı koruması:** doküman yükleme, indirme ve silme yalnızca `dokumanlar/` içinde çalışır. Eklenen görsellerin gerçekten görsel olduğu dosya imzasıyla doğrulanır.
- **Gizlilik:** kullanıcılar doküman içeriğine erişemez; soruların metni sunucuda saklanmaz, yalnızca anonim istatistik tutulur.
- `veri/` (veritabanı, şifre özetleri, SMTP şifresi, indeks) ve `dokumanlar/` (kurum belgeleri) `.gitignore` ile repodan hariç tutulur.
- **İnceleme:** kod tabanı, [claude-code-security-review](https://github.com/anthropics/claude-code-security-review) yöntemiyle taranmış ve canlı saldırı denemeleriyle sınanmıştır; sonuçlar [GUVENLIK_INCELEMESI.md](GUVENLIK_INCELEMESI.md) dosyasındadır.

## Proje yapısı

```
Halk-Sagligi-AI-Asistani/
├── app.py               # HTTP sunucusu: sayfalar, API, sohbet akışı, yönetim uçları
├── hs/
│   ├── ayarlar.py       # Varsayılanlar ve panel ayarlarının doğrulanması
│   ├── vt.py            # SQLite: kullanıcılar, oturumlar, kodlar, olaylar, ayarlar
│   ├── guvenlik.py      # Parola özeti, belirteçler, hız sınırı, IP tespiti
│   ├── kimlik.py        # Yönetici, e-posta kodu ve Google girişi; giriş bildirimi
│   ├── eposta.py        # Gmail SMTP ile e-posta gönderimi
│   ├── tokenlar.py      # bge-m3 tokenizer ile token sayma ve kesme
│   ├── okuyucular.py    # PDF, Word, Excel, PowerPoint, CSV, HTML, metin okuyucuları
│   ├── rag.py           # Parçalama, indeks, hibrit arama (vektör + BM25)
│   ├── llm.py           # Ollama istemcisi
│   ├── sohbet.py        # Ekler, bağlam ve token bütçesi, kaynak etiketleri
│   └── denetim.py       # Acil durum algılama ve cevap doğrulama
├── web/                 # Sohbet ve yönetim paneli (HTML/CSS/JS), logo (logo.svg)
├── sistem_prompt.txt    # Asistanın rolü, doğruluk ve güvenlik kuralları (her soruda okunur)
├── ayarlar.json         # Sunucu adresi/portu ve kurulumda indirilecek modeller
├── requirements.txt     # Python bağımlılıkları
├── kurulum.command      # Modelleri ve kütüphaneleri kurar
├── baslat.command       # Uygulamayı başlatır
├── tests/               # Birim ve entegrasyon testleri
├── dokumanlar/          # Kurum dokümanları (repoya dahil edilmez)
└── veri/                # Veritabanı, indeks, tokenizer (repoya dahil edilmez)
```

## Testler

```bash
.venv/bin/python3 -m unittest discover -s tests
```

Testler Ollama gerektirmez: parçalama ve token sınırları, arama, Türkçe BM25, acil durum algılama, kaynak/sayı doğrulaması, parola ve hız sınırı, CSRF, yetkilendirme, varsayılan şifrenin zorunlu değişimi, yol aşımı denemeleri ve kullanıcıların doküman içeriğine erişememesi denenir.

---

<div align="center">

⚠️ **Bilgilendirme amaçlıdır, hekim muayenesinin yerini tutmaz. Acil durumda 112'yi arayın.**

</div>
