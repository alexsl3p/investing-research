"""FastAPI application assembly: API + UI + static, rate limiting, migrations."""
import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.auth import ensure_default_user
from app.config import settings
from app.db import SessionLocal, engine
from app.web.routes import router as web_router

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("app")

@asynccontextmanager
async def lifespan(_: FastAPI):
    from migrations.runner import run as run_migrations
    ran = run_migrations(engine)
    if ran:
        log.info("applied migrations: %s", ran)
    db = SessionLocal()
    try:
        ensure_default_user(db)
    finally:
        db.close()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0",
              description="AI Content Intelligence & Startup Discovery Agent",
              lifespan=lifespan)

# ---- simple in-memory rate limiter (per client IP, protects the single node)
_BUCKET: dict[str, deque] = defaultdict(deque)
RATE_LIMIT = 120        # requests
RATE_WINDOW = 60.0      # seconds


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    bucket = _BUCKET[ip]
    while bucket and now - bucket[0] > RATE_WINDOW:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT:
        return JSONResponse({"detail": "Слишком много запросов, подождите минуту."},
                            status_code=429)
    bucket.append(now)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    return response


app.include_router(api_router)
app.include_router(web_router)
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")),
          name="static")


@app.get("/health")
def health():
    return {"status": "ok"}
