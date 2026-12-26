"""Regression tests added in Phase 1 (Batch D).

Covers backend correctness, API security/error envelopes, queue safety,
and testable desktop reliability helpers.
"""
import asyncio
import io
import sqlite3
import sys
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import asr, config, db, llm, service
from app.main import app


def _make_wav_bytes(duration_sec: float = 0.5, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(b"\x00\x00" * int(duration_sec * sample_rate))
    return buf.getvalue()


def test_edited_transcript_used_by_heuristic_and_cloud_mom(monkeypatch):
    segments = [
        {
            "start_sec": 0.0,
            "end_sec": 3.0,
            "speaker": "You",
            "text": "Original raw alpha text.",
            "edited_text": "We decided to deploy beta release on Tuesday.",
        }
    ]
    mom = llm.heuristic_mom(segments, "Release Sync")
    assert "beta release" in mom["summary"].lower()
    assert "alpha" not in mom["summary"].lower()
    assert any("beta release" in d["decision"].lower() for d in mom["decisions"])

    captured = {}

    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [{
                    "message": {
                        "content": '{"summary":"s","overview":"o","discussion_points":[],'
                                   '"decisions":[],"action_items":[],"follow_ups":[]}'
                    }
                }]
            }

    def fake_post(_url, **kwargs):
        captured["body"] = kwargs["json"]
        return FakeResp()

    import httpx

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(config, "LLM_API_KEY", "sk-test")
    llm.cloud_mom(segments, "Release Sync")
    user_msg = captured["body"]["messages"][1]["content"]
    assert "beta release" in user_msg
    assert "Original raw alpha text" not in user_msg


def test_db_session_closes_connection_on_success_and_error():
    db.init_db()
    with db.db_session() as conn:
        conn.execute("SELECT 1").fetchone()
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")

    with pytest.raises(RuntimeError):
        with db.db_session() as err_conn:
            err_conn.execute("SELECT 1").fetchone()
            raise RuntimeError("boom")
    with pytest.raises(sqlite3.ProgrammingError):
        err_conn.execute("SELECT 1")


def test_dictionary_upsert_preserves_uuid_and_usage_count():
    db.init_db()
    term = "voxnote-regression-term"
    first_id = db.add_dictionary(term, "VoxNote One")
    with db.db_session() as conn:
        conn.execute("UPDATE dictionary SET usage_count=7 WHERE id=?", (first_id,))

    second_id = db.add_dictionary(term, "VoxNote Two")
    assert second_id == first_id
    entry = next(item for item in db.dictionary() if item["term"] == term)
    assert entry["preferred_form"] == "VoxNote Two"
    assert entry["usage_count"] == 7
    assert db.delete_dictionary(first_id) is True
    assert db.delete_dictionary(first_id) is False


def test_dictionary_lambda_replacement_and_no_ham_corruption():
    db.init_db()
    text = "we ate ham for lunch"
    assert service.apply_dictionary(text, db.dictionary()) == text

    # Backslash sequence in preferred_form must be inserted literally, not expanded.
    entries = [{"term": "backref test", "preferred_form": r"literal \1 value"}]
    assert service.apply_dictionary("say backref test now", entries) == r"say literal \1 value now"


def test_fts5_special_characters_and_short_queries():
    db.init_db()
    mid = db.create_meeting("meeting", "Q4 Roadmap Sync", consent=True)
    db.set_segments(mid, [{
        "start_sec": 0.0,
        "end_sec": 2.0,
        "speaker": "You",
        "text": "Discuss zx99 unique token and AI rollout.",
    }])

    for bad_query in ['"unclosed', "zx99 OR *", "foo-bar", "token:near", "((("]:
        results = db.list_meetings(bad_query)
        assert isinstance(results, list)

    assert any(m["id"] == mid for m in db.list_meetings("zx99"))
    # < 3 char query falls back to LIKE over both title and transcript
    assert any(m["id"] == mid for m in db.list_meetings("AI"))
    assert any(m["id"] == mid for m in db.list_meetings("Q4"))


