"""Email delivery adapters for magic-link login.

The default local adapter writes messages to ``logs/magic_links.log``. It never
prints the token to stdout, never opens a real network connection, and creates
the log with owner-only permissions. SMTP/Resend adapters are configuration
driven; no credentials are stored in this repository.
"""

from __future__ import annotations

import json
import logging
import os
import smtplib
import ssl
import urllib.error
import urllib.request
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

from .settings import Settings

logger = logging.getLogger("langlab.email")

ROOT = Path(__file__).resolve().parents[1]
SUBJECT = "LangLab 登录链接 / Sign in to LangLab"


class EmailAdapter(Protocol):
    def send_magic_link(self, to: str, link: str, expires_minutes: int) -> None: ...


def _message(to: str, link: str, expires_minutes: int) -> tuple[str, str]:
    text = (
        "你好，\n\n"
        f"点击下面的链接登录 LangLab（{expires_minutes} 分钟内有效，仅可使用一次）：\n"
        f"{link}\n\n"
        "如果这不是你发起的请求，请忽略这封邮件。\n\n"
        "— LangLab\n"
    )
    html = (
        "<p>你好，</p>"
        f"<p>点击下面的链接登录 LangLab（{expires_minutes} 分钟内有效，仅可使用一次）：</p>"
        f'<p><a href="{link}">{link}</a></p>'
        "<p>如果这不是你发起的请求，请忽略这封邮件。</p>"
        "<p>— LangLab</p>"
    )
    return text, html


class ConsoleEmailAdapter:
    """Local development adapter: append a JSON line to a 0600 log file."""

    def __init__(self, log_path: str) -> None:
        path = Path(log_path)
        self.path = path if path.is_absolute() else ROOT / path

    def send_magic_link(self, to: str, link: str, expires_minutes: int) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "to": to,
            "subject": SUBJECT,
            "link": link,
            "expires_minutes": expires_minutes,
        }
        line = json.dumps(record, ensure_ascii=False) + "\n"
        fd = os.open(self.path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "a", encoding="utf-8") as handle:
                handle.write(line)
        finally:
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                logger.warning("could not set magic-link log permissions")


class SmtpEmailAdapter:
    def __init__(
        self,
        host: str,
        port: int,
        username: str | None,
        password: str | None,
        sender: str,
        starttls: bool,
    ) -> None:
        if not host or not sender:
            raise RuntimeError("SMTP adapter requires SMTP_HOST and SMTP_FROM")
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.sender = sender
        self.starttls = starttls

    def send_magic_link(self, to: str, link: str, expires_minutes: int) -> None:
        text, html = _message(to, link, expires_minutes)
        message = EmailMessage()
        message["Subject"] = SUBJECT
        message["From"] = self.sender
        message["To"] = to
        message.set_content(text)
        message.add_alternative(html, subtype="html")
        with smtplib.SMTP(self.host, self.port, timeout=10) as client:
            if self.starttls:
                client.starttls(context=ssl.create_default_context())
            if self.username and self.password:
                client.login(self.username, self.password)
            client.send_message(message)


class ResendEmailAdapter:
    def __init__(self, api_key: str | None, sender: str | None) -> None:
        if not api_key or not sender:
            raise RuntimeError("Resend adapter requires RESEND_API_KEY and RESEND_FROM")
        self.api_key = api_key
        self.sender = sender

    def send_magic_link(self, to: str, link: str, expires_minutes: int) -> None:
        text, html = _message(to, link, expires_minutes)
        payload = json.dumps(
            {"from": self.sender, "to": [to], "subject": SUBJECT, "text": text, "html": html}
        ).encode("utf-8")
        request = urllib.request.Request(
            "https://api.resend.com/emails",
            data=payload,
            method="POST",
            headers={
                "authorization": f"Bearer {self.api_key}",
                "content-type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                if response.status >= 300:
                    raise RuntimeError(f"resend returned HTTP {response.status}")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"resend returned HTTP {exc.code}") from exc


def build_email_adapter(settings: Settings) -> EmailAdapter:
    if settings.email_adapter == "console":
        return ConsoleEmailAdapter(settings.magic_link_log_path)
    if settings.email_adapter == "smtp":
        return SmtpEmailAdapter(
            host=settings.smtp_host or "",
            port=settings.smtp_port,
            username=settings.smtp_username,
            password=settings.smtp_password,
            sender=settings.smtp_from or "",
            starttls=settings.smtp_starttls,
        )
    if settings.email_adapter == "resend":
        return ResendEmailAdapter(settings.resend_api_key, settings.resend_from)
    raise RuntimeError(f"unknown EMAIL_ADAPTER: {settings.email_adapter}")
