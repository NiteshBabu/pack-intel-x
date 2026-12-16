from datetime import datetime, timezone
from uuid import UUID

from app.core.security import decrypt_token
from app.models.analysis import Analysis
from app.models.customer import Customer
from app.models.email_delivery import EmailDelivery
from app.services.analysis_service import update_email_delivery_status
from sqlalchemy.ext.asyncio import AsyncSession


async def send_analysis_email(
    db: AsyncSession,
    analysis: Analysis,
    customer: Customer,
    recipient_email: str,
) -> dict:
    # Build email content
    report = analysis.report or {}
    subject = f"Competitive Analysis Report: {analysis.company_name}"
    html_content = _build_html_email(analysis, report)
    text_content = _build_text_email(analysis, report)

    #TODO Create EmailDelivery record
    delivery = EmailDelivery(
        customer_id=customer.id,
        analysis_id=analysis.id,
        recipient_email=recipient_email,
        status="pending",
    )
    db.add(delivery)
    await db.flush()

    #TODO For PoC, simulate sending since Gmail API requires real OAuth
    try:
        await update_email_delivery_status(
            db, delivery.id, "sent"
        )
        return {
            "status": "sent",
            "recipient_email": recipient_email,
            "subject": subject,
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