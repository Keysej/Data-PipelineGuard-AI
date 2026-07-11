# LLM-based diagnosis engine using the Anthropic Claude API.
# Fetches a FailureEvent plus surrounding context, asks Claude for a plain-
# language diagnosis and ranked fix recommendations, and persists the result.
import json
import logging
import os
import uuid
from datetime import datetime, timezone

from anthropic import AsyncAnthropic
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from core.alerter import send_failure_alert
from db.database import AsyncSessionLocal
from db.models import FailureEvent, PipelineRun

logger = logging.getLogger(__name__)

ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
# Configurable via env so a bad/renamed model id is a one-line config change,
# not a code change.
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")
# How many prior runs of the same pipeline to give Claude as trend context.
RECENT_RUN_HISTORY_LIMIT = 5

client = AsyncAnthropic(api_key=ANTHROPIC_API_KEY)

SYSTEM_PROMPT = """You are an expert data engineer diagnosing data pipeline failures for \
PipelineGuard, an automated monitoring system. Given structured context about a failed \
pipeline run, identify the most likely root cause in plain language and propose specific, \
actionable fixes ranked by likelihood. Respond with ONLY valid JSON matching the schema \
you are given - no markdown formatting, no code fences, no commentary before or after."""

RESPONSE_SCHEMA = """{
  "diagnosis": "Plain language explanation of what failed and why",
  "recommendations": [
    {"rank": 1, "action": "Specific fix action", "reasoning": "Why this is likely the fix"},
    {"rank": 2, "action": "Specific fix action", "reasoning": "Why this is likely the fix"},
    {"rank": 3, "action": "Specific fix action", "reasoning": "Why this is likely the fix"}
  ]
}"""


class Recommendation(BaseModel):
    rank: int
    action: str
    reasoning: str


class DiagnosisResult(BaseModel):
    diagnosis: str
    recommendations: list[Recommendation]


def _format_recent_runs(recent_runs: list[PipelineRun]) -> str:
    if not recent_runs:
        return "No prior run history available for this pipeline."

    lines = []
    for run in recent_runs:
        row_count = f"{run.row_count:,} rows" if run.row_count is not None else "row count unknown"
        duration = f"{run.execution_time_seconds:.1f}s" if run.execution_time_seconds is not None else "n/a"
        detail = f"- {run.started_at.isoformat()} | {run.status.value} | {row_count} | {duration}"
        if run.status.value == "failed" and run.error_message:
            detail += f" | error: {run.error_message}"
        lines.append(detail)
    return "\n".join(lines)


def build_diagnosis_prompt(
    pipeline_name: str,
    failure_type: str,
    raw_error_log: str,
    recent_runs: list[PipelineRun],
    row_count: int | None,
) -> str:
    """Builds the user-turn prompt sent to Claude. Kept pure/side-effect-free so
    Step 9's tests can assert on its output without touching the DB or network."""
    row_count_line = f"{row_count:,} rows" if row_count is not None else "unknown (run failed before completion)"

    return f"""Pipeline: {pipeline_name}
Failure type: {failure_type}
Row count on the failed run: {row_count_line}

Raw error log:
{raw_error_log}

Recent run history for this pipeline (most recent first):
{_format_recent_runs(recent_runs)}

Respond in exactly this JSON format:
{RESPONSE_SCHEMA}"""


def parse_diagnosis_response(response_text: str) -> DiagnosisResult:
    """Parses Claude's reply into a validated DiagnosisResult.

    Defensively strips markdown code fences: the prompt instructs Claude not to
    use them, but models sometimes wrap JSON in ```json ... ``` anyway.
    """
    text = response_text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()

    return DiagnosisResult.model_validate(json.loads(text))


def _fallback_diagnosis(reason: str) -> DiagnosisResult:
    """Used when the Claude call or response parsing fails, so a FailureEvent
    never gets stuck with a null diagnosis just because the LLM had a bad day."""
    return DiagnosisResult(
        diagnosis=f"AI diagnosis unavailable: {reason}",
        recommendations=[
            Recommendation(
                rank=1,
                action="Check the raw error log manually and re-run diagnosis later.",
                reasoning="Automated diagnosis could not be completed for this failure.",
            )
        ],
    )


async def diagnose_failure(failure_event_id: uuid.UUID) -> None:
    """Entry point called by detector.py once a FailureEvent has been persisted.

    Opens its own session (rather than reusing the caller's) so this can also
    be invoked independently later, e.g. from a "re-diagnose" API endpoint.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(FailureEvent)
            .where(FailureEvent.id == failure_event_id)
            .options(selectinload(FailureEvent.pipeline_run).selectinload(PipelineRun.pipeline))
        )
        failure_event = result.scalar_one()
        pipeline_run = failure_event.pipeline_run
        pipeline = pipeline_run.pipeline

        recent_runs_result = await session.execute(
            select(PipelineRun)
            .where(PipelineRun.pipeline_id == pipeline.id, PipelineRun.id != pipeline_run.id)
            .order_by(PipelineRun.started_at.desc())
            .limit(RECENT_RUN_HISTORY_LIMIT)
        )
        recent_runs = list(recent_runs_result.scalars().all())

        prompt = build_diagnosis_prompt(
            pipeline_name=pipeline.name,
            failure_type=failure_event.failure_type.value,
            raw_error_log=failure_event.raw_error_log,
            recent_runs=recent_runs,
            row_count=pipeline_run.row_count,
        )

        try:
            response = await client.messages.create(
                model=ANTHROPIC_MODEL,
                max_tokens=1024,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
            )
            diagnosis_result = parse_diagnosis_response(response.content[0].text)
        except Exception:
            logger.exception("AI diagnosis failed for failure_event_id=%s", failure_event_id)
            diagnosis_result = _fallback_diagnosis("the diagnosis service call failed")

        failure_event.ai_diagnosis = diagnosis_result.diagnosis
        failure_event.ai_fix_recommendations = json.dumps(
            [rec.model_dump() for rec in diagnosis_result.recommendations]
        )
        failure_event.diagnosed_at = datetime.now(timezone.utc)
        await session.commit()

    # Step 6 hooks in here once a diagnosis has been persisted.
    await send_failure_alert(failure_event_id)