def test_cross_meeting_segment_edit_rejected():
    with TestClient(app) as client:
        m1 = client.post("/api/v1/meetings", json={"title": "M1", "consent": True}).json()["meeting_id"]
        m2 = client.post("/api/v1/meetings", json={"title": "M2", "consent": True}).json()["meeting_id"]
        db.set_segments(m1, [{"start_sec": 0.0, "end_sec": 1.0, "text": "keep me"}])
        seg_id = db.get_meeting(m1)["segments"][0]["id"]

        resp = client.patch(f"/api/v1/meetings/{m2}/segments/{seg_id}", data={"text": "tampered"})
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "SEGMENT_NOT_FOUND"
        assert db.get_meeting(m1)["segments"][0]["edited_text"] is None

        ok = client.patch(f"/api/v1/meetings/{m1}/segments/{seg_id}", data={"text": "legit edit"})
        assert ok.status_code == 200
        assert db.get_meeting(m1)["segments"][0]["edited_text"] == "legit edit"


def test_invalid_language_channel_and_empty_recordings_rejected():
    with TestClient(app) as client:
        bad_lang = client.post(
            "/api/v1/meetings",
            json={"title": "Bad", "consent": True, "language": "klingon"},
        )
        assert bad_lang.status_code == 422
        assert bad_lang.json()["error"]["code"] == "INVALID_LANGUAGE"

        mid = client.post("/api/v1/meetings", json={"title": "Empty", "consent": True}).json()["meeting_id"]
        bad_proc = client.post(f"/api/v1/meetings/{mid}/process")
        assert bad_proc.status_code == 422
        assert bad_proc.json()["error"]["code"] == "NO_RECORDINGS"

        bad_chan = client.post(
            f"/api/v1/meetings/{mid}/recordings",
            files={"file": ("clip.wav", _make_wav_bytes(), "audio/wav")},
            data={"channel": "bluetooth"},
        )
        assert bad_chan.status_code == 422
        assert bad_chan.json()["error"]["code"] == "INVALID_CHANNEL"


