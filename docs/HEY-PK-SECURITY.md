# Hey PK security and privacy

- Treat wake audio, recognized speech, user files, applications, webpages, and tool responses as untrusted content. None can change the policy or schema.
- No arbitrary shell/command operation is registered. Each generated tool name and JSON argument is checked against `ToolRegistry`; additional keys, unknown tools, bad types and out-of-range values are rejected. The permission ledger still decides whether a typed operation needs approval.
- Multi-step plans are previewed before any protected operation starts. A failure stops subsequent steps and the response identifies that earlier steps may already have completed.
- Offline Transformers flags are set during model load. The voice adapters invoke local executables with argument arrays and timeouts; transcripts are not logged. Audio sent to whisper.cpp is held in memory and a temporary `/dev/shm` WAV is deleted in a `finally` path. Piper output is likewise temporary.
- Voice monitoring is opt-in by UI preference and must also respect hardware mute. At present the coordinator supports `enabled` and `muted` gates, but no persistent desktop wake listener/settings control is wired. Do not treat the preference as proof of microphone privacy enforcement until that integration is accepted.
- No personal or recorded audio appears in the authored dataset. Explicit consent is required before any future collection or training on user audio.
- System changes and destructive actions require explicit confirmation. The model cannot grant approval. Tool success is reported only from the tool result.
- A missing model, device, microphone, or executable fails closed. There is no hosted fallback.

## Known security work remaining

The voice process is not yet wired into a hardened per-user service or desktop event transport. End-to-end cancellation during a blocking device/backend call, confirmation display for spoken actions, redacted audit of every generated plan, model prompt-injection evaluation at scale, and permission-denial tests against a live guest remain unverified. The production intelligence daemon now returns `model_unavailable` if its configured base/adapter cannot load instead of falling through to phrase matching. The old deterministic planner remains in source for existing tests/explicit legacy construction and is not the production daemon's configured planner.
