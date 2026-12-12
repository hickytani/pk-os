# Hey PK local assistant architecture

## Intended runtime path

The session voice path is `SoundDeviceCapture` → a custom Hey PK openWakeWord ONNX model → bounded in-memory utterance capture → whisper.cpp CLI with a local model → the existing `pk-intelligenced` socket → a locally loaded Transformers base plus PEFT adapter → JSON plan validation against the live `ToolRegistry` → `SecurityLedger` confirmation and execution → Piper CLI and local PipeWire playback. Audio capture is mono 16 kHz; wake inference runs locally before utterance capture. Whisper input/output and Piper WAV artifacts use `/dev/shm` and are removed after each call.

## Trust boundaries

- Audio, transcribed requests, model output, and tool output are untrusted.
- Model output must be bare JSON with `plan`, `clarify`, `unsupported`, or `reject` status. The planner caps actions at three and validates each operation and argument against the running tool registry before policy checks.
- No shell tool is registered. Tools receive typed JSON only. `SecurityLedger` gates operations with system-configuration or consequential capabilities.
- Model downloads are not runtime behavior. Model loading sets Hugging Face offline environment flags and requires a local base and adapter directory.
- Voice modules are optional and import external audio/model packages only when initialized. Missing dependencies/artifacts return an error state instead of starting a substitute wake phrase or cloud fallback.

## Current implementation status

Structured model plans and multi-step execution have been added, with confirmation preview before any protected step runs. A hand-authored planning dataset and evaluation metrics are present. `HeyPKVoiceLoop` is a bounded state coordinator with injectable capture, wake, STT, request and TTS adapters. Real adapter classes target sounddevice, openWakeWord, whisper.cpp and Piper.

This does **not** yet constitute a working out-of-box voice product: the custom Hey PK wake ONNX model, local Whisper/Piper model artifacts, runtime package installation in the OS image, desktop listener lifecycle/UI notifications, and a trained adapter are not yet accepted. The production daemon fails closed if its configured trained model is absent; the test/legacy `IntentPlanner` path remains available only when explicitly constructed without a model planner. See the Prompt 5 acceptance report for exact blockers.
