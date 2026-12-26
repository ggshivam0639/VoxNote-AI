"""Meeting processing pipeline: transcribe every recording, merge, persist."""
import re

from . import asr, config, db, translit

# hinglish: decode as Hindi, then romanise the Devanagari. Forcing the
# language is deliberate — auto-detect on code-mixed audio flipped between
# en/hi/te on the same file and produced timestamp spam and Telugu gibberish.
# English speech belongs in the English mode, which decodes it correctly.
# translate: Whisper's translation task, English output for any language.
LANGUAGE_CODES = {
    "hinglish": "hi",
    "english": "en",
    "translate": None,
}

# Hindi/Marathi/Auto used to be offered. Stored meetings still carry those
# values, so route them through the one Indic mode we still support.
LEGACY_MODES = {"hindi": "hinglish", "marathi": "hinglish", "auto": "hinglish"}
ALLOWED_LANGUAGES = frozenset(
    set(LANGUAGE_CODES) | set(LEGACY_MODES) | {"hi", "en", "mr"}
)
ALLOWED_CHANNELS = frozenset({"mic", "system", "upload"})
CHANNEL_LABELS = {
    "mic": "You",
    "system": "Remote",
    "upload": "Speaker",
}


def is_valid_language(mode: str | None) -> bool:
    if mode is None:
        return True
    return mode.strip().lower() in ALLOWED_LANGUAGES


def normalize_mode(mode: str | None) -> str:
    mode = (mode or config.DEFAULT_LANGUAGE).strip().lower()
    return LEGACY_MODES.get(mode, mode)


_SENTENCE_START = re.compile(r"(^|[.!?]\s+)([a-z])")


def sentence_case(text: str) -> str:
    """Capitalise sentence starts; romanised Hinglish would otherwise be all
    lowercase because Devanagari has no letter case."""
    return _SENTENCE_START.sub(lambda m: m.group(1) + m.group(2).upper(), text)


def end_mark(text: str) -> str:
    """Whisper drops the final stop on some segments; transcripts read better
    with one, and exports join segments line by line."""
    return text + "." if re.search(r"[\w\"')\]]$", text) else text


def resolve_language(mode: str | None) -> str | None:
    mode = normalize_mode(mode)
    if mode in LANGUAGE_CODES:
        return LANGUAGE_CODES[mode]
    return mode or None


def resolve_task(mode: str | None) -> str:
    return "translate" if normalize_mode(mode) == "translate" else "transcribe"


def _prompt(entries: list[dict], language: str | None) -> str | None:
    # A Latin prompt only helps when the output is Latin. For Devanagari it
    # would fight the decoder, so skip it.
    if language in ("hi", "mr"):
        return None
    return ", ".join(dict.fromkeys(
        entry["preferred_form"] for entry in entries))[:600] or None


def apply_dictionary(text: str, entries: list[dict]) -> str:
    # shortcut: literal alias replacement with word boundaries, no phonetic
    # matching. Longest alias first so "wax node gi" wins over "wax node".
    # Upgrade to fuzzy/phonetic scoring when aliases need to catch variants
    # nobody listed (e.g. "walks not").
    for entry in sorted(entries, key=lambda item: len(item["term"]), reverse=True):
        term, preferred = entry["term"], entry["preferred_form"]
        if len(term) < 3 or term == preferred:
            continue
        pattern = rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])"
        text = re.sub(pattern, lambda _m, p=preferred: p, text, flags=re.IGNORECASE)
    return text


async def process_meeting(meeting_id: str) -> None:
    try:
        recs = db.recordings(meeting_id)
        if not recs:
            raise RuntimeError("no recordings to transcribe")
        entries = db.dictionary()
        meeting = db.get_meeting(meeting_id)
        mode = normalize_mode((meeting or {}).get("language"))
        language = resolve_language(mode)
        task = resolve_task(mode)
        romanise = mode == "hinglish"
        prompt = _prompt(entries, language)

        segments: list[dict] = []
        for rec in recs:
            found, _language, _duration = await asr.transcribe(
                rec["path"], prompt=prompt, language=language, task=task)
            label = CHANNEL_LABELS.get(rec["channel"], "Speaker")
            for seg in found:
                seg["speaker"] = label
                if romanise:
                    seg["text"] = translit.to_latin(seg["text"])
                seg["text"] = apply_dictionary(seg["text"], entries)
                seg["text"] = end_mark(sentence_case(seg["text"].strip()))
            segments.extend(found)

        segments.sort(key=lambda s: (s["start_sec"], 0 if s["speaker"] == "You" else 1))
        db.set_segments(meeting_id, segments)
        db.set_status(meeting_id, "completed")
    except Exception as exc:
        db.set_status(meeting_id, "failed", str(exc)[:500])
        raise
