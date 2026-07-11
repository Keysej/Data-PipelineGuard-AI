# Tests for email composition and SendGrid payload construction (Step 9).
from datetime import datetime, timezone

from sendgrid.helpers.mail import Mail

from core.alerter import build_email_html, build_email_subject


def test_build_email_subject_matches_required_format():
    subject = build_email_subject("Customer ETL", "row_count_drop")
    assert subject == "[PipelineGuard] ALERT: Customer ETL failed — row_count_drop"


def test_build_email_html_includes_all_required_content():
    html = build_email_html(
        pipeline_name="Customer ETL",
        failure_type="row_count_drop",
        failure_timestamp=datetime(2026, 7, 6, 19, 29, 46, tzinfo=timezone.utc),
        diagnosis="Upstream source dropped rows before ingestion.",
        recommendations=[
            {"rank": 1, "action": "Check upstream export job logs.", "reasoning": "Most common cause."},
            {"rank": 2, "action": "Compare row counts at each hop.", "reasoning": "Narrows down the hop."},
        ],
        dashboard_url="http://localhost:5173",
    )

    assert "Customer ETL" in html
    assert "row_count_drop" in html
    assert "2026-07-06T19:29:46+00:00" in html
    assert "Upstream source dropped rows before ingestion." in html
    assert "Check upstream export job logs." in html
    assert "Compare row counts at each hop." in html
    assert 'href="http://localhost:5173"' in html


def test_build_email_html_escapes_diagnosis_text():
    # ai_diagnosis comes from an LLM response, not a trusted literal, so it
    # must not be able to inject markup into the email.
    html = build_email_html(
        pipeline_name="Customer ETL",
        failure_type="timeout",
        failure_timestamp=datetime(2026, 7, 6, tzinfo=timezone.utc),
        diagnosis="<script>alert('xss')</script>",
        recommendations=[],
        dashboard_url="http://localhost:5173",
    )

    assert "<script>alert('xss')</script>" not in html
    assert "&lt;script&gt;" in html


def test_sendgrid_payload_construction():
    subject = build_email_subject("Customer ETL", "timeout")
    html = build_email_html(
        pipeline_name="Customer ETL",
        failure_type="timeout",
        failure_timestamp=datetime(2026, 7, 6, tzinfo=timezone.utc),
        diagnosis="Job exceeded max runtime.",
        recommendations=[{"rank": 1, "action": "Raise the timeout.", "reasoning": "Job is legitimately slow."}],
        dashboard_url="http://localhost:5173",
    )

    message = Mail(
        from_email="alerts@pipelineguard.dev",
        to_emails="oncall@example.com",
        subject=subject,
        html_content=html,
    )
    payload = message.get()

    assert payload["from"]["email"] == "alerts@pipelineguard.dev"
    assert payload["personalizations"][0]["to"][0]["email"] == "oncall@example.com"
    assert payload["subject"] == "[PipelineGuard] ALERT: Customer ETL failed — timeout"
    assert "Job exceeded max runtime." in payload["content"][0]["value"]
