"""Meeting Minutes generation.

Default is a deterministic, offline extractive summariser so the prototype
demos with no API key and no transcript leaving the machine. An
OpenAI-compatible provider is used only when LLM_PROVIDER=openai.

Both paths obey the same rule: never invent an owner, deadline or decision.
Anything inferred is flagged needs_review.
"""
import json
import logging
import re
from collections import Counter

from . import config

logger = logging.getLogger(__name__)

# Patterns are deliberately stricter than a bare "will": "we will use Python"
# is a plan, not an action item.
ACTION_PATTERNS = [
    r"\bneed to\b", r"\bneeds to\b", r"\bmust\b", r"\bshould\b",
    r"\baction item\b", r"\bfollow[- ]?up\b", r"\bdeadline\b", r"\bassigned?\b",
    r"\bwill (prepare|send|share|finish|complete|test|create|update|review|add|write|check|fix|book|schedule)\b",
    r"\b(karna hai|karenge|karni hai|karna)\b",
]
DECISION_PATTERNS = [
    r"\bdecid", r"\bdecision\b", r"\bagreed?\b", r"\bfinaliz", r"\bapproved?\b",
    r"\bwe will go with\b", r"\bconfirmed?\b",
]
ACTION_RE = [re.compile(p, re.I) for p in ACTION_PATTERNS]
DECISION_RE = [re.compile(p, re.I) for p in DECISION_PATTERNS]

SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")
LEADING_FILLER = re.compile(
    r"^(?:so|and|but|okay|ok|yeah|um|uh|well|then|also)\b[, ]*", re.I)
WORD = re.compile(r"[A-Za-z']+")
STOPWORDS = frozenset("""
the a an and or but so to of in on for with is are was were be been being it this
that these those i we you he she they my our your as at by from have has had do
does did will would can could should not no yes also very just about there their
then than if when what which who how well like want wants need needs okay ok um
uh hi hello thanks thank please now really actually maybe sir ma'am
""".split())


