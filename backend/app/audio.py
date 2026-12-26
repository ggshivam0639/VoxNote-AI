"""Audio validation via PyAV.

shortcut: no separate VAD/normalizer module. faster-whisper decodes any
PyAV-supported file and resamples to 16 kHz mono internally, and its built-in
`vad_filter=True` (Silero) already skips silence. Add a real streaming VAD
module only when live WebSocket partials are built.
"""
import av

from .config import MAX_UPLOAD_BYTES, MIN_AUDIO_SEC


class InvalidAudio(Exception):
    pass


def probe(path: str) -> float:
    """Return duration in seconds, or raise InvalidAudio."""
    try:
        with av.open(path) as container:
            if not container.streams.audio:
                raise InvalidAudio("no audio stream")
            duration = 0.0
            if container.duration:
                duration = float(container.duration) / av.time_base
            else:
                for frame in container.decode(audio=0):
                    duration += frame.samples / frame.sample_rate
                    break
    except InvalidAudio:
        raise
    except Exception as exc:  # corrupted/unsupported container
        raise InvalidAudio(f"cannot decode audio: {exc}") from exc

    if duration < MIN_AUDIO_SEC:
        raise InvalidAudio(f"audio too short ({duration:.2f}s)")
    return duration


def check_size(size: int) -> None:
    if size <= 0:
        raise InvalidAudio("empty file")
    if size > MAX_UPLOAD_BYTES:
        raise InvalidAudio("file exceeds upload limit")
