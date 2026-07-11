# FastAPI route definitions for PipelineGuard's REST API.
# Every endpoint here is read-only: all writes happen inside the ingestion/
# detection/diagnosis/alerting pipeline (ingestion, core). This module just
# projects that data for the dashboard.
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from db.database import get_db
from db.models import (
    AlertHistory,
    AlertStatus,
    FailureEvent,
    FailureType,
    Pipeline,
    PipelineRun,
    PipelineStatus,
    RunStatus,
)

router = APIRouter()


# --- Response schemas ---


class PipelineOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    status: PipelineStatus
    created_at: datetime
    updated_at: datetime
    last_run_at: datetime | None
    success_rate: float | None
    total_runs: int


class PipelineRunOut(BaseModel):
    id: uuid.UUID
    status: RunStatus
    started_at: datetime
    finished_at: datetime | None
    row_count: int | None
    error_message: str | None
    execution_time_seconds: float | None


class RecommendationOut(BaseModel):
    rank: int
    action: str
    reasoning: str


class FailureEventOut(BaseModel):
    id: uuid.UUID
    pipeline_id: uuid.UUID
    pipeline_name: str
    failure_type: FailureType
    raw_error_log: str
    ai_diagnosis: str | None
    ai_fix_recommendations: list[RecommendationOut]
    email_sent: bool
    created_at: datetime
    diagnosed_at: datetime | None


class AlertHistoryOut(BaseModel):
    id: uuid.UUID
    failure_event_id: uuid.UUID
    pipeline_name: str
    failure_type: FailureType
    recipient_email: str
    subject: str
    sent_at: datetime
    status: AlertStatus


class MostFailingPipelineOut(BaseModel):
    id: uuid.UUID
    name: str
    failure_count: int


class DashboardSummaryOut(BaseModel):
    total_pipelines: int
    runs_today: int
    failure_rate_today: float
    most_failing_pipeline: MostFailingPipelineOut | None
    alerts_sent_today: int
    mean_time_to_diagnose_seconds: float | None


# --- Helpers ---


def _parse_recommendations(raw: str | None) -> list[RecommendationOut]:
    if not raw:
        return []
    return [RecommendationOut(**rec) for rec in json.loads(raw)]


def _to_failure_event_out(failure_event: FailureEvent) -> FailureEventOut:
    pipeline = failure_event.pipeline_run.pipeline
    return FailureEventOut(
        id=failure_event.id,
        pipeline_id=pipeline.id,
        pipeline_name=pipeline.name,
        failure_type=failure_event.failure_type,
        raw_error_log=failure_event.raw_error_log,
        ai_diagnosis=failure_event.ai_diagnosis,
        ai_fix_recommendations=_parse_recommendations(failure_event.ai_fix_recommendations),
        email_sent=failure_event.email_sent,
        created_at=failure_event.created_at,
        diagnosed_at=failure_event.diagnosed_at,
    )


def _utc_day_start() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


# --- Endpoints ---


@router.get("/pipelines", response_model=list[PipelineOut])
async def list_pipelines(session: AsyncSession = Depends(get_db)) -> list[PipelineOut]:
    """Returns every pipeline with its current status, last run time, and
    all-time success rate, computed in a single aggregate query."""
    success_count = func.sum(case((PipelineRun.status == RunStatus.success, 1), else_=0))
    stmt = (
        select(
            Pipeline,
            func.count(PipelineRun.id).label("total_runs"),
            success_count.label("success_runs"),
            func.max(PipelineRun.started_at).label("last_run_at"),
        )
        .outerjoin(PipelineRun, PipelineRun.pipeline_id == Pipeline.id)
        .group_by(Pipeline.id)
        .order_by(Pipeline.name)
    )
    rows = (await session.execute(stmt)).all()

    return [
        PipelineOut(
            id=pipeline.id,
            name=pipeline.name,
            description=pipeline.description,
            status=pipeline.status,
            created_at=pipeline.created_at,
            updated_at=pipeline.updated_at,
            last_run_at=last_run_at,
            success_rate=round(success_runs / total_runs * 100, 1) if total_runs else None,
            total_runs=total_runs,
        )
        for pipeline, total_runs, success_runs, last_run_at in rows
    ]


@router.get("/pipelines/{pipeline_id}/runs", response_model=list[PipelineRunOut])
async def get_pipeline_runs(
    pipeline_id: uuid.UUID, limit: int = 50, session: AsyncSession = Depends(get_db)
) -> list[PipelineRunOut]:
    """Returns run history for one pipeline, most recent first."""
    pipeline = await session.get(Pipeline, pipeline_id)
    if pipeline is None:
        raise HTTPException(status_code=404, detail="Pipeline not found")

    stmt = (
        select(PipelineRun)
        .where(PipelineRun.pipeline_id == pipeline_id)
        .order_by(PipelineRun.started_at.desc())
        .limit(limit)
    )
    runs = (await session.execute(stmt)).scalars().all()
    return [PipelineRunOut.model_validate(run, from_attributes=True) for run in runs]


