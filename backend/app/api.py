"""HTTP API (v0). Single-user local prototype: no auth, loopback bind only.

shortcut: no JWT/login. Upgrade to the token flow in the spec before binding
to 0.0.0.0 or exposing the server on a LAN.
"""
import asyncio
import logging
import shutil
from pathlib import Path

import psutil
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import asr, db, export, llm
from .audio import InvalidAudio, check_size, probe
from .config import AUDIO_DIR, MAX_UPLOAD_BYTES
from .service import ALLOWED_CHANNELS, is_valid_language, process_meeting

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

ALLOWED_SUFFIXES = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm"}


def fail(status: int, code: str, message: str, headers: dict[str, str] | None = None):
    raise HTTPException(
        status_code=status,
        detail={"code": code, "message": message},
        headers=headers,
    )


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
        try:
            folder.rmdir()  # clean up only if empty
        except OSError:
            pass
        fail(422, "AUDIO_INVALID", str(exc))
    db.add_recording(mid, channel, str(dest), duration, size)


def _require_meeting(mid: str) -> dict:
    meeting = db.get_meeting(mid)
    if not meeting:
        fail(404, "MEETING_NOT_FOUND", "meeting not found")
    return meeting


def _validate_language(language: str | None) -> str | None:
    if language is None or language == "":
        return None
    normalized = language.strip().lower()
    if not is_valid_language(normalized):
        fail(422, "INVALID_LANGUAGE", f"unsupported language mode: {normalized}")
    return normalized


def _validate_channel(channel: str) -> str:
    normalized = (channel or "").strip().lower()
    if normalized not in ALLOWED_CHANNELS:
        fail(422, "INVALID_CHANNEL", f"unsupported channel: {normalized or 'none'}")
    return normalized


def _safe_unlink(path_str: str) -> None:
    try:
        target = Path(path_str).resolve()
        audio_root = AUDIO_DIR.resolve()
        if not target.is_relative_to(audio_root):
            logger.warning("Refusing to unlink path outside AUDIO_DIR: %s", target)
            return
        target.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Failed to remove audio file %s: %s", path_str, exc)


def _start(mid: str) -> None:
    if asr.is_pending(mid):
        fail(409, "ALREADY_PROCESSING", "This meeting is already queued or processing.")
    if not db.recordings(mid):
        fail(422, "NO_RECORDINGS", "upload at least one recording before processing")
    prev_meeting = db.get_meeting(mid)
    prev_status = prev_meeting["status"] if prev_meeting else "recording"
    prev_error = prev_meeting["error"] if prev_meeting else None
    result = asr.enqueue(lambda: process_meeting(mid), job_id=mid)
    if result == "duplicate":
        fail(409, "ALREADY_PROCESSING", "This meeting is already queued or processing.")
    if not result:
        db.set_status(mid, prev_status, prev_error)
        fail(
            503,
            "ASR_QUEUE_FULL",
            "Transcription queue is at capacity. Retry shortly.",
            headers={"Retry-After": "5"},
        )
    db.set_status(mid, "processing")


# --- transcription -------------------------------------------------------

@router.post("/dictation/transcribe", status_code=202)
async def dictation_transcribe(file: UploadFile = File(...), language: str | None = Form(None)):
    lang = _validate_language(language)
    mid = db.create_meeting("dictation", Path(file.filename or "Dictation").stem,
                            consent=True, language=lang)
    try:
        await _store(mid, file, "upload")
        _start(mid)
    except HTTPException:
        shutil.rmtree(AUDIO_DIR / mid, ignore_errors=True)
        db.delete_meeting(mid)
        raise
    return {"meeting_id": mid, "status": "processing"}


class NewMeeting(BaseModel):
    title: str = Field(default="Meeting", max_length=200)
    kind: str = Field(default="meeting", max_length=32)
    consent: bool = False
    language: str | None = Field(default=None, max_length=32)


@router.post("/meetings", status_code=201)
async def create_meeting(body: NewMeeting):
    if body.kind not in ("meeting", "dictation", "upload"):
        fail(422, "INVALID_KIND", f"unsupported meeting kind: {body.kind}")
    if body.kind == "meeting" and not body.consent:
        fail(422, "CONSENT_REQUIRED", "consent must be acknowledged before recording a meeting")
    lang = _validate_language(body.language)
    mid = db.create_meeting(body.kind, body.title, consent=body.consent, language=lang)
    return {"meeting_id": mid, "status": "recording"}


@router.post("/meetings/{mid}/recordings", status_code=201)
async def upload_recording(mid: str, file: UploadFile = File(...), channel: str = Form("mic")):
    _require_meeting(mid)
    valid_channel = _validate_channel(channel)
    await _store(mid, file, valid_channel)
    return {"meeting_id": mid, "status": "recording"}


@router.post("/meetings/{mid}/process", status_code=202)
async def process(mid: str, language: str | None = None):
    _require_meeting(mid)
    if language is not None:
        lang = _validate_language(language)
        if lang:
            db.set_language(mid, lang)
    _start(mid)
    return {"meeting_id": mid, "status": "processing"}


@router.get("/meetings")
async def meetings(q: str = Query(default="", max_length=200),
                   limit: int = Query(default=50, ge=1, le=200)):
    return db.list_meetings(q, limit)


@router.get("/meetings/{mid}")
async def get_meeting(mid: str):
    return _require_meeting(mid)


@router.patch("/meetings/{mid}")
async def rename_meeting(mid: str, title: str = Form(..., min_length=1, max_length=200)):
    _require_meeting(mid)
    db.rename(mid, title.strip())
    return {"meeting_id": mid, "title": title.strip()}


@router.delete("/meetings/{mid}", status_code=204)
async def delete_meeting(mid: str):
    _require_meeting(mid)
    paths = db.delete_meeting(mid)
    for path in paths:
        _safe_unlink(path)
    folder = (AUDIO_DIR / mid).resolve()
    if folder.is_relative_to(AUDIO_DIR.resolve()):
        shutil.rmtree(folder, ignore_errors=True)


@router.patch("/meetings/{mid}/segments/{seg_id}")
async def edit_segment(mid: str, seg_id: str, text: str = Form(..., max_length=20000)):
    _require_meeting(mid)
    if not db.edit_segment(seg_id, text, meeting_id=mid):
        fail(404, "SEGMENT_NOT_FOUND", "segment not found in this meeting")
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
    term: str = Field(..., min_length=1, max_length=120)
    preferred_form: str = Field(..., min_length=1, max_length=120)


@router.get("/dictionary")
async def list_dictionary():
    return db.dictionary()


@router.post("/dictionary", status_code=201)
async def add_dictionary(entry: DictEntry):
    term = entry.term.strip()
    preferred = entry.preferred_form.strip()
    if not term or not preferred:
        fail(422, "INVALID_DICTIONARY_ENTRY", "term and preferred_form must not be blank")
    entry_id = db.add_dictionary(term, preferred)
    return {"ok": True, "id": entry_id}


@router.delete("/dictionary/{entry_id}", status_code=204)
async def delete_dictionary(entry_id: str):
    if not db.delete_dictionary(entry_id):
        fail(404, "DICTIONARY_ENTRY_NOT_FOUND", "dictionary entry not found")


# --- system --------------------------------------------------------------

@router.get("/health")
async def health():
    process = psutil.Process()
    return {
        "status": "ok",
        "ram_mb": round(process.memory_info().rss / 1024 / 1024, 1),
        "cpu_percent": psutil.cpu_percent(interval=None),
        "asr_loaded": asr.is_loaded(),
        "queue_depth": asr.depth(),
        "counts": db.health(),
    }
