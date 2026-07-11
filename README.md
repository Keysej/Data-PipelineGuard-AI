# PipelineGuard

**AI-powered real-time monitoring, diagnosis, and alerting for data pipelines.**

Data pipelines fail quietly. A batch job times out at 3am, a schema drifts upstream,
a source starts dropping rows — and often the first sign anyone sees is a
downstream dashboard with stale or wrong numbers, hours later. PipelineGuard closes
that gap: it watches every pipeline run as it happens, classifies failures the
moment they occur, asks an LLM to explain *why* it failed and *how* to fix it, and
emails the on-call engineer a diagnosis before they've even opened their laptop.

![PipelineGuard dashboard](docs/screenshots/dashboard.png)

## What it does

1. **Detects** — every pipeline run (success or failure) streams through Kafka into Postgres in real time.
2. **Classifies** — a failed run is immediately classified into a failure type (timeout, schema mismatch, row count drop, null spike, dependency failure) from its error log.
3. **Diagnoses** — the failure, its error log, and recent run history are sent to Claude, which returns a plain-language root-cause diagnosis and 3 ranked fix recommendations.
4. **Alerts** — a formatted HTML email goes out to the on-call engineer with the diagnosis, the fixes, and a link to the dashboard.
5. **Displays** — a live dashboard shows pipeline health, recent failures (with the AI diagnosis expandable inline), and alert history.

## Architecture

```mermaid
flowchart LR
    SIM["Pipeline Simulator"] -->|publishes run events| KAFKA[("Kafka: pipeline-events")]
    KAFKA --> CONSUMER["Kafka Consumer"]
    CONSUMER -->|writes runs| DB[("PostgreSQL")]
    CONSUMER -->|on failure| DETECTOR["Failure Detector"]
    DETECTOR -->|classifies + persists| DB
    DETECTOR --> DIAGNOSER["AI Diagnoser"]
    DIAGNOSER -->|prompt + context| CLAUDE["Anthropic Claude API"]
    DIAGNOSER -->|persists diagnosis| DB
    DIAGNOSER --> ALERTER["Email Alerter"]
    ALERTER -->|sends email| SENDGRID["SendGrid API"]
    ALERTER -->|logs result| DB
    API["FastAPI REST API"] -->|reads| DB
    DASH["React Dashboard"] -->|polls every 5s| API
```

Everything after "Kafka Consumer" runs inside one FastAPI process: the consumer,
detector, diagnoser, and alerter are async tasks/functions chained together, not
separate services — simple enough to reason about, but the boundaries (`core/detector.py`,
`core/diagnoser.py`, `core/alerter.py`) are exactly where you'd split them out if this
needed to scale independently.

## Tech stack

| Layer | Choice |
|---|---|
| Backend | Python, FastAPI, async SQLAlchemy 2.0 |
| Message queue | Kafka + Zookeeper (Confluent images) |
| Database | PostgreSQL 16, Alembic migrations |
| AI diagnosis | Anthropic Claude API |
| Email alerts | SendGrid |
| Frontend | React + Vite + Tailwind CSS |
| Containerization | Docker + Docker Compose |
| Testing | Pytest |

## Setup

**Requirements:** Docker and Docker Compose. Nothing else — all dependencies run in containers.

```bash
git clone <this-repo>
cd pipelineguard
cp .env.example .env
```

Fill in `.env` with real credentials to get live behavior:

