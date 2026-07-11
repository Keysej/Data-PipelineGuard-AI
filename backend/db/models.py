# SQLAlchemy models: Pipeline, PipelineRun, FailureEvent, AlertHistory.
import uuid
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from db.database import Base


class PipelineStatus(str, PyEnum):
    running = "running"
    failed = "failed"
    success = "success"
    warning = "warning"


class RunStatus(str, PyEnum):
    success = "success"
    failed = "failed"
    running = "running"


class FailureType(str, PyEnum):
    timeout = "timeout"
    schema_mismatch = "schema_mismatch"
    row_count_drop = "row_count_drop"
    null_spike = "null_spike"
    dependency_failure = "dependency_failure"
    unknown = "unknown"


class AlertStatus(str, PyEnum):
    sent = "sent"
    failed = "failed"


class Pipeline(Base):
    __tablename__ = "pipelines"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[PipelineStatus] = mapped_column(
        SAEnum(PipelineStatus, name="pipeline_status"), default=PipelineStatus.running, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    runs: Mapped[list["PipelineRun"]] = relationship(back_populates="pipeline", cascade="all, delete-orphan")


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pipeline_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pipelines.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[RunStatus] = mapped_column(SAEnum(RunStatus, name="run_status"), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Nullable: a run that's still in progress has no finish time yet.
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_time_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    pipeline: Mapped["Pipeline"] = relationship(back_populates="runs")
    failure_events: Mapped[list["FailureEvent"]] = relationship(
        back_populates="pipeline_run", cascade="all, delete-orphan"
    )


class FailureEvent(Base):
    __tablename__ = "failure_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pipeline_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("pipeline_runs.id", ondelete="CASCADE"), nullable=False
    )
    failure_type: Mapped[FailureType] = mapped_column(SAEnum(FailureType, name="failure_type"), nullable=False)
    raw_error_log: Mapped[str] = mapped_column(Text, nullable=False)
    # Nullable: populated once the AI diagnoser (Step 5) has run.
    ai_diagnosis: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_fix_recommendations: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Nullable: set by the diagnoser once it finishes (successfully or via its
    # fallback path). created_at -> diagnosed_at is the "time to diagnose" the
    # /dashboard/summary endpoint (Step 7) averages.
    diagnosed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    pipeline_run: Mapped["PipelineRun"] = relationship(back_populates="failure_events")
    alerts: Mapped[list["AlertHistory"]] = relationship(back_populates="failure_event", cascade="all, delete-orphan")


class AlertHistory(Base):
    __tablename__ = "alert_history"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    failure_event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("failure_events.id", ondelete="CASCADE"), nullable=False
    )
    recipient_email: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    status: Mapped[AlertStatus] = mapped_column(SAEnum(AlertStatus, name="alert_status"), nullable=False)

    failure_event: Mapped["FailureEvent"] = relationship(back_populates="alerts")
