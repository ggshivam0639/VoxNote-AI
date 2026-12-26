"""SQLite storage: schema, FTS5 (trigram) triggers, and query helpers.

shortcut: single-user, no migrations. Schema is created idempotently on
startup via CREATE TABLE IF NOT EXISTS. Upgrade path: Alembic + PostgreSQL
when accounts/multi-device sync arrive.
"""
import json
import sqlite3
import uuid
from datetime import datetime, timezone

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS meeting(
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'dictation',
  status TEXT NOT NULL DEFAULT 'recording',
  language TEXT,
  consent_ack_at TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  ended_at TEXT
);
CREATE TABLE IF NOT EXISTS recording(
  id TEXT PRIMARY KEY,
  meeting_id TEXT NOT NULL REFERENCES meeting(id) ON DELETE CASCADE,
  channel TEXT NOT NULL DEFAULT 'mic',
  path TEXT NOT NULL,
  duration_sec REAL NOT NULL DEFAULT 0,
  size_bytes INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS segment(
  id TEXT PRIMARY KEY,
  meeting_id TEXT NOT NULL REFERENCES meeting(id) ON DELETE CASCADE,
  start_sec REAL NOT NULL,
  end_sec REAL NOT NULL,
  speaker TEXT,
  text TEXT NOT NULL,
  edited_text TEXT,
  confidence REAL
);
CREATE TABLE IF NOT EXISTS mom(
  meeting_id TEXT PRIMARY KEY REFERENCES meeting(id) ON DELETE CASCADE,
  overview TEXT,
  summary TEXT,
  discussion_json TEXT,
  decisions_json TEXT,
  actions_json TEXT,
  followups_json TEXT,
  model_used TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS dictionary(
  id TEXT PRIMARY KEY,
  term TEXT NOT NULL UNIQUE,
  preferred_form TEXT NOT NULL,
  usage_count INTEGER NOT NULL DEFAULT 0
);
CREATE VIRTUAL TABLE IF NOT EXISTS transcript_fts USING fts5(
  text, meeting_id UNINDEXED, segment_id UNINDEXED, tokenize='trigram'
);
CREATE VIRTUAL TABLE IF NOT EXISTS meeting_fts USING fts5(
  title, meeting_id UNINDEXED
);
CREATE TRIGGER IF NOT EXISTS segment_ai AFTER INSERT ON segment BEGIN
  INSERT INTO transcript_fts(text, meeting_id, segment_id)
  VALUES (COALESCE(new.edited_text, new.text), new.meeting_id, new.id);
END;
CREATE TRIGGER IF NOT EXISTS segment_au AFTER UPDATE OF text, edited_text ON segment BEGIN
  DELETE FROM transcript_fts WHERE segment_id = old.id;
  INSERT INTO transcript_fts(text, meeting_id, segment_id)
  VALUES (COALESCE(new.edited_text, new.text), new.meeting_id, new.id);
END;
CREATE TRIGGER IF NOT EXISTS segment_ad AFTER DELETE ON segment BEGIN
  DELETE FROM transcript_fts WHERE segment_id = old.id;
END;
CREATE TRIGGER IF NOT EXISTS meeting_ai AFTER INSERT ON meeting BEGIN
  INSERT INTO meeting_fts(title, meeting_id) VALUES (new.title, new.id);
END;
CREATE TRIGGER IF NOT EXISTS meeting_au AFTER UPDATE OF title ON meeting BEGIN
  DELETE FROM meeting_fts WHERE meeting_id = old.id;
  INSERT INTO meeting_fts(title, meeting_id) VALUES (new.title, new.id);
END;
CREATE TRIGGER IF NOT EXISTS meeting_ad AFTER DELETE ON meeting BEGIN
  DELETE FROM meeting_fts WHERE meeting_id = old.id;
END;
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        # additive migrations for databases created by an older build
        _ensure_column(conn, "meeting", "language", "language TEXT")
        _ensure_column(conn, "mom", "summary", "summary TEXT")
        _seed_dictionary(conn)


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    existing = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")


# shortcut: starter aliases, auto-seeded once. They feed Whisper's
# initial_prompt and are applied as literal replacements. Replace with
# fuzzy/phonetic matching and UI-managed entries once real data accumulates.
STARTER_DICTIONARY = [
    ("wax node gi", "VoxNote AI"),
    ("wax node", "VoxNote"),
    ("wax note", "VoxNote"),
    ("walks note", "VoxNote"),
    ("voxnotea", "VoxNote AI"),
    ("box note", "VoxNote"),
    ("boxnote", "VoxNote"),
    ("vox note", "VoxNote"),
    ("voxnot", "VoxNote"),
    ("voksanot", "VoxNote"),
    ("voks note", "VoxNote"),
    ("voks not", "VoxNote"),
    ("whisper flow", "Wispr Flow"),
    ("whisperflow", "Wispr Flow"),
    ("wisprflow", "Wispr Flow"),
    ("shibom", "Shivam"),
    ("shiv am", "Shivam"),
    ("sheeva", "Shivam"),
    ("fast api", "FastAPI"),
    ("faster whisper", "Faster-Whisper"),
    ("hinglish", "Hinglish"),
    # Common English words that the Hindi decoder writes phonetically. These
    # are the spellings the romaniser produces, not the Devanagari.
    ("saaund", "sound"),
    ("tekst", "text"),
    ("sammari", "summary"),
    ("taanskript", "transcript"),
    ("laaiv", "live"),
    ("varchvali", "virtually"),
    ("korparet", "incorporated"),
    ("sho", "show"),
    ("ham", "hum"),
]


def _seed_dictionary(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) c FROM dictionary").fetchone()["c"]:
        return
    conn.executemany(
        "INSERT INTO dictionary(id,term,preferred_form) VALUES(?,?,?)",
        [(str(uuid.uuid4()), term, preferred) for term, preferred in STARTER_DICTIONARY],
    )


def _exec(sql: str, params: tuple = ()) -> None:
    with connect() as conn:
        conn.execute(sql, params)


def create_meeting(kind: str, title: str, consent: bool = False,
                   language: str | None = None) -> str:
    mid = str(uuid.uuid4())
    with connect() as conn:
        conn.execute(
            "INSERT INTO meeting(id,title,kind,status,language,consent_ack_at,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (mid, title or "Untitled", kind, "recording", language,
             now() if consent else None, now()),
        )
    return mid


def get_meeting(mid: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM meeting WHERE id=?", (mid,)).fetchone()
        if not row:
            return None
        meeting = dict(row)
        meeting["segments"] = [dict(r) for r in conn.execute(
            "SELECT * FROM segment WHERE meeting_id=? ORDER BY start_sec", (mid,))]
        mom_row = conn.execute("SELECT * FROM mom WHERE meeting_id=?", (mid,)).fetchone()
        meeting["mom"] = _mom_from_row(mom_row) if mom_row else None
    return meeting


def _mom_from_row(row) -> dict:
    return {
        "overview": row["overview"],
        "summary": row["summary"] or "",
        "discussion_points": json.loads(row["discussion_json"] or "[]"),
        "decisions": json.loads(row["decisions_json"] or "[]"),
        "action_items": json.loads(row["actions_json"] or "[]"),
        "follow_ups": json.loads(row["followups_json"] or "[]"),
        "model_used": row["model_used"],
        "created_at": row["created_at"],
    }


def list_meetings(q: str = "", limit: int = 50) -> list[dict]:
    with connect() as conn:
        if q and len(q.strip()) >= 3:
            ids = set()
            for table in ("transcript_fts", "meeting_fts"):
                try:
                    rows = conn.execute(
                        f"SELECT meeting_id FROM {table} WHERE {table} MATCH ?", (q,))
                    ids.update(r["meeting_id"] for r in rows)
                except sqlite3.OperationalError:
                    pass  # malformed FTS query: fall through to LIKE
            if ids:
                marks = ",".join("?" * len(ids))
                rows = conn.execute(
                    f"SELECT * FROM meeting WHERE id IN ({marks}) ORDER BY created_at DESC LIMIT ?",
                    (*ids, limit))
                return [dict(r) for r in rows]
        rows = conn.execute(
            "SELECT * FROM meeting WHERE title LIKE ? ORDER BY created_at DESC LIMIT ?",
            (f"%{q}%", limit))
        return [dict(r) for r in rows]


def set_status(mid: str, status: str, error: str | None = None) -> None:
    ended = now() if status in ("completed", "failed") else None
    with connect() as conn:
        conn.execute(
            "UPDATE meeting SET status=?, error=?, ended_at=COALESCE(?, ended_at) WHERE id=?",
            (status, error, ended, mid))


def rename(mid: str, title: str) -> None:
    _exec("UPDATE meeting SET title=? WHERE id=?", (title, mid))


def set_language(mid: str, language: str) -> None:
    _exec("UPDATE meeting SET language=? WHERE id=?", (language, mid))


def add_recording(mid: str, channel: str, path: str, duration: float, size: int) -> None:
    _exec(
        "INSERT INTO recording(id,meeting_id,channel,path,duration_sec,size_bytes,created_at) VALUES(?,?,?,?,?,?,?)",
        (str(uuid.uuid4()), mid, channel, path, duration, size, now()))


def recordings(mid: str) -> list[dict]:
    with connect() as conn:
        # mic first so its segments win ties when merging
        rows = conn.execute(
            "SELECT * FROM recording WHERE meeting_id=? ORDER BY (channel='mic') DESC, created_at",
            (mid,))
        return [dict(r) for r in rows]


def set_segments(mid: str, segments: list[dict]) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM segment WHERE meeting_id=?", (mid,))
        # transcript changed language/content, so old minutes are stale
        conn.execute("DELETE FROM mom WHERE meeting_id=?", (mid,))
        conn.executemany(
            "INSERT INTO segment(id,meeting_id,start_sec,end_sec,speaker,text,confidence) VALUES(?,?,?,?,?,?,?)",
            [(str(uuid.uuid4()), mid, s["start_sec"], s["end_sec"], s.get("speaker"),
              s["text"], s.get("confidence")) for s in segments])


def edit_segment(seg_id: str, text: str) -> None:
    _exec("UPDATE segment SET edited_text=? WHERE id=?", (text, seg_id))


def save_mom(mid: str, mom: dict) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO mom(meeting_id,overview,summary,discussion_json,"
            "decisions_json,actions_json,followups_json,model_used,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (mid, mom.get("overview", ""), mom.get("summary", ""),
             json.dumps(mom.get("discussion_points", [])),
             json.dumps(mom.get("decisions", [])), json.dumps(mom.get("action_items", [])),
             json.dumps(mom.get("follow_ups", [])), mom.get("model_used", ""), now()))


def delete_meeting(mid: str) -> list[str]:
    with connect() as conn:
        paths = [r["path"] for r in conn.execute(
            "SELECT path FROM recording WHERE meeting_id=?", (mid,))]
        # Cascade deletes do not fire row triggers unless recursive_triggers is
        # on, so clear transcript index entries explicitly.
        conn.execute("DELETE FROM transcript_fts WHERE meeting_id=?", (mid,))
        conn.execute("DELETE FROM meeting WHERE id=?", (mid,))  # cascades + title trigger
    return paths


def dictionary() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM dictionary ORDER BY term")]


def add_dictionary(term: str, preferred_form: str) -> None:
    _exec("INSERT OR REPLACE INTO dictionary(id,term,preferred_form) VALUES(?,?,?)",
          (str(uuid.uuid4()), term, preferred_form))


def delete_dictionary(entry_id: str) -> None:
    _exec("DELETE FROM dictionary WHERE id=?", (entry_id,))


def health() -> dict:
    with connect() as conn:
        conn.execute("SELECT 1").fetchone()
        counts = {t: conn.execute(f"SELECT COUNT(*) c FROM {t}").fetchone()["c"]
                  for t in ("meeting", "segment")}
    return counts
