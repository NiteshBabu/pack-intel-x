from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from app.core.security import decrypt_token, encrypt_token
from app.integrations.google.gmail import send_email_via_gmail
from app.models.analysis import Analysis
from app.models.connected_email import ConnectedEmailAccount
from app.models.customer import Customer
from app.models.email_delivery import EmailDelivery
from app.services.analysis_service import update_email_delivery_status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def send_analysis_email(
    db: AsyncSession,
    analysis: Analysis,
    customer: Customer,
    recipient_email: str,
) -> dict[str, Any]:
    result = await db.execute(
        select(ConnectedEmailAccount).where(
            ConnectedEmailAccount.customer_id == customer.id
        )
    )
    connected_email = result.scalar_one_or_none()
    if not connected_email:
        raise ValueError("No connected email account for customer")

    # Decrypt access token
    access_token = decrypt_token(connected_email.access_token_encrypted)

    # Check if token needs refresh
    if connected_email.token_expires_at and connected_email.token_expires_at <= datetime.now(timezone.utc):
        from app.services.google_oauth_service import refresh_access_token
        refresh_token = decrypt_token(connected_email.refresh_token_encrypted) if connected_email.refresh_token_encrypted else None
        if not refresh_token:
            raise ValueError("No refresh token available")
        token_response = await refresh_access_token(refresh_token)
        access_token = token_response["access_token"]
        # Update stored tokens
        connected_email.access_token_encrypted = encrypt_token(access_token)
        if token_response.get("refresh_token"):
            connected_email.refresh_token_encrypted = encrypt_token(token_response["refresh_token"])
        expires_in = token_response.get("expires_in", 3600)
        connected_email.token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
        await db.commit()

    # Build email content
    report = analysis.report or {}
    subject = f"Competitive Analysis Report: {analysis.company_name}"
    html_content = _build_html_email(analysis, report)
    text_content = _build_text_email(analysis, report)

    # Create EmailDelivery record (pending)
    delivery = EmailDelivery(
        customer_id=customer.id,
        analysis_id=analysis.id,
        recipient_email=recipient_email,
        status="pending",
    )
    db.add(delivery)
    await db.flush()

    try:
        send_result = await send_email_via_gmail(
            access_token=access_token,
            to=recipient_email,
            subject=subject,
            html_content=html_content,
            text_content=text_content,
        )

        await update_email_delivery_status(db, delivery.id, "sent")
        return {
            "status": "sent",
            "recipient_email": recipient_email,
            "subject": subject,
            "gmail_message_id": send_result.get("id"),
        }
    except Exception as exc:
        await update_email_delivery_status(
            db, delivery.id, "failed", error_message=str(exc)
        )
        raise


def _build_html_email(analysis: Analysis, report: dict) -> str:
    exec_summary = report.get("executive_summary", "No executive summary available.")
    html = f"""
    <html>
    <body>
        <h1>Competitive Analysis Report</h1>
        <h2>{analysis.company_name}</h2>
        <p>{exec_summary}</p>
        <p>Status: {analysis.status}</p>
        <p>Generated at: {analysis.created_at}</p>
    </body>
    </html>
    """
    return html


def _build_text_email(analysis: Analysis, report: dict) -> str:
    exec_summary = report.get("executive_summary", "No executive summary available.")
    return f"""
    Competitive Analysis Report
    ==========================
    Company: {analysis.company_name}

    {exec_summary}

    Status: {analysis.status}
    Generated at: {analysis.created_at}
    """