- `ANTHROPIC_API_KEY` — enables real Claude diagnoses (see [fallback behavior](#fallback-behavior-no-api-keys) if left blank)
- `SENDGRID_API_KEY`, `ALERT_FROM_EMAIL`, `ALERT_TO_EMAIL` — enables real email delivery

Then start everything with one command:

```bash
docker compose -f docker/docker-compose.yml --env-file .env up -d --build
```

This starts Zookeeper, Kafka, Postgres, the FastAPI backend (which also runs the
pipeline simulator and Kafka consumer as background tasks), and the Vite dev
server. Migrations run automatically via Alembic on first backend build.

- **Dashboard:** http://localhost:5173
- **API:** http://localhost:8000 (interactive docs at `/docs`)

By default the simulator starts from zero and takes a few minutes of real traffic
to make the dashboard feel populated. To skip that wait, seed 7 days of realistic
history immediately:

```bash
docker compose -f docker/docker-compose.yml --env-file .env exec backend python scripts/seed_db.py
```

Safe to run more than once — it no-ops if `pipeline_runs` already has data.

### Public demo deployment (Fly.io)

Kafka + Zookeeper are the right choice for local dev (production parity), but
too memory-heavy to justify for a single-process portfolio demo. The public
deploy swaps them for an in-process queue instead — same detector/diagnoser/
alerter pipeline, different transport. See `backend/ingestion/event_bus.py`.

This path uses a separate image (`docker/Dockerfile.flyio`) that builds the
React app into static files and serves them from the same FastAPI process as
the API — one container, no Kafka, deployable on Fly's free/cheap tier.
`docker-compose.yml` and local dev are untouched by any of this.

```bash
fly auth login
fly launch --dockerfile docker/Dockerfile.flyio --no-deploy
fly postgres create
fly postgres attach <postgres-app-name>   # wires DATABASE_URL as a secret
fly secrets set \
  EVENT_BUS_BACKEND=memory \
  ANTHROPIC_API_KEY="" \
  SENDGRID_API_KEY="" \
  ALERT_FROM_EMAIL="alerts@pipelineguard.dev" \
  ALERT_TO_EMAIL=""
fly deploy
```

Add real `ANTHROPIC_API_KEY`/`SENDGRID_API_KEY` values (via `fly secrets set`)
whenever you want the public demo to show live Claude diagnoses and send real
emails instead of the fallback text — no code changes needed either way.

`fly launch` is interactive and may regenerate `fly.toml` (region, app name);
that's expected — the one in this repo is a starting point.

### Running tests

```bash
docker build -f docker/Dockerfile.backend -t pipelineguard-backend backend
docker run --rm -v "$(pwd)":/workspace -w /workspace pipelineguard-backend python -m pytest -v
```

The suite (17 tests) is fully offline — no live database, Kafka, Claude, or
SendGrid calls — so it passes with or without `.env` configured.

## REST API

| Endpoint | Returns |
|---|---|
| `GET /pipelines` | All pipelines with current status, last run time, success rate |
| `GET /pipelines/{id}/runs` | Run history for one pipeline |
| `GET /failures` | Recent failure events with AI diagnosis |
| `GET /failures/{id}` | One failure event, full detail |
| `GET /alerts` | Sent alert history |
| `GET /dashboard/summary` | Aggregate stats for the summary bar |

## Example: AI diagnosis output

For a `row_count_drop` failure, `core/diagnoser.py` asks Claude for exactly this
shape and gets back something like:

```json
{
  "diagnosis": "The pipeline ingested significantly fewer rows than its 7-day rolling average, indicating a likely upstream extraction problem rather than a genuine drop in source activity.",
  "recommendations": [
    {
      "rank": 1,
      "action": "Check the upstream source/export job for partial failures or truncated exports.",
      "reasoning": "The most common cause of a sudden row count cliff is a partially failed upstream job."
    },
    {
      "rank": 2,
      "action": "Verify the extraction query's date/partition filters haven't shifted.",
      "reasoning": "An off-by-one filter bug silently drops rows without raising an error."
    },
    {
      "rank": 3,
      "action": "Re-run the pipeline once upstream is confirmed healthy and compare counts.",
      "reasoning": "Confirms whether this was a transient upstream issue or a persistent one."
    }
  ]
}
```

## Example: email alert output

```
Subject: [PipelineGuard] ALERT: Customer ETL failed — row_count_drop

  PipelineGuard Alert

  Pipeline:     Customer ETL
  Failure type: row_count_drop
  Failed at:    2026-07-06T19:29:46+00:00

  Diagnosis
  The pipeline ingested significantly fewer rows than its 7-day rolling
  average, indicating a likely upstream extraction problem rather than a
  genuine drop in source activity.

  Recommended Fixes
  1. Check the upstream source/export job for partial failures or
     truncated exports.
     The most common cause of a sudden row count cliff is a partially
     failed upstream job.
  2. Verify the extraction query's date/partition filters haven't shifted.
     An off-by-one filter bug silently drops rows without raising an error.
  3. Re-run the pipeline once upstream is confirmed healthy and compare
     counts.
     Confirms whether this was a transient upstream issue or a persistent one.

  [View in PipelineGuard Dashboard] → http://localhost:5173
```

(The real email is a formatted HTML card, not plain text — this is the rendered content.)

## Fallback behavior (no API keys)

PipelineGuard is designed to degrade gracefully rather than crash when
`ANTHROPIC_API_KEY` or `SENDGRID_API_KEY` aren't configured:

- **No Claude key:** `core/diagnoser.py` catches the API error, logs it, and stores
  a fallback diagnosis ("AI diagnosis unavailable...") so the `FailureEvent` is
  never stuck at `null`.
- **No SendGrid key:** `core/alerter.py` catches the send failure and logs an
  `AlertHistory` row with `status: failed`, so the attempt is still visible in the
  dashboard instead of silently disappearing.

Add real keys to `.env` and restart the backend — both start working immediately,
no code changes required.
