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

# Style B (品牌页眉): the title sits in a coloured header whose colour follows the mail's tone, and the card body
# below holds the details. Colours come from the console's tokens in style.css.
INK, MUTED, LINE = "#1b2130", "#5a6273", "#e3e8f0"
PAGE, PANEL, SOFT = "#eef2f8", "#ffffff", "#f6f8fc"
HEADER = {"info": ("#2f6fed", "#1d4bc4"), "bad": ("#d92d20", "#a8211a"), "ok": ("#16a34a", "#0f7a37")}
PILL = {"bad": ("#fde7e5", "#b42318"), "ok": ("#dcf5e4", "#146c34")}
FONT = "-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei','Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Courier New',monospace"
DEFAULT_FOOTER = "这是一封自动发送的邮件，请勿直接回复。"
_T = 'role="presentation" cellpadding="0" cellspacing="0" border="0"'
_DARK_CSS = """@media (prefers-color-scheme: dark) {
  .bh-page { background:#0d1117 !important; }
  .bh-card { background:#161b24 !important; }
  .bh-text { color:#e8ebf1 !important; }
  .bh-muted { color:#9aa3b2 !important; }
  .bh-line { border-color:#283040 !important; }
  .bh-soft { background:#1d2431 !important; }
  .bh-tile { background:#1a2440 !important; border-color:#2f3f66 !important; color:#9db8ff !important; }
}
@media (max-width:480px) {
  .bh-outer { padding:16px 8px !important; }
  .bh-pad { padding-left:20px !important; padding-right:20px !important; }
  .bh-h1 { font-size:21px !important; }
  .bh-tile { height:50px !important; font-size:24px !important; }
}"""


# ---------- template ----------

