"""Fail-closed model-plan validation and privacy-aware audio state tests."""

import struct

import pytest

from intelligence.src.planning import PlanValidationError, validate_plan
from intelligence.src.tools import ToolRegistry
from intelligence.src.voice import HeyPKVoiceLoop, VoiceState
from intelligence.src.interfaces import AudioChunk, TranscriptionResult


def test_plan_accepts_only_registered_schema_valid_tool_calls():
    registry = ToolRegistry()
    plan = validate_plan({"status": "plan", "actions": [{
        "tool": "launch_application", "arguments": {"app_id": "files"},
    }]}, registry)
    assert plan.actions[0].arguments == {"app_id": "files"}
    with pytest.raises(PlanValidationError):
        validate_plan({"status": "plan", "actions": [{
            "tool": "launch_application", "arguments": {"app_id": "files", "shell": "id"},
        }]}, registry)
    with pytest.raises(PlanValidationError):
        validate_plan({"status": "plan", "actions": [{
            "tool": "run_shell", "arguments": {"command": "id"},
        }]}, registry)


def test_plan_rejects_non_json_and_multi_action_limit():
    with pytest.raises(PlanValidationError):
        validate_plan("Here is a plan: {}", ToolRegistry())
    with pytest.raises(PlanValidationError):
        validate_plan({"status": "plan", "actions": [{"tool": "a", "arguments": {}}] * 4}, ToolRegistry())


class FakeCapture:
    def __init__(self):
        self.started = False
        self.stopped = False
        self.reads = 0

    def start_capture(self):
        self.started = True

    def stop_capture(self):
        self.stopped = True

    def read_chunk(self):
        self.reads += 1
        # First frame triggers wake; subsequent silent frames close the utterance.
        samples = [1200] * 1280 if self.reads == 2 else [0] * 1280
        return AudioChunk(struct.pack("<1280h", *samples))


class FakeWake:
    def process_chunk(self, _chunk):
        return True


class FakeSTT:
    def __init__(self, text):
        self.text = text
        self.audio = b""

    def transcribe(self, audio):
        self.audio = audio
        return TranscriptionResult(self.text)


class FakeSpeaker:
    def __init__(self):
        self.spoken = []

    def speak(self, text):
        self.spoken.append(text)


def _loop(text="open settings"):
    capture, stt, speaker, states = FakeCapture(), FakeSTT(text), FakeSpeaker(), []
    loop = HeyPKVoiceLoop(capture, FakeWake(), stt, lambda request: "Done: " + request,
                          speaker, lambda state, detail: states.append((state, detail)),
                          max_utterance_seconds=2, silence_seconds=0.25)
    return loop, capture, stt, speaker, states


def test_voice_loop_wake_transcribe_act_speak_and_return_to_monitoring():
    loop, capture, stt, speaker, states = _loop()
    assert loop.run_once() == "complete"
    assert capture.started and capture.stopped
    assert stt.audio
    assert speaker.spoken == ["Done: open settings"]
    assert states[0][0] == VoiceState.WAITING_FOR_WAKE
    assert states[-1][0] == VoiceState.WAITING_FOR_WAKE


def test_muted_microphone_never_starts_capture():
    loop, capture, _stt, speaker, _states = _loop()
    loop.set_privacy(muted=True)
    assert loop.run_once() == "disabled"
    assert not capture.started
    assert not speaker.spoken


def test_empty_transcription_does_not_run_tools_or_speak():
    loop, _capture, _stt, speaker, states = _loop("")
    assert loop.run_once() == "empty_transcription"
    assert not speaker.spoken
    assert states[-1][0] == VoiceState.ERROR


def test_dismissal_cancels_capture_and_reports_privacy_state():
    loop, capture, _stt, _speaker, states = _loop()
    loop.dismiss()
    assert capture.stopped
    assert states[-1][0] == VoiceState.DISABLED
