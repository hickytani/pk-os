# Prompt 5 — Hey PK acceptance

**Decision: PARTIAL.** Prompt 5 is not complete. This continuation adds strict model-plan validation, a fail-closed configured local model path in `pk-intelligenced`, up to three typed actions, confirmation preview for multi-step protected plans, an authored planning dataset, structured evaluation metrics, and optional offline audio adapters with bounded privacy-aware state handling.

| Acceptance | State | Evidence |
|---|---|---|
| Local model interprets natural language and emits typed plans | **Source implemented; model unavailable** | `intelligence/src/planning.py`; planner rejects invalid tools/schema and runtime requires local base plus trained PEFT adapter. Daemon returns unavailable if artifacts/dependencies are missing. |
| Typed, permission-controlled multi-step tool path | **Source implemented; unit coverage added; broader tool matrix partial** | `intelligence/src/orchestration.py`, `planning.py`, and existing `ToolRegistry`/`SecurityLedger`; tests cover plan shape, allowlist, types and multi-step preview path where added. Backend reality is limited by existing tools. |
| Planning dataset with provenance and held-out split | **Implemented/source validated** | `intelligence/data/v3/`, deterministic generator and validator. 90 training records, 48 independent held-out records; no personal audio/user data. |
| Actual baseline/fine-tuning/checkpoint/after-evaluation | **Blocked; not done** | See `HEY-PK-TRAINING-REPORT.md`. PyTorch wheel download timed out then remained in progress; no checkpoint or fabricated metrics. |
| Offline wake detection, STT, TTS adapters | **Source adapters implemented; artifacts/dependencies uninstalled** | `intelligence/src/voice.py`: sounddevice capture, explicit Hey PK ONNX model, whisper.cpp and Piper subprocess adapters; temporary audio only in `/dev/shm`. |
| Always-on local listener and wake-triggered native UI | **Not integrated** | No user-session service, desktop event transport, or wake-triggered assistant surface. Current desktop is still text-entry assistant. |
| Native apps and real safe tools | **Partial** | Existing launch/status/list tools are reused. Volume tool currently reports unavailable without a verified backend; file search/create/close-application expansion and actual end-to-end runtime actions remain. |
| Physical microphone/audio verification | **Not tested** | No microphone capture was started in this task; no QEMU voice device or prerecorded fixture was used. |
| Regression | **350 passed, 1 skipped** | `python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs`; skipped because Sway parser is not installed on this host. `git diff --check` is clean. |

## Reproducibility and privacy

Use the documented dataset validator and seeded LoRA command in `docs/HEY-PK-SETUP.md`. Base model and adapter must remain outside Git, offline at runtime, and accompanied by exact upstream revision/checksum and license/model-card files. Voice models each have separate license terms. The default voice pipeline does not save recordings, and no user recordings are permitted in training without explicit consent.

Prompt 5 completion still requires a real trained checkpoint and comparable baseline/held-out metrics, adapter-backed inference evidence, a custom “Hey PK” wake model, installed offline STT/TTS artifacts, native session lifecycle/UI integration, actual safe backend tools, and a bounded end-to-end guest run. No physical microphone or GPU model-training success is claimed. No guest or desktop interaction was performed for this continuation.
