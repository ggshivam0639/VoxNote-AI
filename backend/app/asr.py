"""Faster-Whisper ASR: one lazily-loaded model, one serial job queue.

CPU-only target (Ryzen 5 7520U, 16 GB). Inference runs in a single worker
thread so the event loop and HTTP requests never block.
"""
import asyncio
import math
import os
import re

from faster_whisper import WhisperModel

from .config import ASR_MODEL_HINGLISH, ASR_MODEL_SIZE, MODELS_DIR, QUEUE_MAX

_models: dict[str, WhisperModel] = {}
queue: asyncio.Queue | None = None
active_job: str | None = None


def is_loaded() -> bool:
    return bool(_models)


def _model_name(language: str | None, task: str) -> str:
    """Hinglish/Hindi share the Indic model; English and translation stay on
    the fast default. Two models cached at most, ~2 GB with turbo."""
    return ASR_MODEL_HINGLISH if language != "en" and task == "transcribe" else ASR_MODEL_SIZE


def _load(name: str = ASR_MODEL_SIZE) -> WhisperModel:
    model = _models.get(name)
    if model is None:
        os.makedirs(MODELS_DIR, exist_ok=True)
        model = WhisperModel(
            name,
            device="cpu",
            compute_type="int8",
            cpu_threads=4,
            num_workers=1,
            download_root=str(MODELS_DIR),
        )
        _models[name] = model
    return model


_WRONG_SCRIPT = re.compile(
    r"[\u0400-\u06ff\u0980-\u0dff\u4e00-\u9fff\uac00-\ud7af]")


def _looks_bad(text: str) -> bool:
    """Drop repetition loops and decoder garbage that Whisper emits on noise."""
    if "\ufffd" in text or _WRONG_SCRIPT.search(text):
        return True
    words = text.split()
    return len(words) >= 4 and len(set(words)) / len(words) < 0.34


def _run(path: str, prompt: str | None, language: str | None, task: str):
    model = _load(_model_name(language, task))
    segments, info = model.transcribe(
        path,
        language=language,
        task=task,
        vad_filter=True,
        initial_prompt=prompt or None,
        condition_on_previous_text=False,
        beam_size=1,
    )
    out = []
    for seg in segments:
        text = " ".join(seg.text.replace("\ufffd", "").split())
        if not text or _looks_bad(text) or seg.compression_ratio > 2.4:
            continue
        confidence = round(min(1.0, max(0.0, math.exp(max(seg.avg_logprob, -5.0)))), 3)
        out.append({
            "start_sec": round(seg.start, 2),
            "end_sec": round(seg.end, 2),
            "text": text,
            "confidence": confidence,
        })
    return out, info.language, round(info.duration, 2)


async def transcribe(path: str, prompt: str | None = None,
                     language: str | None = None, task: str = "transcribe"):
    return await asyncio.to_thread(_run, path, prompt, language, task)


def enqueue(job) -> bool:
    """Queue a zero-argument coroutine factory. Returns False when full."""
    global queue
    if queue is None:
        raise RuntimeError("queue not started")
    try:
        queue.put_nowait(job)
        return True
    except asyncio.QueueFull:
        return False


async def worker() -> None:
    global queue, active_job
    queue = asyncio.Queue(maxsize=QUEUE_MAX)
    while True:
        job = await queue.get()
        active_job = getattr(job, "__name__", "job")
        try:
            await job()
        except Exception as exc:  # job records its own failure state in the DB
            print(f"[asr] job failed: {exc}")
        finally:
            active_job = None
            queue.task_done()


def depth() -> int:
    return queue.qsize() if queue else 0
