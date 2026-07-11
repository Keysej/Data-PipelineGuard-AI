# Seeds 7 days of realistic pipeline run history across all 5 pipelines so
# the dashboard looks populated on first launch, instead of empty until the
# live simulator slowly fills it in in real time.
#
# Runs entirely offline: no Kafka, no live Claude/SendGrid calls. It reuses
# the simulator's pipeline configs and error-log generator for realistic,
# consistent data, and fills in a canned diagnosis per failure type so the
# Failure Log's expand view has real-looking content immediately rather than
# thousands of live API calls against a key that may not even be configured
# yet. Idempotent: skips seeding if pipeline_runs already has data.
import asyncio
import json
import os
import random
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from core.detector import classify_failure_type
from db.database import AsyncSessionLocal, engine
from db.models import AlertHistory, AlertStatus, FailureEvent, Pipeline, PipelineRun, PipelineStatus, RunStatus
from simulator.pipeline_simulator import FAILURE_TYPES, PIPELINES, SUCCESS_RATE, _build_error_log

SEED_DAYS = 7
RUN_INTERVAL_MINUTES = 15
ALERT_RECIPIENT = os.environ.get("ALERT_TO_EMAIL") or "oncall@pipelineguard.dev"

# Canned, deterministic diagnoses so seeded historical failures have
# realistic-looking content without making thousands of live Claude API
# calls. Real-time failures still go through the actual diagnoser (Step 5).
CANNED_DIAGNOSES = {
    "timeout": {
        "diagnosis": (
            "The pipeline was killed by the scheduler after exceeding its 3600s timeout ceiling, "
            "most likely because the extract_and_transform step is processing a larger-than-usual "
            "batch or is blocked waiting on a slow upstream query."
        ),
        "recommendations": [
            {
                "rank": 1,
                "action": "Increase the scheduler timeout for this job from 3600s to a more generous ceiling.",
                "reasoning": "The job may simply need more time as data volume grows.",
            },
            {
                "rank": 2,
                "action": "Profile the extract_and_transform step to find the slow query or transformation.",
                "reasoning": "A single slow step is a more common root cause than overall volume growth.",
            },
            {
                "rank": 3,
                "action": "Add checkpointing so partial progress isn't lost on the next run.",
                "reasoning": "Reduces the cost of transient slowdowns even if the root cause isn't fixed yet.",
            },
        ],
    },
    "schema_mismatch": {
        "diagnosis": (
            "An upstream source column changed type or was renamed without a corresponding update to "
            "this pipeline's schema contract, causing validation to fail before the transform step could run."
        ),
        "recommendations": [
            {
                "rank": 1,
                "action": "Compare the current upstream schema against the registered contract to find the drift.",
                "reasoning": "Pinpoints exactly which column changed so the fix can be scoped precisely.",
            },
            {
                "rank": 2,
                "action": "Coordinate with the upstream team to confirm whether the schema change was intentional.",
                "reasoning": "Schema drift is often an unannounced change on the producing side.",
            },
            {
                "rank": 3,
                "action": "Add a schema-validation gate that fails fast with a clear diff instead of a generic error.",
                "reasoning": "Makes the next occurrence faster to diagnose.",
            },
        ],
    },
    "row_count_drop": {
        "diagnosis": (
            "The pipeline ingested significantly fewer rows than its 7-day rolling average, indicating "
            "a likely upstream extraction problem rather than a genuine drop in source activity."
        ),
        "recommendations": [
            {
                "rank": 1,
                "action": "Check the upstream source/export job for partial failures or truncated exports.",
                "reasoning": "The most common cause of a sudden row count cliff is a partially failed upstream job.",
            },
            {
                "rank": 2,
                "action": "Verify the extraction query's date/partition filters haven't shifted.",
                "reasoning": "An off-by-one filter bug silently drops rows without raising an error.",
            },
            {
                "rank": 3,
                "action": "Re-run the pipeline once upstream is confirmed healthy and compare counts.",
                "reasoning": "Confirms whether this was a transient upstream issue or a persistent one.",
            },
        ],
    },
    "null_spike": {
        "diagnosis": (
            "A key column's NULL rate spiked well above the 5% threshold, suggesting the upstream source "
            "is missing required fields for a subset of records rather than a transformation bug here."
        ),
        "recommendations": [
            {
                "rank": 1,
                "action": "Inspect a sample of the NULL rows to identify a common upstream source or batch.",
                "reasoning": "NULL spikes are usually concentrated in one upstream partition, not random.",
            },
            {
                "rank": 2,
                "action": "Confirm the upstream producer hasn't changed a required field to optional.",
                "reasoning": "A relaxed upstream contract is the most common root cause of a sudden spike.",
            },
            {
                "rank": 3,
                "action": "Add a pre-load data quality check that blocks ingestion above the NULL threshold.",
                "reasoning": "Prevents bad data from silently reaching downstream consumers next time.",
            },
        ],
    },
    "dependency_failure": {
        "diagnosis": (
            "This pipeline's upstream dependency hasn't completed successfully within the expected window, "
            "so the scheduler correctly blocked this run rather than processing stale or incomplete data."
        ),
        "recommendations": [
            {
                "rank": 1,
                "action": "Check the upstream pipeline's own run history for a failure or delay.",
                "reasoning": "This pipeline is a symptom, not the root cause - the fix is almost always upstream.",
            },
            {
                "rank": 2,
                "action": "Confirm the dependency sensor's timeout window still matches upstream's typical runtime.",
                "reasoning": "If upstream has gotten slower over time, the sensor may need a longer window.",
            },
            {
                "rank": 3,
                "action": "Manually trigger this pipeline once the upstream dependency confirms completion.",
                "reasoning": "Unblocks this run immediately without waiting for the next scheduled attempt.",
            },
        ],
    },
}