def ts(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _effective_text(seg: dict) -> str:
    """Prefer user-edited text over raw ASR output everywhere."""
    return (seg.get("edited_text") or seg.get("text") or "").strip()


def _units(segments: list[dict]) -> list[tuple[float, str]]:
    """Merge segments that were cut mid-sentence, keeping the first start time."""
    units: list[tuple[float, str]] = []
    for seg in segments:
        text = _effective_text(seg)
        if not text:
            continue
        if units and not re.search(r"[.!?।]\s*$", units[-1][1]):
            units[-1] = (units[-1][0], f"{units[-1][1]} {text}")
        else:
            units.append((seg["start_sec"], text))
    return units


def _sentences(units: list[tuple[float, str]]) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    for start, text in units:
        for sentence in SENTENCE_END.split(text):
            sentence = sentence.strip()
            if sentence:
                out.append((start, sentence))
    return out


def _tokens(text: str) -> list[str]:
    return [w.lower() for w in WORD.findall(text)
            if len(w) > 2 and w.lower() not in STOPWORDS]


def _ranked(sentences: list[tuple[float, str]]):
    """Score sentences by word salience. Returns (score, index, start, text)."""
    frequency = Counter()
    for _, sentence in sentences:
        frequency.update(_tokens(sentence))
    if not frequency:
        return []
    weight = dict(frequency.most_common(40))

    seen: set[str] = set()
    ranked = []
    for index, (start, sentence) in enumerate(sentences):
        key = re.sub(r"\W+", "", sentence.lower())
        words = _tokens(sentence)
        if not key or key in seen or not words:
            continue
        seen.add(key)
        score = sum(weight.get(word, 0) for word in words) / len(words) ** 0.5
        ranked.append((score, index, start, sentence))
    ranked.sort(reverse=True)
    return ranked


def _clean(sentence: str) -> str:
    cleaned = LEADING_FILLER.sub("", sentence).strip()
    return (cleaned[:1].upper() + cleaned[1:]) if cleaned else cleaned


def extractive_summary(sentences: list[tuple[float, str]], limit: int = 4) -> str:
    chosen = sorted(_ranked(sentences)[:limit], key=lambda item: item[1])
    return " ".join(_clean(item[3]) for item in chosen).strip()


def heuristic_mom(segments: list[dict], title: str) -> dict:
    sentences = _sentences(_units(segments))
    if not sentences:
        return {"overview": "No speech detected.", "summary": "",
                "discussion_points": [], "decisions": [], "action_items": [],
                "follow_ups": [], "model_used": "heuristic"}

    ranked = _ranked(sentences)
    chosen = sorted(ranked[:4], key=lambda item: item[1])
    summary = " ".join(_clean(item[3]) for item in chosen).strip()
    overview = (_clean(chosen[0][3]) if chosen else sentences[0][1])[:240]

    chosen_text = {item[3] for item in chosen}
    rest = [item for item in ranked if item[3] not in chosen_text][:6]
    rest.sort(key=lambda item: item[1])
    discussion = [{"topic": item[3][:60], "summary": item[3],
                   "timestamp_ref": ts(item[2])} for item in rest]

    decisions, actions = [], []
    seen_text: set[str] = set()
    for start, sentence in sentences:
        key = re.sub(r"\W+", "", sentence.lower())
        if key in seen_text:
            continue
        seen_text.add(key)
        reference = {"evidence_text": sentence, "timestamp_ref": ts(start),
                     "needs_review": True}
        if any(pattern.search(sentence) for pattern in DECISION_RE):
            decisions.append({"decision": sentence, **reference})
        elif any(pattern.search(sentence) for pattern in ACTION_RE):
            actions.append({"task": sentence, "owner": None, "deadline": None, **reference})

    return {
        "overview": overview,
        "summary": summary,
        "discussion_points": discussion,
        "decisions": decisions[:10],
        "action_items": actions[:10],
        "follow_ups": [],
        "model_used": "heuristic",
    }


SYSTEM_PROMPT = (
    "You write meeting minutes from a transcript. Extract ONLY what is explicitly "
    "supported by the transcript. Never invent owners, deadlines, decisions or "
    "speakers. Every decision and action item must include a short verbatim "
    "evidence_text quote and its timestamp_ref. If an owner or deadline is not "
    "stated, return null and set needs_review to true. "
    "Return ONLY JSON with keys: summary (string, 3-5 sentences describing what the "
    "meeting was about and what was concluded), overview (string, one sentence), "
    "discussion_points [{topic,summary,timestamp_ref}], "
    "decisions [{decision,evidence_text,timestamp_ref,needs_review}], "
    "action_items [{task,owner,deadline,evidence_text,timestamp_ref,needs_review}], "
    "follow_ups [string]."
)


def cloud_mom(segments: list[dict], title: str) -> dict:
    import httpx

    transcript = "\n".join(
        f"[{ts(s['start_sec'])}] {s.get('speaker') or 'Speaker'}: {_effective_text(s)}"
        for s in segments if _effective_text(s))
    # shortcut: single request capped at ~24k chars; upgrade to map-reduce
    # chunks when real long meetings (>1h) are transcribed.
    transcript = transcript[:24000]

    response = httpx.post(
        f"{config.LLM_BASE_URL.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {config.LLM_API_KEY}"},
        json={
            "model": config.LLM_MODEL,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Title: {title}\n\nTranscript:\n{transcript}"},
            ],
        },
        timeout=120,
    )
    response.raise_for_status()
    data = json.loads(response.json()["choices"][0]["message"]["content"])
    data["model_used"] = config.LLM_MODEL
    for key in ("discussion_points", "decisions", "action_items", "follow_ups"):
        data.setdefault(key, [])
    if not data.get("summary"):
        data["summary"] = extractive_summary(_sentences(_units(segments)))
    data.setdefault("overview", "")
    return data


def generate_mom(segments: list[dict], title: str) -> dict:
    if config.LLM_PROVIDER == "openai" and config.LLM_API_KEY:
        try:
            return cloud_mom(segments, title)
        except Exception as exc:  # never lose the demo to a provider outage
            logger.warning("Cloud MoM failed (%s); falling back to heuristic", type(exc).__name__)
    return heuristic_mom(segments, title)
