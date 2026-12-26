"""End-to-end demo: speak a sample via Windows SAPI, upload, transcribe, MoM, export.

Usage (backend must be running):
    python scripts/demo.py [--url http://127.0.0.1:8000/api/v1]
"""
import argparse
import sys
import time
from pathlib import Path

import httpx

SAMPLE = (
    "Project review meeting. We decided to ship the desktop prototype on Friday. "
    "Shivam will prepare the demo script by Thursday. "
    "We need to test transcription quality for Hindi and English mixed speech."
)

ROOT = Path(__file__).resolve().parents[1]


def make_wav(path: Path) -> Path:
    if path.exists():
        return path
    import win32com.client

    path.parent.mkdir(parents=True, exist_ok=True)
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    stream = win32com.client.Dispatch("SAPI.SpFileStream")
    stream.Open(str(path), 3, False)  # 3 = SSFMCreateForWrite
    voice.AudioOutputStream = stream
    voice.Speak(SAMPLE)
    stream.Close()
    return path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/v1")
    args = parser.parse_args()

    wav = make_wav(ROOT / "data" / "demo" / "sample.wav")
    print(f"sample: {wav} ({wav.stat().st_size / 1024:.0f} KB)")

    with httpx.Client(base_url=args.url, timeout=120) as client:
        print("health:", client.get("/health").json())

        with wav.open("rb") as handle:
            response = client.post("/dictation/transcribe",
                                   files={"file": (wav.name, handle, "audio/wav")})
        response.raise_for_status()
        meeting_id = response.json()["meeting_id"]
        print("queued:", meeting_id)

        started = time.time()
        meeting = None
        while time.time() - started < 600:
            meeting = client.get(f"/meetings/{meeting_id}").json()
            if meeting["status"] in ("completed", "failed"):
                break
            time.sleep(2)
        elapsed = time.time() - started
        if not meeting or meeting["status"] != "completed":
            print("FAILED:", meeting.get("error") if meeting else "no response")
            return 1

        print(f"\ntranscribed in {elapsed:.1f}s, "
              f"{len(meeting['segments'])} segment(s):")
        for segment in meeting["segments"]:
            print(f"  [{segment['start_sec']:6.1f}s] {segment['text']}")

        mom = client.post(f"/meetings/{meeting_id}/mom").json()
        print(f"\nMoM ({mom.get('model_used')}):")
        print("  overview:", (mom.get("overview") or "")[:160])
        for item in mom.get("action_items", []):
            print(f"  action: {item.get('task')} | owner={item.get('owner')} "
                  f"| needs_review={item.get('needs_review')}")

        for fmt in ("md", "docx"):
            response = client.get(f"/meetings/{meeting_id}/export",
                                  params={"format": fmt})
            response.raise_for_status()
            out = ROOT / "data" / "exports" / f"demo.{fmt}"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(response.content)
            print(f"exported: {out} ({len(response.content)} bytes)")

        print("\nhealth after:", client.get("/health").json())
    print("\nDEMO OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
