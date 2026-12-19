import html
import logging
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

logger = logging.getLogger(__name__)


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
        logger.exception(
            "Email delivery %s for analysis %s to %s failed",
            delivery.id,
            analysis.id,
            recipient_email,
        )
        await update_email_delivery_status(
            db, delivery.id, "failed", error_message=str(exc)
        )
        raise


def _escape(value: Any) -> str:
    return html.escape(str(value)) if value is not None else ""


def _render_findings_html(items: list[dict], label: str) -> str:
    entries = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        finding = item.get("finding", "")
        sources = item.get("source_urls", [])
        source_text = (
            " <i>(" + ", ".join(_escape(source) for source in sources) + ")</i>"
            if sources
            else ""
        )
        entries.append(f"<li>{_escape(finding)}{source_text}</li>")
    if not entries:
        return ""
    return f"<p><strong>{label}:</strong></p><ul>{''.join(entries)}</ul>"


def _render_findings_text(items: list[dict], label: str) -> str:
    lines = [f"{label}:"]
    for item in items or []:
        if not isinstance(item, dict):
            continue
        lines.append(f"  - {item.get('finding', '')}")
        for source in item.get("source_urls", []):
            lines.append(f"      {source}")
    return "\n".join(lines)


def _render_pricing_html(pricing: dict) -> str:
    if not pricing:
        return ""
    parts = []
    details = pricing.get("details")
    if details:
        parts.append(f"<p><strong>Pricing:</strong> {_escape(details)}</p>")
    status = pricing.get("status")
    if status and status != "found":
        parts.append(f"<p><em>Pricing status: {_escape(status)}</em></p>")
    for source in pricing.get("source_urls", []):
        parts.append(
            f'<p><a href="{_escape(source)}" target="_blank" rel="noopener noreferrer">'
            f"{_escape(source)}</a></p>"
        )
    return "".join(parts)


def _render_pricing_text(pricing: dict) -> str:
    if not pricing:
        return ""
    lines = []
    details = pricing.get("details")
    if details:
        lines.append(f"Pricing: {details}")
    status = pricing.get("status")
    if status and status != "found":
        lines.append(f"Pricing status: {status}")
    for source in pricing.get("source_urls", []):
        lines.append(f"  {source}")
    return "\n".join(lines)


def _render_entity_html(entity: dict) -> str:
    name = entity.get("company") or entity.get("name") or "Unknown company"
    parts = [f"<h3>{_escape(name)}</h3>"]
    profile = entity.get("profile")
    if profile:
        parts.append(f"<p><strong>Profile:</strong> {_escape(profile)}</p>")
    parts.append(_render_pricing_html(entity.get("pricing") or {}))
    parts.append(_render_findings_html(entity.get("strengths") or [], "Strengths"))
    parts.append(
        _render_findings_html(
            entity.get("product_features") or [], "Product Features"
        )
    )
    parts.append(
        _render_findings_html(
            entity.get("limitations_or_unknowns") or [],
            "Limitations / Unknowns",
        )
    )
    parts.append(
        _render_findings_html(
            entity.get("target_customers_positioning") or [],
            "Target Customers & Positioning",
        )
    )
    return "".join(parts)


def _render_entity_text(entity: dict) -> str:
    name = entity.get("company") or entity.get("name") or "Unknown company"
    lines = [name, "=" * len(name)]
    profile = entity.get("profile")
    if profile:
        lines.append(f"Profile: {profile}")
    lines.append(_render_pricing_text(entity.get("pricing") or {}))
    lines.append(_render_findings_text(entity.get("strengths") or [], "Strengths"))
    lines.append(
        _render_findings_text(
            entity.get("product_features") or [], "Product Features"
        )
    )
    lines.append(
        _render_findings_text(
            entity.get("limitations_or_unknowns") or [],
            "Limitations / Unknowns",
        )
    )
    lines.append(
        _render_findings_text(
            entity.get("target_customers_positioning") or [],
            "Target Customers & Positioning",
        )
    )
    return "\n".join(lines)


