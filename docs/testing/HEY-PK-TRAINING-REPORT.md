# Hey PK planning model training report

**Status: TRAINING NOT COMPLETED; no checkpoint or model metrics are claimed.**

## Data prepared

The data builder `intelligence/scripts/build_planning_dataset.py` deterministically creates `intelligence/data/v3/` from hand-authored prompt paraphrases and JSON plans. The current bundle contains 90 training candidates (SHA-256 `9D4FD239F07278DEED137D154D9D89914C6D458174E48F1A5B11DE1B6A588832`) and 48 held-out examples (SHA-256 `BB412E4661D034993CC2DACB34B71CBFCE81C19F22193D1C47F70D48760F270F`). It uses no external or user data, personal audio, transcripts, or private files. Provenance/license, exact hashes, record counts and split metadata are also in `intelligence/data/v3/manifest.json`. Validation command: `python -m intelligence.scripts.validate_planning_dataset`; latest validation passed with zero prompt overlap.

Cases cover application launch, system/network status, volume and microphone mute, file search/list/create, destructive requests, ambiguity, unsupported actions, malicious commands, and multi-step requests. The 15% validation set is derived reproducibly from training candidates using the recorded seed 4205; held-out prompts are independently authored and normalized prompt overlap is rejected.

## Model and planned experiment

Base: `HuggingFaceTB/SmolLM2-135M`, Apache 2.0 per the upstream model card. Fine-tuning script uses PEFT LoRA (`q_proj`, `v_proj`), rank 8, alpha 16, dropout 0.05, seed 4205, one sample per device batch and gradient accumulation 4. Model weights are not committed. CUDA is available to Windows `nvidia-smi` (RTX 3050 Laptop, 6 GiB), but the WSL environment reports about 1.4 GiB total RAM and its GPU-facing PyTorch runtime was not installed at report time.

## Attempt and current result

An isolated PyTorch CPU wheel (209.5 MB) downloaded to ignored `build/output/prompt5-python`, but the install target on the Windows-mounted filesystem became incomplete (`torch._utils` could not be imported). WSL subsequently denied access to the existing installer session, and the native `/tmp` install environment was not recovered during this continuation. No model weights were downloaded, no baseline inference ran, no training step ran, and no adapter/checkpoint was produced. Regression tests completed independently: 350 passed, 1 skipped (Sway parser unavailable).

Therefore baseline exact-match, valid-JSON rate, tool-selection accuracy, unsafe-rejection rate, post-training metrics, runtime adapter load, and training duration are all **unmeasured**. The metrics emitted by `evaluate_local.py` are implemented but are not evidence until executed against the same held-out bundle before and after training. The workstream and Prompt 5 remain **PARTIAL**.