async def _get_or_create_pipelines(session) -> dict[str, Pipeline]:
    pipelines: dict[str, Pipeline] = {}
    for name, config in PIPELINES.items():
        result = await session.execute(select(Pipeline).where(Pipeline.name == name))
        pipeline = result.scalar_one_or_none()
        if pipeline is None:
            pipeline = Pipeline(name=name, description=config["description"])
            session.add(pipeline)
        pipelines[name] = pipeline
    await session.flush()
    return pipelines


async def seed() -> None:
    async with AsyncSessionLocal() as session:
        existing_runs = (await session.execute(select(func.count(PipelineRun.id)))).scalar_one()
        if existing_runs > 0:
            print(f"pipeline_runs already has {existing_runs} rows - skipping seed.")
            return

        pipelines = await _get_or_create_pipelines(session)

        now = datetime.now(timezone.utc)
        start = now - timedelta(days=SEED_DAYS)
        total_runs = 0
        total_failures = 0

        for name, pipeline in pipelines.items():
            config = PIPELINES[name]
            row_min, row_max = config["row_count_range"]
            time_min, time_max = config["execution_time_range"]

            current = start
            last_status = PipelineStatus.success
            while current < now:
                expected_row_count = random.randint(row_min, row_max)
                run_id = uuid.uuid4()
                is_success = random.random() < SUCCESS_RATE

                if is_success:
                    session.add(
                        PipelineRun(
                            id=run_id,
                            pipeline_id=pipeline.id,
                            status=RunStatus.success,
                            started_at=current,
                            finished_at=current,
                            row_count=expected_row_count,
                            execution_time_seconds=round(random.uniform(time_min, time_max), 2),
                        )
                    )
                    last_status = PipelineStatus.success
                else:
                    failure_label = random.choice(FAILURE_TYPES)
                    error_message = _build_error_log(failure_label, name, expected_row_count)
                    row_count = (
                        int(expected_row_count * random.uniform(0.05, 0.45))
                        if failure_label == "row_count_drop"
                        else None
                    )
                    session.add(
                        PipelineRun(
                            id=run_id,
                            pipeline_id=pipeline.id,
                            status=RunStatus.failed,
                            started_at=current,
                            finished_at=current,
                            row_count=row_count,
                            execution_time_seconds=round(random.uniform(time_min * 0.1, time_max * 0.6), 2),
                            error_message=error_message,
                        )
                    )

                    # Same classifier the live ingestion path uses, so seeded
                    # data is labeled exactly as production would label it.
                    failure_type = classify_failure_type(error_message)
                    canned = CANNED_DIAGNOSES[failure_type.value]
                    diagnosed_at = current + timedelta(seconds=random.randint(3, 12))
                    failure_event_id = uuid.uuid4()

                    session.add(
                        FailureEvent(
                            id=failure_event_id,
                            pipeline_run_id=run_id,
                            failure_type=failure_type,
                            raw_error_log=error_message,
                            ai_diagnosis=canned["diagnosis"],
                            ai_fix_recommendations=json.dumps(canned["recommendations"]),
                            email_sent=True,
                            created_at=current,
                            diagnosed_at=diagnosed_at,
                        )
                    )
                    session.add(
                        AlertHistory(
                            failure_event_id=failure_event_id,
                            recipient_email=ALERT_RECIPIENT,
                            subject=f"[PipelineGuard] ALERT: {name} failed — {failure_type.value}",
                            sent_at=diagnosed_at,
                            status=AlertStatus.sent,
                        )
                    )
                    total_failures += 1
                    last_status = PipelineStatus.failed

                total_runs += 1
                current += timedelta(minutes=RUN_INTERVAL_MINUTES)

            pipeline.status = last_status

        await session.commit()

    await engine.dispose()
    print(
        f"Seeded {total_runs} pipeline runs ({total_failures} failures) across "
        f"{len(pipelines)} pipelines over {SEED_DAYS} days."
    )


if __name__ == "__main__":
    asyncio.run(seed())
