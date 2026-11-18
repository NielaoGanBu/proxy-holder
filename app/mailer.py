"""SMTP alert mail."""
import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import db


def _send(subject, body):
    host = db.get_setting("smtp_host")
    to = [a.strip() for a in (db.get_setting("alert_to") or "").replace("；", ";").replace(",", ";").split(";") if a.strip()]
    if not host or not to:
        raise RuntimeError("未配置 SMTP 服务器或收件邮箱")
    port = db.get_int("smtp_port", 465)
    security = db.get_setting("smtp_security") or "ssl"
    user = db.get_setting("smtp_user")
    pw = db.get_setting("smtp_pass")
    sender = db.get_setting("smtp_from") or user
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    msg.set_content(body)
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


async def send(subject, body):
    await asyncio.to_thread(_send, subject, body)