@router.get("/failures", response_model=list[FailureEventOut])
async def list_failures(limit: int = 100, session: AsyncSession = Depends(get_db)) -> list[FailureEventOut]:
    """Returns recent failure events with their AI diagnosis, most recent first."""
    stmt = (
        select(FailureEvent)
        .options(selectinload(FailureEvent.pipeline_run).selectinload(PipelineRun.pipeline))
        .order_by(FailureEvent.created_at.desc())
        .limit(limit)
    )
    failure_events = (await session.execute(stmt)).scalars().all()
    return [_to_failure_event_out(failure_event) for failure_event in failure_events]


@router.get("/failures/{failure_id}", response_model=FailureEventOut)
async def get_failure(failure_id: uuid.UUID, session: AsyncSession = Depends(get_db)) -> FailureEventOut:
    """Returns one failure event with full diagnosis detail."""
    stmt = (
        select(FailureEvent)
        .where(FailureEvent.id == failure_id)
        .options(selectinload(FailureEvent.pipeline_run).selectinload(PipelineRun.pipeline))
    )
    failure_event = (await session.execute(stmt)).scalar_one_or_none()
    if failure_event is None:
        raise HTTPException(status_code=404, detail="Failure event not found")
    return _to_failure_event_out(failure_event)


@router.get("/alerts", response_model=list[AlertHistoryOut])
async def list_alerts(limit: int = 100, session: AsyncSession = Depends(get_db)) -> list[AlertHistoryOut]:
    """Returns sent alert history, most recent first."""
    stmt = (
        select(AlertHistory)
        .options(
            selectinload(AlertHistory.failure_event)
            .selectinload(FailureEvent.pipeline_run)
            .selectinload(PipelineRun.pipeline)
        )
        .order_by(AlertHistory.sent_at.desc())
        .limit(limit)
    )
    alerts = (await session.execute(stmt)).scalars().all()
    return [
        AlertHistoryOut(
            id=alert.id,
            failure_event_id=alert.failure_event_id,
            pipeline_name=alert.failure_event.pipeline_run.pipeline.name,
            failure_type=alert.failure_event.failure_type,
            recipient_email=alert.recipient_email,
            subject=alert.subject,
            sent_at=alert.sent_at,
            status=alert.status,
        )
        for alert in alerts
    ]


@router.get("/dashboard/summary", response_model=DashboardSummaryOut)
async def get_dashboard_summary(session: AsyncSession = Depends(get_db)) -> DashboardSummaryOut:
    """Returns aggregate stats for the top-of-dashboard summary bar."""
    day_start = _utc_day_start()

    total_pipelines = (await session.execute(select(func.count(Pipeline.id)))).scalar_one()

    runs_today_stmt = select(
        func.count(PipelineRun.id),
        func.sum(case((PipelineRun.status == RunStatus.failed, 1), else_=0)),
    ).where(PipelineRun.started_at >= day_start)
    runs_today, failed_runs_today = (await session.execute(runs_today_stmt)).one()
    failed_runs_today = failed_runs_today or 0
    failure_rate_today = round(failed_runs_today / runs_today * 100, 1) if runs_today else 0.0

    most_failing_stmt = (
        select(Pipeline.id, Pipeline.name, func.count(FailureEvent.id).label("failure_count"))
        .join(PipelineRun, PipelineRun.pipeline_id == Pipeline.id)
        .join(FailureEvent, FailureEvent.pipeline_run_id == PipelineRun.id)
        .group_by(Pipeline.id)
        .order_by(func.count(FailureEvent.id).desc())
        .limit(1)
    )
    most_failing_row = (await session.execute(most_failing_stmt)).first()
    most_failing_pipeline = (
        MostFailingPipelineOut(
            id=most_failing_row.id, name=most_failing_row.name, failure_count=most_failing_row.failure_count
        )
        if most_failing_row
        else None
    )

    alerts_sent_today = (
        await session.execute(select(func.count(AlertHistory.id)).where(AlertHistory.sent_at >= day_start))
    ).scalar_one()

    mean_time_to_diagnose_seconds = (
        await session.execute(
            select(func.avg(func.extract("epoch", FailureEvent.diagnosed_at - FailureEvent.created_at))).where(
                FailureEvent.diagnosed_at.is_not(None)
            )
        )
    ).scalar_one()

    return DashboardSummaryOut(
        total_pipelines=total_pipelines,
        runs_today=runs_today,
        failure_rate_today=failure_rate_today,
        most_failing_pipeline=most_failing_pipeline,
        alerts_sent_today=alerts_sent_today,
        mean_time_to_diagnose_seconds=(
            round(mean_time_to_diagnose_seconds, 1) if mean_time_to_diagnose_seconds is not None else None
        ),
    )