def render(title, intro="", *, tone="info", preheader="", code=None, code_hint="", facts=(), sections=(),
           button=None, note="", footer=""):
    """Build the (plain text, HTML) bodies of a branded mail.

    tone:     header colour, "info" (blue), "bad" (red, something went offline) or "ok" (green, all recovered)
    facts:    [(label, value)] shown in a shaded box
    sections: [{"title": str, "tone": "ok" | "bad", "items": [(main, sub, aside)]}]
    button:   (label, url)
    Every value is escaped here; callers pass plain text."""
    e = _html.escape
    footer = footer or DEFAULT_FOOTER
    head = HEADER.get(tone, HEADER["info"])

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
    if intro:
        p.append(f'<p class="bh-muted" style="margin:0;font-size:15px;line-height:1.75;color:{MUTED}">{e(intro)}</p>')
    if code:
        # Fluid tiles in two groups of three: percentage widths keep them inside narrow phone screens even in
        # mail apps that drop the <style> block, and the wider middle gap makes the code easier to read.
        tile = (f'<td class="bh-tile" width="14%" align="center" style="width:14%;height:56px;background:#f3f6fd;border:1px solid #d4def3;'
                f'border-radius:10px;font-family:{MONO};font-size:26px;line-height:1;font-weight:700;color:#1d4bc4">{{}}</td>')
        gap = '<td width="{0}%" style="width:{0}%;font-size:0;line-height:0">&nbsp;</td>'
        cells = []
        for i, d in enumerate(code):
            if i:
                cells.append(gap.format(6 if i == len(code) // 2 else 2.5))
            cells.append(tile.format(e(d)))
        p.append(f'<table {_T} width="100%" align="center" style="max-width:360px;margin:26px auto 0;table-layout:fixed">'
                 f'<tr>{"".join(cells)}</tr></table>')
        if code_hint:
            p.append(f'<p class="bh-muted" style="margin:12px 0 0;font-size:13px;color:{MUTED};text-align:center">{e(code_hint)}</p>')
    if facts:
        rows = "".join(
            f'<tr><td class="bh-muted" style="padding:8px 12px 8px 0;width:84px;font-size:13px;color:{MUTED};white-space:nowrap;vertical-align:top">{e(k)}</td>'
            f'<td class="bh-text" style="padding:8px 0;font-size:14px;font-weight:500;color:{INK};word-break:break-all">{e(v)}</td></tr>'
            for k, v in facts)
        p.append(f'<table {_T} width="100%" class="bh-soft" style="margin:24px 0 0;background:{SOFT};border-radius:12px">'
                 f'<tr><td style="padding:10px 18px"><table {_T} width="100%">{rows}</table></td></tr></table>')
    for s in sections:
        bg, fg = PILL["bad" if s.get("tone") == "bad" else "ok"]
        items = "".join(
            f'<tr><td class="bh-line" style="padding:13px 8px 13px 0;border-bottom:1px solid {LINE};vertical-align:middle">'
            f'<div class="bh-text" style="font-size:14px;font-weight:600;color:{INK};word-break:break-all">{e(main)}</div>'
            + (f'<div class="bh-muted" style="margin-top:2px;font-size:12px;color:{MUTED};word-break:break-all">{e(sub)}</div>' if sub else "")
            + f'</td><td class="bh-line" style="padding:13px 0;border-bottom:1px solid {LINE};text-align:right;vertical-align:middle">'
            + (f'<span style="display:inline-block;padding:3px 10px;border-radius:99px;background:{bg};color:{fg};font-size:12px;'
               f'font-weight:600;white-space:nowrap">{e(aside)}</span>' if aside else "")
            + '</td></tr>'
            for main, sub, aside in s["items"])
        p.append(f'<p class="bh-text" style="margin:26px 0 2px;font-size:14px;font-weight:650;color:{INK}">{e(s["title"])}</p>'
                 f'<table {_T} width="100%" style="border-collapse:collapse">{items}</table>')
    if button:
        p.append(f'<table {_T} width="100%" style="margin:28px 0 0"><tr><td align="center" style="background:{head[0]};border-radius:10px">'
                 f'<a href="{e(button[1], quote=True)}" target="_blank" style="display:block;padding:13px 20px;font-size:15px;'
                 f'font-weight:600;color:#ffffff;text-decoration:none">{e(button[0])}</a></td></tr></table>')
    if note:
        p.append(f'<p class="bh-muted bh-line" style="margin:24px 0 0;padding-top:18px;border-top:1px solid {LINE};font-size:13px;'
                 f'line-height:1.7;color:{MUTED}">{e(note)}</p>')

    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">
<title>{e(title)}</title>
<style>
{_DARK_CSS}
</style>
</head>
<body class="bh-page" style="margin:0;padding:0;background:{PAGE};-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;mso-hide:all">{e(preheader or intro or title)}</div>
<table {_T} width="100%" class="bh-page" style="background:{PAGE}">
<tr><td class="bh-outer" align="center" style="padding:32px 12px;font-family:{FONT}">
<table {_T} width="100%" style="max-width:560px">
<tr><td class="bh-pad" style="background:{head[0]};background-image:linear-gradient(135deg,{head[0]},{head[1]});border-radius:16px 16px 0 0;padding:26px 28px 28px">
  <table {_T}><tr>
    <td style="padding-right:10px"><img src="cid:{LOGO_CID}" width="30" height="30" alt="" style="display:block;border:2px solid rgba(255,255,255,.45);border-radius:8px"></td>
    <td style="font-size:14px;font-weight:600;color:#ffffff">{BRAND}</td>
  </tr></table>
  <h1 class="bh-h1" style="margin:22px 0 0;font-size:24px;line-height:1.3;font-weight:700;color:#ffffff">{e(title)}</h1>
</td></tr>
<tr><td class="bh-card bh-pad" style="background:{PANEL};border-radius:0 0 16px 16px;padding:28px 28px 32px">
{chr(10).join(p)}
</td></tr>
<tr><td class="bh-muted" align="center" style="padding:20px 16px 0;font-size:12px;line-height:1.7;color:#7a8396">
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
