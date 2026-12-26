"""Smoke tests for the prototype paths that do not need a Whisper model."""
from pathlib import Path

import pytest

from app import db, export
from app.audio import InvalidAudio, probe
from app.llm import generate_mom
from app.service import apply_dictionary


def test_meeting_roundtrip_and_search():
    db.init_db()
    mid = db.create_meeting("dictation", "Quarterly prototype review", consent=True)
    db.set_segments(mid, [
        {"start_sec": 0.0, "end_sec": 2.0, "speaker": "You",
         "text": "We decided to ship the prototype on Friday.", "confidence": 0.9},
        {"start_sec": 2.0, "end_sec": 4.0, "speaker": "You",
         "text": "Shivam will prepare the demo script.", "confidence": 0.9},
    ])

    assert db.get_meeting(mid)["segments"][0]["text"].startswith("We decided")
    assert any(m["id"] == mid for m in db.list_meetings("prototype"))
    assert any(m["id"] == mid for m in db.list_meetings("Quarterly"))

    # editing a segment must update the FTS index (trigger)
    segment_id = db.get_meeting(mid)["segments"][0]["id"]
    db.edit_segment(segment_id, "We agreed to ship the recorder on Monday.")
    assert any(m["id"] == mid for m in db.list_meetings("recorder"))
    assert not any(m["id"] == mid for m in db.list_meetings("ship the prototype"))


def test_heuristic_mom_never_invents_owner():
    segments = [
        {"start_sec": 1.0, "text": "We decided to use SQLite for the prototype."},
        {"start_sec": 5.0, "text": "Shivam will prepare the demo by Thursday."},
        {"start_sec": 9.0, "text": "The weather was nice."},
    ]
    mom = generate_mom(segments, "Review")
    assert mom["summary"]
    assert mom["overview"]
    assert mom["decisions"][0]["needs_review"] is True
    assert mom["decisions"][0]["evidence_text"]
    assert all(item["owner"] is None for item in mom["action_items"])
    assert all(item["deadline"] is None for item in mom["action_items"])


def test_mom_scans_the_whole_meeting():
    # Regression: the old heuristic stopped after the 8th segment, so the last
    # thing said in a meeting never reached the minutes.
    segments = [
        {"start_sec": float(i), "text": f"Point number {i} about the budget."}
        for i in range(1, 10)
    ]
    segments.append({"start_sec": 10.0,
                     "text": "We should add the plugins API for Zoom."})
    mom = generate_mom(segments, "Review")
    assert any("plugins" in item["task"] for item in mom["action_items"])
    assert all("Point number" not in item["task"] for item in mom["action_items"])


def test_mom_does_not_copy_transcript_as_discussion():
    segments = [
        {"start_sec": 0.0, "text": "Hello everyone and welcome to the weekly sync."},
        {"start_sec": 4.0, "text": "The recorder needs WASAPI loopback support."},
        {"start_sec": 8.0, "text": "WASAPI loopback captures system audio on Windows."},
        {"start_sec": 12.0, "text": "We decided to ship the recorder on Friday."},
        {"start_sec": 16.0, "text": "Thanks everyone, goodbye."},
    ]
    mom = generate_mom(segments, "Sync")
    texts = [item["summary"] for item in mom["discussion_points"]]
    total = " ".join(segment["text"] for segment in segments)
    assert len(texts) < len(segments)
    assert len(mom["summary"]) < len(total)


def test_seeded_dictionary_repairs_names():
    db.init_db()
    repaired = apply_dictionary(
        "in our box note ai we use whisper flow and fast api", db.dictionary())
    assert "VoxNote" in repaired
    assert "Wispr Flow" in repaired
    assert "FastAPI" in repaired


def test_dictionary_does_not_corrupt_correct_spelling():
    # regression: alias "voxnot" used to match inside "VoxNote" -> "VoxNotee"
    db.init_db()
    repaired = apply_dictionary("in our VoxNote AI we use Python", db.dictionary())
    assert repaired == "in our VoxNote AI we use Python"
    assert "VoxNotee" not in repaired


