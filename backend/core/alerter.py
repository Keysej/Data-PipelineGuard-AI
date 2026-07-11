# Email alert composition and sending. Triggered by diagnoser.py once an AI
# diagnosis has been persisted; composes an HTML alert email, sends it via
# SendGrid, and logs the outcome to AlertHistory regardless of success/failure.
import asyncio
import html
import json
import logging
import os
import uuid
from datetime import datetime

from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from db.database import AsyncSessionLocal
from db.models import AlertHistory, AlertStatus, FailureEvent, PipelineRun

logger = logging.getLogger(__name__)

SENDGRID_API_KEY = os.environ["SENDGRID_API_KEY"]
ALERT_FROM_EMAIL = os.environ["ALERT_FROM_EMAIL"]
ALERT_TO_EMAIL = os.environ["ALERT_TO_EMAIL"]
# Where the email's "view in dashboard" link points; the frontend's host port.
DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "http://localhost:5173")

sendgrid_client = SendGridAPIClient(SENDGRID_API_KEY)


def build_email_subject(pipeline_name: str, failure_type: str) -> str:
    return f"[PipelineGuard] ALERT: {pipeline_name} failed — {failure_type}"


def build_email_html(
    pipeline_name: str,
    failure_type: str,
    failure_timestamp: datetime,
    diagnosis: str,
    recommendations: list[dict],
    dashboard_url: str,
) -> str:
    """Builds the HTML alert body. All variable text is HTML-escaped since the
    diagnosis/recommendations originate from an LLM response, not a trusted
    literal, and must not be able to break out of the markup."""
    recommendation_items = "".join(
        f"""
        <li style="margin-bottom: 12px;">
          <strong>#{rec['rank']}: {html.escape(rec['action'])}</strong>
          <p style="margin: 4px 0 0; color: #555;">{html.escape(rec['reasoning'])}</p>
        </li>"""
        for rec in recommendations
    )

    return f"""\
<html>
  <body style="font-family: -apple-system, Arial, sans-serif; background: #f4f4f7; padding: 24px;">
    <div style="max-width: 560px; margin: 0 auto; background: #ffffff; border-radius: 8px; overflow: hidden; border: 1px solid #e2e2e6;">
      <div style="background: #1f2937; color: #ffffff; padding: 20px 24px;">
        <h2 style="margin: 0; font-size: 18px;">PipelineGuard Alert</h2>
      </div>
      <div style="padding: 24px;">
        <p style="margin: 0 0 4px; font-size: 15px;"><strong>Pipeline:</strong> {html.escape(pipeline_name)}</p>
        <p style="margin: 0 0 4px; font-size: 15px;"><strong>Failure type:</strong> {html.escape(failure_type)}</p>
        <p style="margin: 0 0 16px; font-size: 15px;"><strong>Failed at:</strong> {failure_timestamp.isoformat()}</p>

        <h3 style="font-size: 15px; margin-bottom: 4px;">Diagnosis</h3>
        <p style="margin: 0 0 16px; color: #333;">{html.escape(diagnosis)}</p>

        <h3 style="font-size: 15px; margin-bottom: 8px;">Recommended Fixes</h3>
        <ol style="padding-left: 20px; margin: 0 0 20px;">{recommendation_items}</ol>

        <a href="{dashboard_url}" style="display: inline-block; background: #2563eb; color: #ffffff; text-decoration: none; padding: 10px 18px; border-radius: 6px; font-size: 14px;">
          View in PipelineGuard Dashboard
        </a>
      </div>
    </div>
  </body>
</html>"""


async def send_failure_alert(failure_event_id: uuid.UUID) -> None:
    """Entry point called by diagnoser.py once an AI diagnosis has been persisted."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(FailureEvent)
            .where(FailureEvent.id == failure_event_id)
            .options(selectinload(FailureEvent.pipeline_run).selectinload(PipelineRun.pipeline))
        )
        failure_event = result.scalar_one()
        pipeline = failure_event.pipeline_run.pipeline
        recommendations = json.loads(failure_event.ai_fix_recommendations or "[]")

        subject = build_email_subject(pipeline.name, failure_event.failure_type.value)
        html_content = build_email_html(
            pipeline_name=pipeline.name,
            failure_type=failure_event.failure_type.value,
            failure_timestamp=failure_event.created_at,
            diagnosis=failure_event.ai_diagnosis or "No diagnosis available.",
            recommendations=recommendations,
            dashboard_url=DASHBOARD_URL,
        )
        message = Mail(
            from_email=ALERT_FROM_EMAIL,
            to_emails=ALERT_TO_EMAIL,
            subject=subject,
            html_content=html_content,
        )

        try:
            # SendGridAPIClient.send is a blocking network call; run it off the
            # event loop so it doesn't stall the Kafka consumer loop.
            response = await asyncio.to_thread(sendgrid_client.send, message)
            status = AlertStatus.sent if response.status_code < 300 else AlertStatus.failed
        except Exception:
            logger.exception("Failed to send alert email for failure_event_id=%s", failure_event_id)
            status = AlertStatus.failed

        failure_event.email_sent = status == AlertStatus.sent
        session.add(
            AlertHistory(
                failure_event_id=failure_event_id,
                recipient_email=ALERT_TO_EMAIL,
                subject=subject,
                status=status,
            )
        )
        await session.commit()
