from typing import Any

import httpx
from app.core.config import get_settings
from app.core.security import generate_hmac_signature

settings = get_settings()


def build_n8n_payload(
    analysis_id: str,
    customer_id: str,
    company: dict[str, Any],
    competitors: list,
    priorities: list,
    recipient_email: str,
) -> dict[str, Any]:
    return {
        "analysis_id": analysis_id,
        "customer_id": customer_id,
        "company": company,
        "competitors": competitors,
        "priorities": priorities,
        "recipient_email": recipient_email,
        "callback_url": settings.N8N_CALLBACK_URL,
        "callback_secret": settings.N8N_CALLBACK_SECRET,
    }


async def trigger_analysis_webhook(payload: dict[str, Any]) -> httpx.Response:
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            settings.N8N_WEBHOOK_URL,
            json=payload,
            headers={"Content-Type": "application/json"},
        )
    return response


def build_callback_headers(payload_bytes: bytes) -> dict[str, str]:
    signature = generate_hmac_signature(payload_bytes, settings.N8N_CALLBACK_SECRET)
    return {
        "Content-Type": "application/json",
        "X-N8N-Signature": f"sha256={signature}",
    }