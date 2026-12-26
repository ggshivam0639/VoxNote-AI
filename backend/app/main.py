import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from . import asr, db
from .api import router
from .config import HOST, PORT

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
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
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)


@app.exception_handler(HTTPException)
async def error_handler(_request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {
        "code": "ERROR", "message": str(exc.detail)}
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {**detail, "request_id": str(uuid.uuid4())}},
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