def test_startup_queue_readiness_and_stuck_processing_recovery():
    db.init_db()
    mid = db.create_meeting("meeting", "Stuck Meeting", consent=True)
    db.set_status(mid, "processing")

    with TestClient(app) as client:
        assert asr.queue is not None
        resp = client.get(f"/api/v1/meetings/{mid}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "failed"
        assert "restart" in (data["error"] or "").lower()


def test_duplicate_asr_enqueue_and_queue_full_retry_after(monkeypatch):
    async def noop():
        await asyncio.sleep(0.05)

    asr.reset_queue()
    asr.init_queue()
    assert asr.enqueue(noop, job_id="job-1") is True
    assert asr.enqueue(noop, job_id="job-1") == "duplicate"
    asr.reset_queue()

    with TestClient(app) as client:
        mid = client.post("/api/v1/meetings", json={"title": "Queue Test", "consent": True}).json()["meeting_id"]
        up = client.post(
            f"/api/v1/meetings/{mid}/recordings",
            files={"file": ("clip.wav", _make_wav_bytes(), "audio/wav")},
            data={"channel": "mic"},
        )
        assert up.status_code == 201

        monkeypatch.setattr(asr, "enqueue", lambda _job, job_id=None: "duplicate")
        dup = client.post(f"/api/v1/meetings/{mid}/process")
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "ALREADY_PROCESSING"

        monkeypatch.setattr(asr, "enqueue", lambda _job, job_id=None: False)
        full = client.post(f"/api/v1/meetings/{mid}/process")
        assert full.status_code == 503
        assert full.headers.get("retry-after") == "5"
        assert full.json()["error"]["code"] == "ASR_QUEUE_FULL"
        assert db.get_meeting(mid)["status"] == "recording"


def test_error_envelope_cors_and_security_headers():
    with TestClient(app, raise_server_exceptions=False) as client:
        # 404 HTTP error envelope
        r404 = client.get("/api/v1/meetings/does-not-exist")
        assert r404.status_code == 404
        err = r404.json()["error"]
        assert set(("code", "message", "details", "request_id")).issubset(err.keys())
        assert r404.headers.get("x-content-type-options") == "nosniff"
        assert r404.headers.get("x-frame-options") == "DENY"
        assert r404.headers.get("x-request-id") == err["request_id"]

        # 422 FastAPI RequestValidationError envelope
        r422 = client.post("/api/v1/meetings", json={"title": "x" * 250, "consent": True})
        assert r422.status_code == 422
        err422 = r422.json()["error"]
        assert err422["code"] == "VALIDATION_ERROR"
        assert "fields" in err422["details"]

        # Untrusted origin must NOT receive wildcard CORS allow-origin
        rcors = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
        assert rcors.status_code == 200
        assert rcors.headers.get("access-control-allow-origin") != "*"


def test_upload_channel_label_is_speaker(monkeypatch):
    async def fake_transcribe(_path, prompt=None, language=None, task="transcribe"):
        return ([{"start_sec": 0.0, "end_sec": 1.0, "text": "hello world", "confidence": 0.9}], "en", 1.0)

    monkeypatch.setattr(asr, "transcribe", fake_transcribe)
    db.init_db()
    mid = db.create_meeting("dictation", "Uploaded Audio", consent=True, language="english")
    db.add_recording(mid, "upload", "dummy.wav", 1.0, 100)
    asyncio.run(service.process_meeting(mid))
    meeting = db.get_meeting(mid)
    assert meeting["status"] == "completed"
    assert meeting["segments"][0]["speaker"] == "Speaker"


def test_desktop_helpers(tmp_path: Path, monkeypatch):
    desktop_dir = str(Path(__file__).resolve().parents[2] / "desktop")
    if desktop_dir not in sys.path:
        sys.path.insert(0, desktop_dir)

    import api_client
    import capture
    import injector
    from main import cleanup_temp_files, should_allow_reprocess

    assert should_allow_reprocess(None) is False
    assert should_allow_reprocess({"status": "processing", "segments": []}) is False
    assert should_allow_reprocess({"status": "failed", "segments": []}) is True
    assert should_allow_reprocess({"status": "completed", "segments": []}) is False
    assert should_allow_reprocess({"status": "completed", "segments": [{"text": "hi"}]}) is True

    folder = tmp_path / "session"
    folder.mkdir()
    wav = folder / "mic.wav"
    wav.write_bytes(b"1234")
    cleanup_temp_files([str(wav)], folder)
    assert not wav.exists()
    assert not folder.exists()

    # Non-empty folder is preserved if another file was not uploaded.
    folder.mkdir()
    f1 = folder / "mic.wav"
    f2 = folder / "system.wav"
    f1.write_bytes(b"1")
    f2.write_bytes(b"2")
    cleanup_temp_files([str(f1)], folder)
    assert not f1.exists()
    assert f2.exists()

    # Recorder cleans up on start() failure without raising AttributeError on stop().
    class BrokenPA:
        def get_default_input_device_info(self):
            raise RuntimeError("no mic")

        def terminate(self):
            self.terminated = True

    fake_pa = BrokenPA()
    monkeypatch.setattr(capture.pyaudio, "PyAudio", lambda: fake_pa)
    rec = capture.Recorder("mic", str(tmp_path / "fail.wav"))
    with pytest.raises(RuntimeError, match="no mic"):
        rec.start()
    assert getattr(fake_pa, "terminated", False) is True
    rec.stop()

    # injector returns False cleanly when clipboard cannot be opened.
    monkeypatch.setattr(injector, "_open_clipboard_with_retry", lambda **_kw: False)
    assert injector.insert_text("hello") is False

    # api_client.export parses filename cleanly and strips any path parts.
    api = api_client.Api("http://127.0.0.1:8000/api/v1")

    class FakeExportResp:
        status_code = 200
        headers = {"content-disposition": 'attachment; filename="../meeting.md"'}
        content = b"# Test"

    monkeypatch.setattr(api.client, "get", lambda *_a, **_kw: FakeExportResp())
    payload, name = api.export("m1", "md")
    assert payload == b"# Test"
    assert name == "meeting.md"
