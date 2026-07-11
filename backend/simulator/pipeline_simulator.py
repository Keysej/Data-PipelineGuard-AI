# Fake pipeline run generator that publishes events onto the event bus
# (event_bus.py - Kafka locally, an in-process queue for the lite cloud demo).
# Stands in for 5 real data pipelines so the rest of the system (ingestion,
# AI diagnosis, alerting, dashboard) can be built and demoed without needing
# real production pipelines wired up.
import asyncio
import random
import uuid
from datetime import datetime, timezone

from ingestion.event_bus import get_event_bus

RUN_INTERVAL_SECONDS = 10
SUCCESS_RATE = 0.8

# name -> (description, typical row count range, typical execution time range in seconds).
# Ranges are per-pipeline so the generated data looks like it comes from workloads
# of genuinely different sizes, not one uniform random pipeline repeated 5 times.
PIPELINES = {
    "Customer ETL": {
        "description": "Extracts and normalizes customer profile data from the CRM into the warehouse.",
        "row_count_range": (80_000, 150_000),
        "execution_time_range": (20.0, 90.0),
    },
    "Transaction Aggregator": {
        "description": "Aggregates raw transaction events into hourly and daily rollups.",
        "row_count_range": (200_000, 500_000),
        "execution_time_range": (60.0, 240.0),
    },
    "Risk Score Pipeline": {
        "description": "Computes per-customer risk scores from recent transaction and credit history.",
        "row_count_range": (50_000, 90_000),
        "execution_time_range": (30.0, 120.0),
    },
    "Fraud Detection Feed": {
        "description": "Streams scored transactions into the real-time fraud detection feature store.",
        "row_count_range": (300_000, 600_000),
        "execution_time_range": (15.0, 60.0),
    },
    "Daily Settlement Report": {
        "description": "Builds the end-of-day settlement report reconciling trades against clearing records.",
        "row_count_range": (10_000, 30_000),
        "execution_time_range": (45.0, 180.0),
    },
}

FAILURE_TYPES = [
    "timeout",
    "schema_mismatch",
    "row_count_drop",
    "null_spike",
    "dependency_failure",
]


def _build_error_log(failure_type: str, pipeline_name: str, expected_row_count: int) -> str:
    """Builds a raw error log string that mimics what a real pipeline failure looks like.

    The detector (Step 4) classifies failures by matching keywords in this text,
    so the phrasing here intentionally mirrors realistic scheduler/ETL error output.
    """
    if failure_type == "timeout":
        pct_complete = random.randint(15, 70)
        return (
            f"ERROR: Pipeline '{pipeline_name}' execution exceeded maximum timeout of 3600s. "
            f"Job killed by scheduler during task 'extract_and_transform'. "
            f"Last checkpoint: {pct_complete}% complete."
        )
    if failure_type == "schema_mismatch":
        columns = ["customer_id", "transaction_amount", "created_at", "account_status", "risk_tier"]
        col = random.choice(columns)
        return (
            f"ValidationError: Column '{col}' expected type INTEGER but received STRING. "
            f"Schema drift detected in source table for pipeline '{pipeline_name}'. "
            f"Upstream schema version does not match registered contract."
        )
    if failure_type == "row_count_drop":
        drop_pct = random.uniform(0.55, 0.95)
        received = int(expected_row_count * (1 - drop_pct))
        return (
            f"WARNING: Row count anomaly detected in pipeline '{pipeline_name}'. "
            f"Expected ~{expected_row_count:,} rows (7-day rolling average), "
            f"received {received:,} rows ({drop_pct * 100:.1f}% drop). Possible upstream data loss."
        )
    if failure_type == "null_spike":
        null_rate = random.uniform(15.0, 45.0)
        return (
            f"DataQualityError: NULL value spike detected in pipeline '{pipeline_name}'. "
            f"{null_rate:.1f}% NULL rate in key column exceeds threshold of 5%. "
            f"Upstream source may be missing required fields."
        )
    # dependency_failure
    return (
        f"DependencyError: Pipeline '{pipeline_name}' cannot proceed — an upstream dependency "
        f"has not completed successfully in the last 4 hours. Scheduler sensor timed out waiting "
        f"for upstream completion signal."
    )


def _generate_run_event(pipeline_name: str) -> dict:
    """Builds one simulated PipelineRun event for the given pipeline."""
    config = PIPELINES[pipeline_name]
    row_min, row_max = config["row_count_range"]
    time_min, time_max = config["execution_time_range"]
    expected_row_count = random.randint(row_min, row_max)

    started_at = datetime.now(timezone.utc)
    is_success = random.random() < SUCCESS_RATE

    event = {
        "event_id": str(uuid.uuid4()),
        "pipeline_name": pipeline_name,
        "pipeline_description": config["description"],
        "started_at": started_at.isoformat(),
    }

    if is_success:
        execution_time = round(random.uniform(time_min, time_max), 2)
        event.update(
            {
                "status": "success",
                "finished_at": started_at.isoformat(),
                "row_count": expected_row_count,
                "execution_time_seconds": execution_time,
                "failure_type": None,
                "error_message": None,
            }
        )
    else:
        failure_type = random.choice(FAILURE_TYPES)
        # Failures typically surface partway through a run, so execution time
        # is shorter than a full successful run rather than a fixed value.
        execution_time = round(random.uniform(time_min * 0.1, time_max * 0.6), 2)
        row_count = None if failure_type != "row_count_drop" else int(expected_row_count * random.uniform(0.05, 0.45))
        event.update(
            {
                "status": "failed",
                "finished_at": started_at.isoformat(),
                "row_count": row_count,
                "execution_time_seconds": execution_time,
                "failure_type": failure_type,
                "error_message": _build_error_log(failure_type, pipeline_name, expected_row_count),
            }
        )

    return event


async def run_simulator() -> None:
    """Publishes one simulated pipeline run event every RUN_INTERVAL_SECONDS, forever."""
    bus = get_event_bus()
    try:
        while True:
            pipeline_name = random.choice(list(PIPELINES.keys()))
            event = _generate_run_event(pipeline_name)
            await bus.publish(pipeline_name, event)
            print(f"[simulator] published {event['status']} run for '{pipeline_name}'")
            await asyncio.sleep(RUN_INTERVAL_SECONDS)
    finally:
        await bus.close()


if __name__ == "__main__":
    asyncio.run(run_simulator())
