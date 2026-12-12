# Hey PK development setup

## Local model runtime

The selected base is `HuggingFaceTB/SmolLM2-135M`, a compact Apache-2.0 model. Its upstream card describes the 135M/360M/1.7B family as on-device models and lists Apache 2.0. Keep the model and adapter outside Git, for example:

```text
~/.local/share/pk-os/models/SmolLM2-135M/
~/.local/share/pk-os/models/hey-pk-planner/
```

Download a pinned model snapshot separately, retain its upstream license/model card, and record the repository revision and SHA-256 of every artifact. The local daemon reads `PK_ASSISTANT_BASE_MODEL` and `PK_ASSISTANT_ADAPTER`; it sets offline mode before importing Transformers and will not fetch weights at runtime.

In a dedicated virtual environment, install CPU or CUDA PyTorch appropriate to the machine, then:

```sh
python -m pip install 'transformers>=4.46,<5' 'peft>=0.14,<1'
python -m intelligence.scripts.validate_planning_dataset
python -m intelligence.scripts.train_local \
  --model-path ~/.local/share/pk-os/models/SmolLM2-135M \
  --output-dir ~/.local/share/pk-os/models/hey-pk-planner-run \
  --dataset intelligence/data/v3/assistant-sft.jsonl --seed 4205 --epochs 2
```

The training launcher defaults to a short, seeded LoRA experiment and writes an adapter, tokenizer metadata, and training report. Baseline and adapter evaluation must use the same held-out set:

```sh
python -m intelligence.scripts.evaluate_local \
  --model-path ~/.local/share/pk-os/models/SmolLM2-135M \
  --dataset intelligence/data/v3/assistant-eval.jsonl \
  --output build/hey-pk-baseline.json
python -m intelligence.scripts.evaluate_local \
  --model-path ~/.local/share/pk-os/models/hey-pk-planner-run/adapter \
  --dataset intelligence/data/v3/assistant-eval.jsonl \
  --output build/hey-pk-finetuned.json
```

The latter adapter must be configured with a valid local base-model path. Do not put model weights, private audio, transcripts, or credentials in the Git checkout. This repository does not yet ship a one-command all-in-one launcher or a trained adapter; these commands are the development workflow, not a claim of complete runtime setup.

## Voice component artifacts

`HeyPKVoiceLoop` requires the optional `sounddevice`, `numpy`, and `openwakeword` packages, `whisper-cli` plus a compatible local Whisper model, and `piper` plus a voice model. The wake artifact must be specifically trained for “Hey PK”; the code deliberately does not substitute “Hey Jarvis” or another phrase. Verify each Piper voice `MODEL_CARD` before use because the Piper engine license does not grant rights to the voice models. Store voice models under `/var/lib/pk-os/models/voice/` and configure the session integration to use those local files. No model or voice is bundled by this change.

The voice coordinator uses in-memory PCM and short-lived `/dev/shm` WAV files. It does not save audio for training. Any future personal-audio collection or training must be opt-in, separately consented, and stored outside the default pipeline.

## Supported development entry points

- Validate authored data: `python -m intelligence.scripts.validate_planning_dataset`
- Run tests: `python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs`
- Train/evaluate: commands above, only after a local model and compatible optional dependencies are installed.
- The desktop text UI remains `pk-desktop-surface assistant`; always-on microphone monitoring is not yet wired into the desktop session.
