"""Download the configured Whisper model once, then verify it loads."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from faster_whisper import WhisperModel  # noqa: E402

from app.config import ASR_MODEL_SIZE, MODELS_DIR  # noqa: E402


def main() -> int:
    print(f"loading '{ASR_MODEL_SIZE}' into {MODELS_DIR} (first run downloads)…")
    WhisperModel(ASR_MODEL_SIZE, device="cpu", compute_type="int8",
                 download_root=str(MODELS_DIR))
    print("model ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
