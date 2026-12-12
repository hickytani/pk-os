"""Offline Hey PK audio adapters and bounded wake-to-response coordinator.

Audio remains in process memory except short-lived /dev/shm WAV files required
by whisper.cpp and Piper CLI adapters. No network client or persistent recorder
is provided. The custom Hey PK model is an explicit local artifact; this module
never substitutes a different wake phrase model silently.
"""

from __future__ import annotations

import os
import array
import math
import subprocess
import tempfile
import threading
import time
import wave
from enum import Enum
from pathlib import Path
from typing import Callable, Protocol

from .interfaces import AudioChunk, TranscriptionResult


class VoiceState(str, Enum):
    DISABLED = "disabled"
    WAITING_FOR_WAKE = "waiting_for_wake"
    LISTENING = "listening"
    THINKING = "thinking"
    EXECUTING = "executing"
    SPEAKING = "speaking"
    ERROR = "error"


class Capture(Protocol):
    def start_capture(self) -> None: ...
    def stop_capture(self) -> None: ...
    def read_chunk(self) -> AudioChunk: ...


class WakeDetector(Protocol):
    def process_chunk(self, chunk: AudioChunk) -> bool: ...


class Transcriber(Protocol):
    def transcribe(self, audio: bytes) -> TranscriptionResult: ...


class Speaker(Protocol):
    def speak(self, text: str) -> None: ...


