"""
Production AI Agent — Part 6 Final Project.

Đáp ứng đủ 12 tiêu chí production readiness:
  - /health (liveness) & /ready (readiness với Redis)
  - API Key authentication (X-API-Key → 401)
  - Sliding-window rate limiting trong Redis (→ 429 + Retry-After)
  - Cost guard trong Redis (→ 402)
  - Config 100% từ environment variables
  - Structured JSON logging
  - Graceful shutdown (lifespan + SIGTERM chaining)
"""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
import signal
import time
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.auth import verify_api_key
from app.config import settings
from app.cost_guard import check_budget, record_cost
from app.rate_limiter import check_rate_limit
from app.redis_client import close_redis, redis_healthy
from utils.mock_llm import ask as llm_ask


class JsonFormatter(logging.Formatter):
    """Định dạng mỗi dòng log thành một JSON object hợp lệ."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "lvl": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in ("event", "path", "method", "status", "ms", "env", "user_id", "cost_usd"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        return json.dumps(payload, ensure_ascii=False)


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logger = logging.getLogger("production_agent")
logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
logger.handlers = [handler]
logger.propagate = False

START_TIME = time.time()

_previous_sigterm = signal.getsignal(signal.SIGTERM)


def _handle_sigterm(signum, frame):
    logger.info("Received SIGTERM, initiating graceful shutdown", extra={"event": "sigterm"})
    if callable(_previous_sigterm):
        _previous_sigterm(signum, frame)


signal.signal(signal.SIGTERM, _handle_sigterm)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(
        "Agent starting up",
        extra={"event": "startup", "env": settings.environment},
    )
    yield
    logger.info(
        "Agent shutting down gracefully",
        extra={"event": "shutdown", "env": settings.environment},
    )
    close_redis()


app = FastAPI(title="Production AI Agent", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    logger.info(
        "request completed",
        extra={
            "event": "request",
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "ms": elapsed_ms,
        },
    )
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error(
        f"Unhandled error: {type(exc).__name__}",
        extra={"event": "unhandled_error", "path": request.url.path, "status": 500},
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    user_id: Optional[str] = Field(default="anonymous", max_length=128)


@app.get("/health")
def health():
    """Liveness probe — luôn trả 200 khi process còn chạy, kể cả khi Redis mất kết nối."""
    return {
        "status": "ok",
        "environment": settings.environment,
        "uptime_seconds": round(time.time() - START_TIME, 1),
    }


@app.get("/ready")
def ready():
    """Readiness probe — 200 khi Redis sẵn sàng, 503 khi Redis không kết nối được."""
    if not redis_healthy():
        raise HTTPException(status_code=503, detail="Redis not available")
    return {"status": "ready", "redis": "connected"}


@app.post("/ask")
def ask(body: AskRequest, api_key: str = Depends(verify_api_key)):
    """Endpoint chính — có API Key auth, rate limit (Redis) và cost guard (Redis)."""
    check_rate_limit(api_key)
    check_budget()

    answer = llm_ask(body.question)

    input_tokens = max(1, len(body.question.split()) * 2)
    output_tokens = max(1, len(answer.split()) * 2)
    cost = record_cost(input_tokens, output_tokens)

    logger.info(
        "ask handled",
        extra={
            "event": "ask",
            "user_id": body.user_id,
            "cost_usd": round(cost, 6),
        },
    )
    return {
        "question": body.question,
        "answer": answer,
        "user_id": body.user_id,
        "cost_usd": round(cost, 6),
    }
