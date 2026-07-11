# Ingestion consumer that reads pipeline run events off the event bus
# (event_bus.py - Kafka locally, an in-process queue for the lite cloud demo)
# and writes them into PostgreSQL.
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.detector import detect_and_diagnose
from db.database import AsyncSessionLocal
from db.models import Pipeline, PipelineRun, PipelineStatus, RunStatus
from ingestion.event_bus import get_event_bus


async def _get_or_create_pipeline(session: AsyncSession, event: dict) -> Pipeline:
    result = await session.execute(select(Pipeline).where(Pipeline.name == event["pipeline_name"]))
    pipeline = result.scalar_one_or_none()
    if pipeline is None:
        pipeline = Pipeline(name=event["pipeline_name"], description=event.get("pipeline_description"))
        session.add(pipeline)
        await session.flush()
    return pipeline


async def _process_event(session: AsyncSession, event: dict) -> None:
    pipeline = await _get_or_create_pipeline(session, event)

    run = PipelineRun(
        pipeline_id=pipeline.id,
        status=RunStatus(event["status"]),
        started_at=datetime.fromisoformat(event["started_at"]),
        finished_at=datetime.fromisoformat(event["finished_at"]) if event.get("finished_at") else None,
        row_count=event.get("row_count"),
        error_message=event.get("error_message"),
        execution_time_seconds=event.get("execution_time_seconds"),
    )
    session.add(run)

    pipeline.status = PipelineStatus.success if run.status == RunStatus.success else PipelineStatus.failed

    await session.commit()
    await session.refresh(run)

    if run.status == RunStatus.failed:
        await detect_and_diagnose(session, run)


async def run_consumer() -> None:
    """Consumes pipeline run events off the event bus, forever, until cancelled."""
    bus = get_event_bus()
    async for event in bus.consume():
        async with AsyncSessionLocal() as session:
            await _process_event(session, event)
