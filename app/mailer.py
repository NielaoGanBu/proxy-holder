"""Outgoing mail. Node alerts, the test mail and registration codes all use the SMTP settings from 系统设置."""
import asyncio
import html as _html
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr

import db

BRAND = "Babel Host"
LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "email-logo.png")
LOGO_CID = "logo@babel-host"

# same palette as the console's :root tokens in style.css
C = {"bg": "#f5f6f8", "panel": "#ffffff", "text": "#1d2129", "muted": "#555c69", "line": "#e5e7eb",
     "accent": "#2f6fed", "accent_weak": "#e8f0fe", "ok": "#16a34a", "bad": "#dc2626"}
FONT = "-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei','Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Courier New',monospace"
DEFAULT_FOOTER = "这是一封自动发送的邮件，请勿直接回复。"


# ---------- template ----------

def render(title, intro="", *, preheader="", code=None, code_hint="", facts=(), sections=(), button=None,
           note="", footer=""):
    """Build the (plain text, HTML) bodies of a branded mail.

    facts:    [(label, value)] shown as a small table
    sections: [{"title": str, "tone": "ok" | "bad", "items": [(main, sub, aside)]}]
    button:   (label, url)
    Every value is escaped here; callers pass plain text."""
    e = _html.escape
    footer = footer or DEFAULT_FOOTER

    # ----- plain text -----
    t = [title, ""]
    if intro:
        t += [intro, ""]
    if code:
        t += [f"验证码：{code}"] + ([code_hint] if code_hint else []) + [""]
    if facts:
        t += [f"{k}：{v}" for k, v in facts] + [""]
    for s in sections:
        mark = "✗" if s.get("tone") == "bad" else "✓"
        t.append(s["title"])
        t += ["  " + "  ".join(x for x in (mark, main, sub, aside) if x) for main, sub, aside in s["items"]]
        t.append("")
    if button:
        t += [f"{button[0]}：{button[1]}", ""]
    if note:
        t += [note, ""]
    t += ["—", f"{BRAND} · {footer}"]
    text = "\n".join(t)

    # ----- HTML (table layout + inline styles so it survives Gmail / QQ / Outlook) -----
    p = []
    p.append(f'<h1 class="bh-text" style="margin:0 0 12px;font-size:22px;line-height:1.35;font-weight:650;color:{C["text"]}">{e(title)}</h1>')
    if intro:
        p.append(f'<p class="bh-muted" style="margin:0;font-size:15px;line-height:1.7;color:{C["muted"]}">{e(intro)}</p>')
    if code:
        p.append(
            f'<div class="bh-code" style="margin:26px 0 0;padding:20px 12px;background:{C["accent_weak"]};border-radius:12px;text-align:center">'
            f'<span class="bh-code-text" style="display:inline-block;padding-left:10px;font-family:{MONO};font-size:34px;line-height:1.2;'
            f'font-weight:700;letter-spacing:10px;color:{C["accent"]}">{e(code)}</span></div>')
        if code_hint:
            p.append(f'<p class="bh-muted" style="margin:10px 0 0;font-size:13px;color:{C["muted"]};text-align:center">{e(code_hint)}</p>')
    if facts:
        rows = "".join(
            f'<tr><td class="bh-muted bh-line" style="padding:10px 12px 10px 0;width:88px;vertical-align:top;font-size:13px;'
            f'color:{C["muted"]};border-bottom:1px solid {C["line"]};white-space:nowrap">{e(k)}</td>'
            f'<td class="bh-text bh-line" style="padding:10px 0;font-size:14px;color:{C["text"]};border-bottom:1px solid {C["line"]};'
            f'word-break:break-all">{e(v)}</td></tr>' for k, v in facts)
        p.append(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
                 f'style="margin:22px 0 0;border-collapse:collapse;border-top:1px solid {C["line"]}" class="bh-line">{rows}</table>')
    for s in sections:
        tone = C["bad"] if s.get("tone") == "bad" else C["ok"]
        mark = "✗" if s.get("tone") == "bad" else "✓"
        items = "".join(
            f'<tr><td class="bh-line" style="width:22px;padding:10px 0;vertical-align:top;font-size:14px;font-weight:700;color:{tone};'
            f'border-bottom:1px solid {C["line"]}">{mark}</td>'
            f'<td class="bh-line" style="padding:10px 8px 10px 0;vertical-align:top;border-bottom:1px solid {C["line"]}">'
            f'<div class="bh-text" style="font-size:14px;font-weight:600;color:{C["text"]};word-break:break-all">{e(main)}</div>'
            + (f'<div class="bh-muted" style="margin-top:2px;font-size:12px;color:{C["muted"]};word-break:break-all">{e(sub)}</div>' if sub else "")
            + f'</td><td class="bh-line" style="padding:10px 0;vertical-align:top;text-align:right;white-space:nowrap;font-size:13px;'
            f'color:{tone};border-bottom:1px solid {C["line"]}">{e(aside or "")}</td></tr>'
            for main, sub, aside in s["items"])
        p.append(
            f'<div style="margin:26px 0 4px;font-size:13px;font-weight:650;color:{C["text"]}" class="bh-text">'
            f'<span style="display:inline-block;width:8px;height:8px;margin-right:8px;border-radius:50%;background:{tone};vertical-align:1px"></span>'
            f'{e(s["title"])}</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse">{items}</table>')
    if button:
        p.append(
            f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:28px 0 0"><tr>'
            f'<td style="border-radius:10px;background:{C["accent"]}">'
            f'<a href="{e(button[1], quote=True)}" target="_blank" style="display:inline-block;padding:12px 24px;font-size:15px;'
            f'font-weight:600;color:#ffffff;text-decoration:none;border-radius:10px">{e(button[0])}</a></td></tr></table>')
    if note:
        p.append(f'<p class="bh-muted" style="margin:26px 0 0;font-size:13px;line-height:1.7;color:{C["muted"]}">{e(note)}</p>')

    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">
