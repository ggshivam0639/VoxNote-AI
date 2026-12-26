import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from . import asr, db
from .api import router
from .config import ALLOWED_ORIGINS, HOST, LOOPBACK_HOSTS, PORT

logger = logging.getLogger(__name__)


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict | list | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details if details is not None else {},
                "request_id": request_id,
            }
        },
    )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if HOST not in LOOPBACK_HOSTS:
        raise RuntimeError(
            f"Refusing to bind unauthenticated prototype to non-loopback host '{HOST}'. "
            "Set HOST=127.0.0.1 until authentication is implemented."
        )
    db.init_db()
    recovered = db.recover_stuck_meetings()
    if recovered:
        logger.warning("Recovered %d meeting(s) stuck in 'processing' state", recovered)
    asr.init_queue()
    worker = asyncio.create_task(asr.worker())
    try:
        yield
    finally:
        worker.cancel()
        try:
            await worker
        except asyncio.CancelledError:
            pass
        asr.reset_queue()


app = FastAPI(title="VoxNote AI", version="0.1.0", lifespan=lifespan)

if ALLOWED_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    )


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


app.include_router(router)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {
        "code": "ERROR",
        "message": str(exc.detail),
    }
    return _error_response(
        request,
        exc.status_code,
        detail.get("code", "ERROR"),
        detail.get("message", "Request failed"),
        details=detail.get("details"),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    fields = [
        {"loc": [str(part) for part in err.get("loc", ())], "msg": err.get("msg", "")}
        for err in exc.errors()
    ]
    return _error_response(
        request,
        422,
        "VALIDATION_ERROR",
        "Request validation failed.",
        details={"fields": fields},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, _exc: Exception):
    logger.exception("Unhandled error for %s %s", request.method, request.url.path)
    return _error_response(
        request,
        500,
        "INTERNAL_ERROR",
        "An unexpected internal error occurred.",
    )


@app.get("/")
async def root():
    return {"name": "VoxNote AI", "version": "0.1.0", "docs": "/docs"}


@app.get("/health")
async def health_alias():
    # convenience alias: some tools probe /health instead of /api/v1/health
    from .api import health

    return await health()


if __name__ == "__main__":
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=False)
