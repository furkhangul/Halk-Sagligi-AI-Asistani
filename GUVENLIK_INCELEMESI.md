# Güvenlik İncelemesi

**Yöntem:** [anthropics/claude-code-security-review](https://github.com/anthropics/claude-code-security-review)
deposundaki `security-review` komutunun yöntemi, bu projenin tamamına uygulandı: yalnızca güvenle
(>%80) sömürülebilir bulgular raporlanır; hizmet reddi, hız sınırı eksiği, kuramsal yarış durumları,
eski kütüphane ve dokümantasyon bulguları kapsam dışıdır.
Bu bir GitHub Action'dır ve API anahtarı ile bir pull request ister; burada yöntemi elle, tüm kod
tabanı üzerinde uyguladık. İnceleme 28 Aralık 2026 tarihli kod (`c711bcb` ve sonrası) içindir.

## Sonuç

**Yüksek güvenle sömürülebilir açık bulunmadı.**

İncelenen: `app.py`, `hs/guvenlik.py`, `hs/kimlik.py`, `hs/sohbet.py`, `hs/rag.py`, `hs/okuyucular.py`,
`hs/eposta.py`, `hs/ayarlar.py`, `hs/vt.py`, `web/sohbet.js`, `web/admin.js`.

Canlı sınama (geçici sunucuya karşı 18 saldırı denemesi) sonucu: 17 engellendi; 1 sonuç yanlış alarmdı
(`/api/admin/docs` gerçek bir uç değil, 404 döner).

## Kategori kategori

| Kategori | Durum | Gerekçe |
|---|---|---|
| SQL enjeksiyonu | Temiz | Tüm sorgular `?` parametreleriyle; değer birleştirme yok. |
| Komut enjeksiyonu | Temiz | `subprocess` yalnızca sabit programlarla (`sips`, `textutil`, OCR aracı), argüman listesi, `shell=True` yok, sabit ortam. Dosya adı yalnızca geçici dizindeki sabit adlara yazılır. |
| `eval` / `exec` / `pickle` / `yaml` | Temiz | Hiçbiri kullanılmıyor. |
| Yol gezinmesi | Temiz | `safe_doc_path` bölümleri ayıklar, noktalı dosyaları ve sembolik bağları reddeder, `realpath` ile kök dizini doğrular. Statik dosyalar sabit izin listesinden sunulur. |
| XXE / ZIP bombası | Temiz | OOXML/ODT arşivleri açılmadan önce boyut, oran, öğe sayısı ve `<!ENTITY` / `<!DOCTYPE` için denetlenir; kullanıcı yüklemelerinde daha sıkı sınırlar. |
| XSS | Temiz | Her `innerHTML` değeri `esc()` ile kaçışlanır (Google adı/e-postası, dosya adları, kaynak adları, doğrulama uyarıları dahil). CSP `script-src 'self'` (satır içi betik yok). |
| Kimlik doğrulama | Temiz | PBKDF2-SHA256 (600.000 tur), sabit zamanlı karşılaştırma, kullanıcı yokken sahte özetle zamanlama eşitleme, kaba kuvvet sınırı (IP + genel), tek kullanımlık HMAC'li e-posta kodu (5 deneme), OAuth'ta PKCE S256 + state çerezi. |
| Yetkilendirme | Temiz | Tüm `/api/admin/*` uçları `require_admin` arkasında. Varsayılan `admin` şifresiyle giriş ve şifre değiştirme yalnızca bu bilgisayardan (tünel/vekil başlığı yokken) yapılabilir. |
| CSRF | Temiz | `X-HS` özel başlığı + `Sec-Fetch-Site` + Origin denetimi; çerez `HttpOnly`, `SameSite=Lax`, https'te `Secure`. |
| SSRF | Temiz | SMTP sunucusu ve portu izin listesiyle doğrulanır; bağlantı anında DNS çözülüp loopback/link-local/metadata adresleri reddedilir. |
| Sırlar | Temiz | Depoda ve git geçmişinde gerçek sır yok (taramayla doğrulandı). `veri/`, `dokumanlar/`, `modeller/` git dışı. Veritabanı dosyaları 0600/0700. |
| Prompt enjeksiyonu | Azaltılmış | Sınır etiketleri veri içinden taklit edilemez (`_neutralize_tags`); kullanıcı dosyaları ayrı etiketle verilir; yanıt ayrıca kaynakla doğrulanır. (Kullanıcı içeriğinin modele girmesi tek başına bulgu sayılmaz.) |

## Gözlemler (bulgu değil, sertleştirme önerileri)

Aşağıdakiler sömürülebilir açık değildir; yöntemin dışlama kurallarına göre raporlanmaz, ancak not edilir.

1. **Varsayılan şifre `admin`.** Tasarım gereği ilk girişte zorunlu değişim istenir ve bu yalnızca yerel
   makineden yapılabilir. Şifre sıfırlandığında (`--admin-sifre-sifirla`) aynı koruma devreye girer.
   İnternete açmadan önce şifreyi değiştirin.
2. **Sıfırlama komutu yerel erişim ister.** `python3 app.py --admin-sifre-sifirla` yalnızca bu
   bilgisayarda çalıştırılabilir; bilgisayara erişimi olan herkes admin şifresini sıfırlayabilir. Dosya
   sistemi erişimi zaten tam yetki sayıldığı için bulgu değildir.
3. **Cloudflare Tunnel.** İnternete açarken `CF-Connecting-IP` yalnızca bağlantı loopback'ten
   geldiğinde güvenilir sayılır; tüneli başka bir vekille değiştirirseniz bu varsayımı yeniden gözden
   geçirin.
4. **Taranmış PDF OCR'ı** yalnızca yönetici dokümanlarında çalışır (kullanıcı yüklemelerinde kapalı);
   kullanıcı yüklemeleri sıkı sınırlarla okunur.

## Nasıl yeniden çalıştırılır

```bash
.venv/bin/python3 -m unittest discover -s tests   # 46 test, güvenlik testleri dahil
```

Güvenlik regresyon testleri `tests/test_sunucu.py` içinde (`test_03_csrf_required`,
`test_05_admin_endpoints_need_login`, `test_06_default_password_must_be_changed`,
`test_09_security_hardening` ve ilgili modül testleri).