<title>{e(title)}</title>
<style>
@media (prefers-color-scheme: dark) {{
  .bh-bg {{ background:#0f1115 !important; }}
  .bh-card {{ background:#171a21 !important; border-color:#2a2f3a !important; }}
  .bh-text {{ color:#e6e8ec !important; }}
  .bh-muted {{ color:#9aa3b2 !important; }}
  .bh-line {{ border-color:#2a2f3a !important; }}
  .bh-code {{ background:#1d2740 !important; }}
  .bh-code-text {{ color:#8fb0ff !important; }}
}}
@media (max-width:600px) {{
  .bh-pad {{ padding:26px 22px !important; }}
  .bh-code-text {{ font-size:28px !important; letter-spacing:6px !important; padding-left:6px !important; }}
}}
</style>
</head>
<body class="bh-bg" style="margin:0;padding:0;background:{C["bg"]};-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;mso-hide:all">{e(preheader or intro or title)}</div>
<table role="presentation" class="bh-bg" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{C["bg"]}">
<tr><td align="center" style="padding:36px 12px 28px;font-family:{FONT}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px">
<tr><td style="padding:0 4px 18px">
  <table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
    <td style="padding-right:10px"><img src="cid:{LOGO_CID}" width="30" height="30" alt="" style="display:block;border:0;border-radius:8px"></td>
    <td class="bh-text" style="font-family:{FONT};font-size:17px;font-weight:650;color:{C["text"]}">{BRAND}</td>
  </tr></table>
</td></tr>
<tr><td class="bh-card" style="background:{C["panel"]};border:1px solid {C["line"]};border-radius:16px">
  <div style="height:4px;background:{C["accent"]};border-radius:16px 16px 0 0;font-size:0;line-height:0">&nbsp;</div>
  <div class="bh-pad" style="padding:32px 36px 36px;font-family:{FONT}">
{chr(10).join(p)}
  </div>
</td></tr>
<tr><td class="bh-muted" align="center" style="padding:20px 16px 0;font-family:{FONT};font-size:12px;line-height:1.7;color:{C["muted"]}">
  {e(footer)}<br>© {BRAND}
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""
    return text, html


# ---------- sending ----------

def split_addresses(value):
    return [a.strip() for a in (value or "").replace("；", ";").replace(",", ";").split(";") if a.strip()]


def admin_recipients():
    return split_addresses(db.get_setting("alert_to"))


def smtp_ready():
    return bool(db.get_setting("smtp_host"))


def _sender():
    sender = db.get_setting("smtp_from") or db.get_setting("smtp_user") or ""
    name, addr = parseaddr(sender)
    return sender if name or not addr else formataddr((BRAND, addr))


def _send(subject, text, html=None, to=None):
    host = db.get_setting("smtp_host")
    to = list(to) if to else admin_recipients()
    if not host or not to:
        raise RuntimeError("未配置 SMTP 服务器或收件邮箱")
    port = db.get_int("smtp_port", 465)
    security = db.get_setting("smtp_security") or "ssl"
    user = db.get_setting("smtp_user")
    pw = db.get_setting("smtp_pass")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = _sender()
    msg["To"] = ", ".join(to)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
        if f"cid:{LOGO_CID}" in html and os.path.exists(LOGO_PATH):
            with open(LOGO_PATH, "rb") as f:
                msg.get_payload()[1].add_related(f.read(), maintype="image", subtype="png",
                                                 cid=f"<{LOGO_CID}>", disposition="inline", filename="logo.png")
    ctx = ssl.create_default_context()
    if security == "ssl":
        s = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx)
    else:
        s = smtplib.SMTP(host, port, timeout=20)
    try:
        if security == "starttls":
            s.starttls(context=ctx)
        if user:
            s.login(user, pw)
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except smtplib.SMTPException:
            pass
    return msg


async def send(subject, text, html=None, to=None):
    """Send to `to`, or to the admin alert addresses (系统设置 → 收件邮箱) when not given."""
    return await asyncio.to_thread(_send, subject, text, html, to)