def _render_comparison_html(comparison: list[dict]) -> str:
    if not comparison:
        return ""
    rows = []
    for row in comparison:
        if not isinstance(row, dict):
            continue
        dimension = _escape(row.get("dimension", ""))
        customer = _escape(row.get("customer", ""))
        competitors = row.get("competitors", [])
        if isinstance(competitors, list):
            competitors_text = "; ".join(_escape(c) for c in competitors)
        else:
            competitors_text = _escape(competitors)
        sources = row.get("source_urls", [])
        source_text = (
            " <i>(" + ", ".join(_escape(source) for source in sources) + ")</i>"
            if sources
            else ""
        )
        rows.append(
            f"<tr><td>{dimension}</td><td>{customer}</td>"
            f"<td>{competitors_text}</td><td>{source_text}</td></tr>"
        )
    if not rows:
        return ""
    return (
        "<h3>Comparison</h3>"
        "<table border='1' cellpadding='6' cellspacing='0'>"
        "<thead><tr><th>Dimension</th><th>Description</th>"
        "<th>Competitors</th><th>Sources</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_comparison_text(comparison: list[dict]) -> str:
    if not comparison:
        return ""
    lines = ["Comparison:"]
    for row in comparison:
        if not isinstance(row, dict):
            continue
        lines.append(f"  Dimension: {row.get('dimension', '')}")
        lines.append(f"  Description: {row.get('customer', '')}")
        competitors = row.get("competitors", [])
        if isinstance(competitors, list):
            lines.append(f"  Competitors: {'; '.join(str(c) for c in competitors)}")
        else:
            lines.append(f"  Competitors: {competitors}")
        for source in row.get("source_urls", []):
            lines.append(f"  {source}")
        lines.append("")
    return "\n".join(lines)


def _render_opportunities_html(opportunities: list[dict]) -> str:
    if not opportunities:
        return ""
    items = []
    for index, opportunity in enumerate(opportunities, 1):
        if not isinstance(opportunity, dict):
            continue
        recommendation = _escape(opportunity.get("recommendation", ""))
        rationale = _escape(opportunity.get("rationale", ""))
        evidence = opportunity.get("evidence_urls", [])
        evidence_text = (
            " <i>(" + ", ".join(_escape(source) for source in evidence) + ")</i>"
            if evidence
            else ""
        )
        items.append(
            f"<li><strong>Recommendation {index}:</strong> {recommendation}"
            f"{evidence_text}<br><em>Rationale:</em> {rationale}</li>"
        )
    if not items:
        return ""
    return (
        "<p><strong>Opportunities &amp; Recommendations:</strong></p><ol>"
        + "".join(items)
        + "</ol>"
    )


def _render_opportunities_text(opportunities: list[dict]) -> str:
    if not opportunities:
        return ""
    lines = ["Opportunities & Recommendations:"]
    for index, opportunity in enumerate(opportunities, 1):
        if not isinstance(opportunity, dict):
            continue
        lines.append(
            f"  Recommendation {index}: {opportunity.get('recommendation', '')}"
        )
        lines.append(f"  Rationale: {opportunity.get('rationale', '')}")
        for evidence in opportunity.get("evidence_urls", []):
            lines.append(f"  {evidence}")
        lines.append("")
    return "\n".join(lines)


def _build_html_email(analysis: Analysis, report: dict) -> str:
    exec_summary = _escape(
        report.get("executive_summary", "No executive summary available.")
    )
    entities = report.get("entities") or []
    entities_html = "".join(
        _render_entity_html(entity) for entity in entities if isinstance(entity, dict)
    )
    comparison_html = _render_comparison_html(report.get("comparison") or [])
    opportunities_html = _render_opportunities_html(
        report.get("opportunities") or []
    )
    source_limitations = report.get("source_limitations") or []
    limitations_html = ""
    if source_limitations:
        items = "".join(f"<li>{_escape(item)}</li>" for item in source_limitations)
        limitations_html = (
            f"<p><strong>Source Limitations:</strong></p><ul>{items}</ul>"
        )

    return f"""
    <html>
    <body>
        <h1>Competitive Analysis Report</h1>
        <h2>{_escape(analysis.company_name)}</h2>
        <p>Status: {_escape(analysis.status)}</p>
        <p>Generated at: {_escape(analysis.created_at)}</p>

        <h2>Executive Summary</h2>
        <p>{exec_summary}</p>

        {entities_html}
        {comparison_html}
        {opportunities_html}
        {limitations_html}
    </body>
    </html>
    """


def _build_text_email(analysis: Analysis, report: dict) -> str:
    exec_summary = report.get("executive_summary", "No executive summary available.")
    entities = report.get("entities") or []
    entities_text = "\n\n".join(
        _render_entity_text(entity) for entity in entities if isinstance(entity, dict)
    )
    comparison_text = _render_comparison_text(report.get("comparison") or [])
    opportunities_text = _render_opportunities_text(
        report.get("opportunities") or []
    )
    source_limitations = report.get("source_limitations") or []
    limitations_text = ""
    if source_limitations:
        limitations_text = (
            "Source Limitations:\n"
            + "\n".join(f"  - {item}" for item in source_limitations)
        )

    return f"""
    Competitive Analysis Report
    ==========================
    Company: {analysis.company_name}
    Status: {analysis.status}
    Generated at: {analysis.created_at}

    Executive Summary
    -----------------
    {exec_summary}

    {entities_text}
    {comparison_text}
    {opportunities_text}
    {limitations_text}
    """