class SoundDeviceCapture:
    """16 kHz mono capture adapter. Importing this class never opens a device."""

    def __init__(self, block_samples: int = 1280, device: int | str | None = None) -> None:
        self.block_samples = block_samples
        self.device = device
        self._stream = None

    def start_capture(self) -> None:
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError("sounddevice is not installed") from exc
        self._stream = sd.RawInputStream(samplerate=16000, blocksize=self.block_samples,
                                         channels=1, dtype="int16", device=self.device)
        self._stream.start()

    def stop_capture(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def read_chunk(self) -> AudioChunk:
        if self._stream is None:
            raise RuntimeError("microphone capture is not active")
        data, overflow = self._stream.read(self.block_samples)
        if overflow:
            raise RuntimeError("microphone input overflow")
        return AudioChunk(bytes(data), sample_rate=16000, channels=1)


class OpenWakeWordDetector:
    """Requires the separately trained/custom Hey PK ONNX wake artifact."""

    def __init__(self, model_path: str | Path, threshold: float = 0.55) -> None:
        self.model_path = Path(model_path)
        if not self.model_path.is_file():
            raise FileNotFoundError(f"Hey PK wake model is missing: {self.model_path}")
        if not 0.0 < threshold <= 1.0:
            raise ValueError("wake threshold must be in (0, 1]")
        try:
            from openwakeword.model import Model
            import numpy as np
        except ImportError as exc:
            raise RuntimeError("openwakeword is not installed") from exc
        self.threshold = threshold
        self.model = Model(wakeword_models=[str(self.model_path)], inference_framework="onnx")

    def process_chunk(self, chunk: AudioChunk) -> bool:
        if chunk.sample_rate != 16000 or chunk.channels != 1 or len(chunk.pcm_data) % 2:
            return False
        samples = np.frombuffer(chunk.pcm_data, dtype=np.int16)
        scores = self.model.predict(samples)
        return any(float(score) >= self.threshold for score in scores.values())


def _temporary_wav(audio: bytes, sample_rate: int) -> Path:
    if not Path("/dev/shm").is_dir():
        raise RuntimeError("/dev/shm is required so voice input is never written to persistent storage")
    fd, name = tempfile.mkstemp(prefix="pk-voice-", suffix=".wav", dir="/dev/shm")
    os.close(fd)
    path = Path(name)
    with wave.open(str(path), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(sample_rate)
        target.writeframes(audio)
    return path


class WhisperCppTranscriber:
    def __init__(self, executable: str, model_path: str | Path, timeout: float = 20.0) -> None:
        self.executable = executable
        self.model_path = Path(model_path)
        self.timeout = timeout

    def transcribe(self, audio: bytes) -> TranscriptionResult:
        if not audio:
            return TranscriptionResult("")
        if not self.model_path.is_file():
            raise FileNotFoundError("offline Whisper model is unavailable")
        path = _temporary_wav(audio, 16000)
        start = time.monotonic()
        try:
            result = subprocess.run([self.executable, "-m", str(self.model_path), "-f", str(path),
                                     "--no-gpu", "--no-prints", "--output-txt"],
                                    capture_output=True, text=True, timeout=self.timeout, check=False)
            if result.returncode:
                raise RuntimeError("offline speech recognition failed")
            text_path = Path(str(path) + ".txt")
            text = text_path.read_text(encoding="utf-8").strip() if text_path.exists() else result.stdout.strip()
            return TranscriptionResult(text, duration_ms=(time.monotonic() - start) * 1000)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("offline speech recognition timed out") from exc
        finally:
            path.unlink(missing_ok=True)
            Path(str(path) + ".txt").unlink(missing_ok=True)


class PiperSpeaker:
    def __init__(self, executable: str, model_path: str | Path, player: str = "pw-play",
                 timeout: float = 20.0) -> None:
        self.executable = executable
        self.model_path = Path(model_path)
        self.player = player
        self.timeout = timeout

    def speak(self, text: str) -> None:
        if not text or len(text) > 1000:
            raise ValueError("speech text is empty or too long")
        if not self.model_path.is_file():
            raise FileNotFoundError("offline Piper voice model is unavailable")
        fd, name = tempfile.mkstemp(prefix="pk-voice-out-", suffix=".wav", dir="/dev/shm")
        os.close(fd)
        path = Path(name)
        try:
            generated = subprocess.run([self.executable, "--model", str(self.model_path), "--output_file", str(path)],
                                       input=text, capture_output=True, text=True, timeout=self.timeout, check=False)
            if generated.returncode:
                raise RuntimeError("offline speech synthesis failed")
            played = subprocess.run([self.player, str(path)], capture_output=True, timeout=self.timeout, check=False)
            if played.returncode:
                raise RuntimeError("local audio playback failed")
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("offline speech output timed out") from exc
        finally:
            path.unlink(missing_ok=True)


class HeyPKVoiceLoop:
    """One bounded synchronous cycle; UI callbacks are supplied by the session."""

    def __init__(self, capture: Capture, wake: WakeDetector, stt: Transcriber,
                 process_request: Callable[[str], str], tts: Speaker,
                 on_state: Callable[[VoiceState, str], None] = lambda *_: None,
                 max_utterance_seconds: float = 12.0, silence_seconds: float = 1.0,
                 energy_threshold: int = 350) -> None:
        if not 1 <= max_utterance_seconds <= 20 or not 0.25 <= silence_seconds <= 3:
            raise ValueError("voice capture limits are outside the safe range")
        self.capture, self.wake, self.stt = capture, wake, stt
        self.process_request, self.tts, self.on_state = process_request, tts, on_state
        self.max_utterance_seconds, self.silence_seconds = max_utterance_seconds, silence_seconds
        self.energy_threshold = energy_threshold
        self.enabled = True
        self.muted = False
        self.cancelled = False

    def set_privacy(self, *, enabled: bool | None = None, muted: bool | None = None) -> None:
        if enabled is not None:
            self.enabled = enabled
        if muted is not None:
            self.muted = muted
        if not self.enabled or self.muted:
            self.cancelled = True
            self.capture.stop_capture()
            self.on_state(VoiceState.DISABLED, "Microphone disabled or muted")

    def dismiss(self) -> None:
        self.cancelled = True
        self.capture.stop_capture()
        self.on_state(VoiceState.DISABLED, "Assistant dismissed")

    def run_forever(self, stop_event: threading.Event) -> None:
        """Resume wake monitoring after each response; errors are bounded/retried."""
        while not stop_event.is_set():
            result = self.run_once()
            if result == "disabled":
                stop_event.wait(0.5)
            elif result in {"error", "empty_transcription"}:
                stop_event.wait(1.0)

    def run_once(self) -> str:
        if not self.enabled or self.muted:
            self.on_state(VoiceState.DISABLED, "Microphone disabled or muted")
            return "disabled"
        self.cancelled = False
        try:
            self.capture.start_capture()
            self.on_state(VoiceState.WAITING_FOR_WAKE, "Listening locally for Hey PK")
            while not self.cancelled:
                chunk = self.capture.read_chunk()
                if self.wake.process_chunk(chunk):
                    break
            if self.cancelled:
                return "cancelled"
            self.on_state(VoiceState.LISTENING, "Wake phrase detected; listening")
            audio, quiet = bytearray(), 0.0
            started = time.monotonic()
            block_seconds = len(chunk.pcm_data) / (2 * chunk.sample_rate)
            while not self.cancelled and time.monotonic() - started < self.max_utterance_seconds:
                chunk = self.capture.read_chunk()
                audio.extend(chunk.pcm_data)
                samples = array.array("h")
                samples.frombytes(chunk.pcm_data)
                rms = math.sqrt(sum(value * value for value in samples) / max(1, len(samples)))
                quiet = quiet + block_seconds if rms < self.energy_threshold else 0.0
                if quiet >= self.silence_seconds and len(audio) / (2 * chunk.sample_rate) >= 0.5:
                    break
            if self.cancelled:
                return "cancelled"
            self.on_state(VoiceState.THINKING, "Transcribing offline")
            transcript = self.stt.transcribe(bytes(audio)).text.strip()
            if not transcript:
                self.on_state(VoiceState.ERROR, "No speech recognized")
                return "empty_transcription"
            self.on_state(VoiceState.THINKING, transcript)
            response = self.process_request(transcript)
            if self.cancelled:
                return "cancelled"
            self.on_state(VoiceState.SPEAKING, response)
            self.tts.speak(response)
            self.on_state(VoiceState.WAITING_FOR_WAKE, "Ready for Hey PK")
            return "complete"
        except Exception as exc:
            self.on_state(VoiceState.ERROR, f"Voice service unavailable: {type(exc).__name__}")
            return "error"
        finally:
            self.capture.stop_capture()
