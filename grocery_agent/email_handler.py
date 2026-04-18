import email
import imaplib
import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.header import decode_header as _decode_header_raw
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

logger = logging.getLogger(__name__)

TRIGGER_PHRASE = "build my grocery list"


@dataclass
class IncomingEmail:
    uid: str
    from_addr: str
    subject: str
    body: str
    message_id: Optional[str] = None


def _decode_header(value: str) -> str:
    parts = _decode_header_raw(value or "")
    out = []
    for part, charset in parts:
        if isinstance(part, bytes):
            out.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            out.append(part)
    return "".join(out)


def _extract_body(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                charset = part.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace")
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="replace")
    return ""


def _imap_connect(host: str, port: int, user: str, password: str, ssl_enabled: bool):
    if ssl_enabled:
        conn = imaplib.IMAP4_SSL(host, port)
    else:
        conn = imaplib.IMAP4(host, port)
    conn.login(user, password)
    return conn


def fetch_trigger_emails(
    host: str,
    port: int,
    user: str,
    password: str,
    ssl_enabled: bool,
    trigger_from: str,
) -> list[IncomingEmail]:
    try:
        conn = _imap_connect(host, port, user, password, ssl_enabled)
        conn.select("INBOX")
        _, data = conn.search(None, "UNSEEN")
        uids = data[0].split() if data[0] else []

        results = []
        for uid in uids:
            _, msg_data = conn.fetch(uid, "(RFC822)")
            raw = msg_data[0][1]
            msg = email.message_from_bytes(raw)

            from_addr = _decode_header(msg.get("From", ""))
            subject = _decode_header(msg.get("Subject", ""))
            body = _extract_body(msg)

            if trigger_from and trigger_from.lower() not in from_addr.lower():
                continue

            if TRIGGER_PHRASE not in (subject + " " + body).lower():
                continue

            results.append(IncomingEmail(
                uid=uid.decode(),
                from_addr=from_addr,
                subject=subject,
                body=body,
                message_id=msg.get("Message-ID"),
            ))

        conn.logout()
        return results

    except Exception:
        logger.exception("Error fetching emails")
        return []


def mark_as_read(host: str, port: int, user: str, password: str, ssl_enabled: bool, uid: str) -> None:
    try:
        conn = _imap_connect(host, port, user, password, ssl_enabled)
        conn.select("INBOX")
        conn.store(uid, "+FLAGS", "\\Seen")
        conn.logout()
    except Exception:
        logger.exception("Error marking email as read")


def send_reply(
    smtp_host: str,
    smtp_port: int,
    smtp_user: str,
    smtp_password: str,
    to_addr: str,
    subject: str,
    body: str,
    in_reply_to: Optional[str] = None,
) -> None:
    msg = MIMEMultipart("alternative")
    msg["From"] = smtp_user
    msg["To"] = to_addr
    msg["Subject"] = subject
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to

    msg.attach(MIMEText(body, "plain"))

    # Minimal markdown → HTML: bold and line breaks
    html = body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    parts = html.split("**")
    html_parts = []
    for i, part in enumerate(parts):
        html_parts.append("<strong>" + part + "</strong>" if i % 2 == 1 else part)
    html = "<br>".join("".join(html_parts).splitlines())
    html = f"<html><body style='font-family:sans-serif;line-height:1.6'>{html}</body></html>"
    msg.attach(MIMEText(html, "html"))

    ctx = ssl.create_default_context()
    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.ehlo()
        server.starttls(context=ctx)
        server.login(smtp_user, smtp_password)
        server.sendmail(smtp_user, to_addr, msg.as_string())

    logger.info("Reply sent to %s", to_addr)
