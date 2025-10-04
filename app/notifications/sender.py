import os
import smtplib
from email.message import EmailMessage
from typing import Optional
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pathlib import Path

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates" / "notifications"
env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"])
)

SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
EMAIL_FROM = os.getenv("EMAIL_FROM", "noreply@example.com")

def render_template(name: str, context: dict) -> (str, str):
    html = env.get_template(name + ".html.j2").render(**context)
    try:
        text = env.get_template(name + ".txt.j2").render(**context)
    except Exception:
        import re
        text = re.sub('<[^<]+?>', '', html)
    return html, text

def send_email(to: str, subject: str, template_name: Optional[str] = None, context: Optional[dict] = None, html: Optional[str] = None, text: Optional[str] = None):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = EMAIL_FROM
    msg["To"] = to

    if template_name:
        html, text = render_template(template_name, context or {})
    if html:
        msg.set_content(text or "", subtype="plain")
        msg.add_alternative(html, subtype="html")
    else:
        msg.set_content(text or "")

    if not SMTP_HOST:
        raise RuntimeError("SMTP_HOST not configured")
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as s:
        s.starttls()
        if SMTP_USER and SMTP_PASS:
            s.login(SMTP_USER, SMTP_PASS)
        s.send_message(msg)
