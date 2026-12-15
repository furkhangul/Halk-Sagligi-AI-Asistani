"""Ücretsiz e-posta gönderimi (Gmail SMTP + uygulama şifresi, günde 500 e-postaya kadar).

Gönderim arka planda yapılır; e-posta sunucusu yavaşsa kullanıcı beklemez.
"""
import html
import smtplib
import ssl
import threading
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from . import ayarlar, guvenlik


def configured():
    return bool(ayarlar.get("smtp_user") and ayarlar.get("smtp_password") and ayarlar.get("smtp_host"))


def _send_now(to, subject, text, html_body=None):
    if not guvenlik.valid_email(to):
        raise ValueError("Geçersiz alıcı e-posta adresi")
    if guvenlik.has_ctrl(subject):
        raise ValueError("Geçersiz e-posta konusu")
    host = ayarlar.get("smtp_host")
    port = int(ayarlar.get("smtp_port"))
    user = (ayarlar.get("smtp_user") or "").strip()
    password = ayarlar.get("smtp_password") or ""
    from_name = guvenlik.strip_ctrl(ayarlar.get("smtp_from_name") or "Halk Sağlığı Asistanı")[:100]
    if guvenlik.has_ctrl(user) or not guvenlik.valid_email(user):
        raise ValueError("Geçersiz gönderici e-posta adresi")
    host = guvenlik.ensure_safe_smtp_target(host, port)

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, user))
    msg["To"] = to
    msg["Message-ID"] = make_msgid(domain=user.split("@")[-1] if "@" in user else None)
    msg.set_content(text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=20) as s:
            s.ehlo()
            s.login(user, password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=20) as s:
            s.ehlo()
            s.starttls(context=ctx)
            s.ehlo()
            s.login(user, password)
            s.send_message(msg)


def send(to, subject, text, html_body=None, background=True):
    """E-posta gönderir. background=False ise hatayı yükseltir (panelden test için)."""
    if not configured():
        raise RuntimeError("E-posta gönderimi ayarlanmamış (Admin paneli > Ayarlar > E-posta)")
    if not background:
        _send_now(to, subject, text, html_body)
        return

    def run():
        try:
            _send_now(to, subject, text, html_body)
        except Exception as e:
            print("  ! E-posta gönderilemedi (%s): %s" % (to, type(e).__name__))
    threading.Thread(target=run, daemon=True).start()


def layout(title, body_html):
    """Tüm e-postalar için sade, erişilebilir şablon."""
    return """<!doctype html><html lang="tr"><body style="margin:0;background:#f4f7f6;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;color:#10201b">
<table role="presentation" width="100%%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:32px 16px">
<table role="presentation" width="100%%" style="max-width:480px;background:#fff;border-radius:16px;padding:32px" cellpadding="0" cellspacing="0">
<tr><td style="font-size:14px;color:#0b6b55;font-weight:700;padding-bottom:16px">Halk Sağlığı Asistanı</td></tr>
<tr><td><h1 style="font-size:20px;margin:0 0 12px">%s</h1>%s</td></tr>
<tr><td style="padding-top:24px;font-size:12px;color:#5b6b66">Bu e-posta otomatik gönderildi. Siz istemediyseniz dikkate almayın.</td></tr>
</table></td></tr></table></body></html>""" % (html.escape(title), body_html)


def send_code(to, code):
    text = ("Giriş kodunuz: %s\n\nKod 10 dakika geçerlidir. Bu kodu kimseyle paylaşmayın.\n"
            "Giriş yapmaya çalışan siz değilseniz bu e-postayı dikkate almayın." % code)
    body = ('<p style="font-size:15px;line-height:1.5">Giriş kodunuz:</p>'
            '<p style="font-size:32px;font-weight:700;letter-spacing:8px;margin:8px 0 16px">%s</p>'
            '<p style="font-size:14px;line-height:1.5;color:#3b4a45">Kod 10 dakika geçerlidir. Bu kodu kimseyle paylaşmayın.</p>'
            % html.escape(code))
    send(to, "Giriş kodunuz: %s" % code, text, layout("Giriş kodunuz", body))


def send_login_notice(to, when, device, ip):
    text = ("Hesabınıza yeni bir giriş yapıldı.\n\nZaman: %s\nCihaz: %s\nIP: %s\n\n"
            "Bu siz değilseniz yöneticiyle iletişime geçin." % (when, device, ip))
    rows = "".join('<tr><td style="padding:4px 12px 4px 0;color:#5b6b66">%s</td><td>%s</td></tr>'
                   % (html.escape(k), html.escape(v)) for k, v in (("Zaman", when), ("Cihaz", device), ("IP", ip)))
    body = ('<p style="font-size:15px;line-height:1.5">Hesabınıza yeni bir giriş yapıldı.</p>'
            '<table role="presentation" style="font-size:14px;margin:12px 0">%s</table>'
            '<p style="font-size:14px;line-height:1.5;color:#3b4a45">Bu siz değilseniz yöneticiyle iletişime geçin.</p>' % rows)
    send(to, "Hesabınıza yeni giriş yapıldı", text, layout("Yeni giriş", body))