def test_summary_is_persisted():
    db.init_db()
    mid = db.create_meeting("dictation", "Summary roundtrip")
    db.set_segments(mid, [{"start_sec": 0, "end_sec": 2,
                           "text": "We decided to ship the recorder on Friday."}])
    mom = generate_mom(db.get_meeting(mid)["segments"], "Summary roundtrip")
    db.save_mom(mid, mom)
    stored = db.get_meeting(mid)["mom"]
    assert stored["summary"] == mom["summary"]
    assert stored["summary"]


def test_export_contains_transcript():
    meeting = {"title": "Demo", "kind": "meeting", "status": "completed",
               "created_at": "2026-01-01T10:00:00+00:00"}
    segments = [{"start_sec": 3.0, "end_sec": 4.0, "speaker": "You", "text": "Hello world"}]
    mom = {"overview": "Short.", "discussion_points": [], "decisions": [],
           "action_items": [], "follow_ups": []}
    markdown = export.to_markdown(meeting, segments, mom)
    assert "# Demo" in markdown and "Hello world" in markdown and "00:00:03" in markdown
    assert export.to_docx(meeting, segments, mom)[:2] == b"PK"


def test_dictionary_replacement():
    entries = [{"term": "faster whisper", "preferred_form": "Faster-Whisper"}]
    assert apply_dictionary("we use faster whisper daily", entries) == \
        "we use Faster-Whisper daily"


def test_invalid_audio_rejected(tmp_path: Path):
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not audio at all")
    with pytest.raises(InvalidAudio):
        probe(str(bad))


def test_delete_clears_search_index():
    db.init_db()
    mid = db.create_meeting("meeting", "Delete me please")
    db.set_segments(mid, [{"start_sec": 0, "end_sec": 1, "text": "zzuniquezz token"}])
    assert any(m["id"] == mid for m in db.list_meetings("zzuniquezz"))
    db.delete_meeting(mid)
    assert not any(m["id"] == mid for m in db.list_meetings("zzuniquezz"))
    assert not any(m["id"] == mid for m in db.list_meetings("Delete me please"))


def test_language_modes():
    from app.service import resolve_language, resolve_task, sentence_case

    assert resolve_language("hinglish") == "hi"    # decode Hindi, then romanise
    assert resolve_language("english") == "en"
    assert resolve_language("hindi") == "hi"       # legacy rows fall back to Hinglish
    assert resolve_language("marathi") == "hi"
    assert resolve_language("auto") == "hi"
    assert resolve_language("translate") is None   # English output via task
    assert resolve_language(None) == "hi"          # default is Hinglish
    assert resolve_language("hi") == "hi"          # raw codes pass through
    assert resolve_task("translate") == "translate"
    assert resolve_task("hinglish") == "transcribe"
    assert (sentence_case("mera naam shivam hai. voxnote ai achha hai! theek?")
            == "Mera naam shivam hai. Voxnote ai achha hai! Theek?")
    from app.service import end_mark
    assert end_mark("to mera naam shivam hai") == "to mera naam shivam hai."
    assert end_mark("kya haal hai?") == "kya haal hai?"
    assert end_mark("theek hai)") == "theek hai)."


def test_hinglish_transliteration():
    from app.translit import to_latin

    assert to_latin("मेरा नाम शिवम है") == "mera naam shivam hai"
    assert to_latin("VoxNote AI अच्छा है").startswith("VoxNote AI ")
    assert to_latin("कोई देवनागरी नहीं") == "koi devanaagari naheen"
    assert to_latin("कॉल") == "kol"          # candra o no longer leaks
    assert to_latin("ॐ ॐ") == "om om"
    assert to_latin("में") == "mein"
    assert to_latin("मैं") == "main"


def test_asr_drops_repetition_garbage():
    from app.asr import _looks_bad

    assert _looks_bad("ॐ ॐ ॐ ॐ ॐ ॐ ॐ ॐ ॐ ॐ")
    assert _looks_bad("ॐ ॐ ॐ ॐ")
    assert _looks_bad("text with a \ufffd replacement char")
    assert _looks_bad("record чи geç diseases")          # Cyrillic drift
    assert _looks_bad("ఏంర్కపతాసం సిఃరుద్త")            # Telugu misdetection
    assert not _looks_bad("we should ship the prototype on Friday")
