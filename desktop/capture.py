"""Microphone and Windows loopback recording to WAV.

Records at the device's native rate; faster-whisper resamples internally, so
no resampling code is needed here.

shortcut: one stream per source, written as separate files. No interleaving
and no clock-sync padding. Upgrade to a shared-clock mixer only if frame-level
alignment is needed.
"""
import threading
import wave

try:
    import pyaudiowpatch as pyaudio
except ImportError:  # mic-only fallback
    import pyaudio


def has_loopback() -> bool:
    try:
        pa = pyaudio.PyAudio()
        try:
            pa.get_default_wasapi_loopback()
            return True
        finally:
            pa.terminate()
    except Exception:
        return False


class Recorder:
    def __init__(self, channel: str, path: str):
        self.channel = channel
        self.path = path
        self.error: str | None = None
        self.rate = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pa = None
        self._stream = None
        self._wav = None

    @property
    def active(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        pa = pyaudio.PyAudio()
        if self.channel == "system":
            info = pa.get_default_wasapi_loopback()
            rate = int(info["defaultSampleRate"])
            channels = max(1, int(info["maxInputChannels"]))
            stream = pa.open(format=pyaudio.paInt16, channels=channels, rate=rate,
                             input=True, input_device_index=info["index"],
                             frames_per_buffer=1024)
        else:
            info = pa.get_default_input_device_info()
            rate = int(info["defaultSampleRate"])
            channels = 1
            stream = pa.open(format=pyaudio.paInt16, channels=channels, rate=rate,
                             input=True, frames_per_buffer=1024)

        self._pa, self._stream = pa, stream
        self.rate = rate
        self._wav = wave.open(self.path, "wb")
        self._wav.setnchannels(channels)
        self._wav.setsampwidth(2)
        self._wav.setframerate(rate)

        def pump() -> None:
            while not self._stop.is_set():
                try:
                    data = stream.read(1024, exception_on_overflow=False)
                except Exception as exc:
                    self.error = str(exc)
                    break
                self._wav.writeframes(data)

        self._thread = threading.Thread(target=pump, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        try:
            self._stream.stop_stream()
            self._stream.close()
        except Exception:
            pass
        try:
            self._wav.close()
            self._pa.terminate()
        except Exception:
            pass
        self._thread = None
