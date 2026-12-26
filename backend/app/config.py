"""VoxNote AI backend configuration.

Reads backend/.env (if present), then environment variables.
No pydantic-settings: a 10-line loader is all a prototype needs.
"""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _load_env() -> None:
    env_file = BACKEND_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env()

DATA_DIR = Path(os.getenv("VOXNOTE_DATA_DIR", BACKEND_DIR / "data"))
DB_PATH = DATA_DIR / "voxnote.db"
AUDIO_DIR = DATA_DIR / "audio"
MODELS_DIR = DATA_DIR / "models"
EXPORT_DIR = DATA_DIR / "exports"

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_raw_origins = os.getenv("ALLOWED_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000")
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in _raw_origins.split(",")
    if origin.strip() and origin.strip() != "*"
]
ASR_MODEL_SIZE = os.getenv("ASR_MODEL_SIZE", "small")
# Model for Hinglish/Hindi auto-detect. Defaults to the fast model; set to
# "large-v3-turbo" (or a local CT2 directory) for accurate Hindi/Hinglish.
ASR_MODEL_HINGLISH = os.getenv("ASR_MODEL_HINGLISH", ASR_MODEL_SIZE)
# hinglish (romanised mix, default) | english | translate
DEFAULT_LANGUAGE = os.getenv("DEFAULT_LANGUAGE", "hinglish")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(200 * 1024 * 1024)))
MIN_AUDIO_SEC = 0.2
QUEUE_MAX = int(os.getenv("ASR_QUEUE_MAX", "10"))

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "heuristic")  # heuristic | openai
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

for folder in (DATA_DIR, AUDIO_DIR, MODELS_DIR, EXPORT_DIR):
    folder.mkdir(parents=True, exist_ok=True)
