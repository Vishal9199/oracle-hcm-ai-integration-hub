"""Entrypoint for the offline Mock Oracle Fusion HCM REST API.

IMPORTANT:
This service is a behaviorally representative local mock for offline development
and testing when HCM_MODE=mock. Switch HCM_MODE=oracle to target a real Oracle
Fusion Cloud HCM pod.
"""

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, Request
from app.config import settings
from app.errors import register_exception_handlers
from app.routers import absences, admin, documents, goals, learning, workers
from app.seed import seed_database

logging.basicConfig(level=settings.log_level, format="%(message)s")
logger = logging.getLogger("mock_hcm_api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    count = seed_database(force=False)
    logger.info(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "service": "mock-hcm-api",
                "event": "startup",
                "seededWorkers": count,
                "restPrefix": settings.api_prefix,
            }
        )
    )
    yield


app = FastAPI(
    title="Mock Oracle Fusion HCM REST API (Offline Dev Only)",
    description=(
        "Behaviorally representative mock of Oracle Fusion HCM REST APIs "
        "(/hcmRestApi/resources/11.13.18.05/) for offline SIT/dev testing. "
        "NOT a complete replica of Oracle Fusion Cloud HCM."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

register_exception_handlers(app)


@app.middleware("http")
async def correlation_and_logging_middleware(request: Request, call_next):
    corr_id = request.headers.get("X-Correlation-Id") or str(uuid.uuid4())
    request.state.correlation_id = corr_id
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = round((time.perf_counter() - start) * 1000, 2)
    response.headers["X-Correlation-Id"] = corr_id
    logger.info(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "service": "mock-hcm-api",
                "correlationId": corr_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "durationMs": duration_ms,
            }
        )
    )
    return response


app.include_router(admin.router)
app.include_router(workers.router)
app.include_router(absences.router)
app.include_router(goals.router)
app.include_router(learning.router)
app.include_router(documents.router)
