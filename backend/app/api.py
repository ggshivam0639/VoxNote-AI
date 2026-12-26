"""HTTP API (v0). Single-user local prototype: no auth, loopback bind only.

shortcut: no JWT/login. Upgrade to the token flow in the spec before binding
to 0.0.0.0 or exposing the server on a LAN.
"""
import asyncio
import shutil
from pathlib import Path

import psutil
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from . import asr, db, export, llm
from .audio import InvalidAudio, check_size, probe
from .config import AUDIO_DIR, MAX_UPLOAD_BYTES
from .service import process_meeting

router = APIRouter(prefix="/api/v1")

ALLOWED_SUFFIXES = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm"}


def fail(status: int, code: str, message: str):
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


async def _save_upload(file: UploadFile, dest: Path) -> tuple[int, Path]:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        fail(422, "UNSUPPORTED_FORMAT", f"unsupported audio format: {suffix or 'none'}")
    dest = dest.with_suffix(suffix)
    size = 0
    with dest.open("wb") as handle:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                handle.close()
                dest.unlink(missing_ok=True)
                fail(413, "AUDIO_TOO_LARGE", "file exceeds the upload limit")
            handle.write(chunk)
    return size, dest


async def _store(mid: str, file: UploadFile, channel: str) -> None:
    folder = AUDIO_DIR / mid
    folder.mkdir(parents=True, exist_ok=True)
    size, dest = await _save_upload(file, folder / channel)
    try:
        check_size(size)
        duration = probe(str(dest))
    except InvalidAudio as exc:
        dest.unlink(missing_ok=True)
        fail(422, "AUDIO_INVALID", str(exc))
    db.add_recording(mid, channel, str(dest), duration, size)


def _require_meeting(mid: str) -> dict:
    meeting = db.get_meeting(mid)
    if not meeting:
        fail(404, "MEETING_NOT_FOUND", "meeting not found")
    return meeting


def _start(mid: str) -> None:
    db.set_status(mid, "processing")
    if not asr.enqueue(lambda: process_meeting(mid)):
        db.set_status(mid, "failed", "ASR queue full")
        fail(503, "ASR_QUEUE_FULL", "Transcription queue is at capacity. Retry shortly.")


# --- transcription -------------------------------------------------------

@router.post("/dictation/transcribe", status_code=202)
async def dictation_transcribe(file: UploadFile = File(...), language: str | None = Form(None)):
    mid = db.create_meeting("dictation", Path(file.filename or "Dictation").stem,
                            consent=True, language=language or None)
    try:
        await _store(mid, file, "mic")
    except HTTPException:
        shutil.rmtree(AUDIO_DIR / mid, ignore_errors=True)
        db.delete_meeting(mid)
        raise
    _start(mid)
    return {"meeting_id": mid, "status": "processing"}


class NewMeeting(BaseModel):
    title: str = "Meeting"
    kind: str = "meeting"
    consent: bool = False
    language: str | None = None


@router.post("/meetings", status_code=201)
async def create_meeting(body: NewMeeting):
    if body.kind == "meeting" and not body.consent:
        fail(422, "CONSENT_REQUIRED", "consent must be acknowledged before recording a meeting")
    mid = db.create_meeting(body.kind, body.title, consent=body.consent,
                            language=body.language)
    return {"meeting_id": mid, "status": "recording"}


@router.post("/meetings/{mid}/recordings", status_code=201)
async def upload_recording(mid: str, file: UploadFile = File(...), channel: str = Form("mic")):
    _require_meeting(mid)
    await _store(mid, file, channel if channel in ("mic", "system") else "mic")
    return {"meeting_id": mid, "status": "recording"}


@router.post("/meetings/{mid}/process", status_code=202)
async def process(mid: str, language: str | None = None):
    _require_meeting(mid)
    if language:
        db.set_language(mid, language)
    _start(mid)
    return {"meeting_id": mid, "status": "processing"}


@router.get("/meetings")
async def meetings(q: str = "", limit: int = 50):
    return db.list_meetings(q, limit)


@router.get("/meetings/{mid}")
async def get_meeting(mid: str):
    return _require_meeting(mid)


@router.patch("/meetings/{mid}")
async def rename_meeting(mid: str, title: str = Form(...)):
    _require_meeting(mid)
    db.rename(mid, title)
    return {"meeting_id": mid, "title": title}


@router.delete("/meetings/{mid}", status_code=204)
async def delete_meeting(mid: str):
    _require_meeting(mid)
    for path in db.delete_meeting(mid):
        Path(path).unlink(missing_ok=True)
    shutil.rmtree(AUDIO_DIR / mid, ignore_errors=True)


@router.patch("/meetings/{mid}/segments/{seg_id}")
async def edit_segment(mid: str, seg_id: str, text: str = Form(...)):
    _require_meeting(mid)
    db.edit_segment(seg_id, text)
    return {"segment_id": seg_id}


@router.post("/meetings/{mid}/mom")
async def generate_mom(mid: str):
    meeting = _require_meeting(mid)
    if not meeting["segments"]:
        fail(422, "NO_TRANSCRIPT", "transcribe the meeting before generating minutes")
    mom = await asyncio.to_thread(llm.generate_mom, meeting["segments"], meeting["title"])
    db.save_mom(mid, mom)
    return mom


@router.get("/meetings/{mid}/export")
async def export_meeting(mid: str, format: str = "md"):
    meeting = _require_meeting(mid)
    segments, mom = meeting["segments"], meeting["mom"]
    if format == "docx":
        payload = export.to_docx(meeting, segments, mom)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif format == "md":
        payload = export.to_markdown(meeting, segments, mom).encode("utf-8")
        media = "text/markdown; charset=utf-8"
    else:
        fail(422, "UNSUPPORTED_FORMAT", "format must be md or docx")
    name = export.filename(meeting, format)
    return Response(payload, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --- personal dictionary -------------------------------------------------

class DictEntry(BaseModel):
    term: str
    preferred_form: str


@router.get("/dictionary")
async def list_dictionary():
    return db.dictionary()


@router.post("/dictionary", status_code=201)
async def add_dictionary(entry: DictEntry):
    db.add_dictionary(entry.term.strip(), entry.preferred_form.strip())
    return {"ok": True}


@router.delete("/dictionary/{entry_id}", status_code=204)
async def delete_dictionary(entry_id: str):
    db.delete_dictionary(entry_id)


# --- system --------------------------------------------------------------

@router.get("/health")
async def health():
    process = psutil.Process()
    return {
        "status": "ok",
        "ram_mb": round(process.memory_info().rss / 1024 / 1024, 1),
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "asr_loaded": asr.is_loaded(),
        "queue_depth": asr.depth(),
        "counts": db.health(),
    }
