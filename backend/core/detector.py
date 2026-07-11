# Failure detection / classification engine.
from sqlalchemy.ext.asyncio import AsyncSession

from core.diagnoser import diagnose_failure
from db.models import FailureEvent, FailureType, PipelineRun


def classify_failure_type(error_message: str | None) -> FailureType:
    """Classifies a failure based on keywords in the raw error log text.

    Check order matters: some phrases could plausibly show up across multiple
    failure types (e.g. a dependency error mentioning "timed out"), so the
    most distinctive keyword for each type is checked before more generic ones.
    """
    text = (error_message or "").lower()

    if "dependency" in text:
        return FailureType.dependency_failure
    if "timeout" in text:
        return FailureType.timeout
    if "schema" in text and ("mismatch" in text or "drift" in text or "expected type" in text):
        return FailureType.schema_mismatch
    if "row count anomaly" in text or ("rows" in text and "drop" in text):
        return FailureType.row_count_drop
    if "null" in text and ("spike" in text or "null rate" in text):
        return FailureType.null_spike
    return FailureType.unknown


async def detect_and_diagnose(session: AsyncSession, pipeline_run: PipelineRun) -> FailureEvent:
    """Classifies a failed run, persists a FailureEvent, and kicks off AI diagnosis."""
    failure_type = classify_failure_type(pipeline_run.error_message)
    failure_event = FailureEvent(
        pipeline_run_id=pipeline_run.id,
        failure_type=failure_type,
        raw_error_log=pipeline_run.error_message or "",
    )
    session.add(failure_event)
    await session.commit()
    await session.refresh(failure_event)

    await diagnose_failure(failure_event.id)
    return failure_event
