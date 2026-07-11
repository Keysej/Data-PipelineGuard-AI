# FastAPI application entrypoint for PipelineGuard.
# Boots the REST API and keeps the simulator and Kafka consumer running in the
# background so the whole system starts with a single `docker-compose up`.
import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.routes import router as api_router
from ingestion.kafka_consumer import run_consumer
from simulator.pipeline_simulator import run_simulator

# Present only in the Fly.io lite-deploy image (docker/Dockerfile.flyio),
# which bakes the built React app in here. Local dev's Dockerfile.backend
# never creates this directory, so this stays inert there.
STATIC_DIR = "static"

# The Vite dev server's origin; the dashboard (Step 8) calls this API from
# there. Configurable via env in case the frontend is ever served elsewhere.
DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "http://localhost:5173")


@asynccontextmanager
async def lifespan(app: FastAPI):
    simulator_task = asyncio.create_task(run_simulator())
    consumer_task = asyncio.create_task(run_consumer())
    yield
    simulator_task.cancel()
    consumer_task.cancel()


app = FastAPI(title="PipelineGuard", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[DASHBOARD_URL],
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness check used to confirm the backend container started correctly."""
    return {"status": "ok"}


# Registered last so it never shadows /health or the API routes above -
# Starlette matches routes in registration order, not by specificity.
if os.path.isdir(STATIC_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC_DIR, "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str) -> FileResponse:
        """Serves the built React app for any path Vite's client-side router
        owns, so refreshing on a deep link doesn't 404."""
        return FileResponse(os.path.join(STATIC_DIR, "index.html"))
