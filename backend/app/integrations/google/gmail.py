import base64
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

import httpx
from app.services.encryption_service import decrypt_token

logger = logging.getLogger(__name__)


def build_email_message(
    to: str, subject: str, html_content: str, text_content: str
) -> str:
    message = MIMEMultipart("alternative")
    message["to"] = to
    message["subject"] = subject

    text_part = MIMEText(text_content, "plain")
    html_part = MIMEText(html_content, "html")

    message.attach(text_part)
    message.attach(html_part)

    raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
    return raw


async def send_email_via_gmail(
    access_token: str, to: str, subject: str, html_content: str, text_content: str
) -> dict[str, Any]:
    raw_message = build_email_message(to, subject, html_content, text_content)

    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            },
            json={"raw": raw_message},
        )
        if response.status_code >= 400:
            logger.error(
                "Gmail send failed: status=%s body=%s",
                response.status_code,
                response.text[:1000],
            )
        response.raise_for_status()
        return response.json()