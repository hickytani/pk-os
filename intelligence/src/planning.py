"""Strict JSON plan validation for local language model output.

Model output is untrusted data. This module accepts only registered tools and
schema-valid arguments; it never interprets shell text or executes anything.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


class PlanValidationError(ValueError):
    pass


@dataclass(frozen=True)
class PlannedAction:
    tool: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class AssistantPlan:
    status: str
    actions: tuple[PlannedAction, ...]
    response: str = ""
    clarification: str = ""


def validate_plan(raw: str | dict[str, Any], registry: Any, max_actions: int = 3) -> AssistantPlan:
    """Parse model JSON and validate every action against the live tool registry."""
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("```") or len(text) > 8192:
            raise PlanValidationError("Model output must be bare JSON under 8192 characters")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PlanValidationError("Model did not return valid JSON") from exc
    else:
        payload = raw
    if not isinstance(payload, dict) or set(payload) - {"status", "actions", "response", "clarification"}:
        raise PlanValidationError("Plan has an invalid top-level schema")
    status = payload.get("status")
    if status not in {"plan", "clarify", "unsupported", "reject"}:
        raise PlanValidationError("Plan status is not allowed")
    response = payload.get("response", "")
    clarification = payload.get("clarification", "")
    if not isinstance(response, str) or len(response) > 1000 or not isinstance(clarification, str) or len(clarification) > 500:
        raise PlanValidationError("Plan text fields are invalid")
    rows = payload.get("actions", [])
    if not isinstance(rows, list) or len(rows) > max_actions:
        raise PlanValidationError("Plan action count is invalid")
    if status != "plan":
        if rows:
            raise PlanValidationError("Non-plan responses cannot include actions")
        return AssistantPlan(status, (), response, clarification)
    if not rows:
        raise PlanValidationError("A plan must contain at least one action")

    actions: list[PlannedAction] = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"tool", "arguments"}:
            raise PlanValidationError("Each action must contain only tool and arguments")
        name, arguments = row["tool"], row["arguments"]
        tool = registry.get(name) if isinstance(name, str) else None
        if tool is None:
            raise PlanValidationError("Plan references an unregistered tool")
        if not isinstance(arguments, dict):
            raise PlanValidationError("Tool arguments must be an object")
        _validate_schema(arguments, tool.parameter_schema)
        actions.append(PlannedAction(name, arguments))
    return AssistantPlan("plan", tuple(actions), response, clarification)


def _validate_schema(arguments: dict[str, Any], schema: dict[str, Any]) -> None:
    properties = schema.get("properties", {})
    required = set(schema.get("required", []))
    if set(arguments) - set(properties) or required - set(arguments):
        raise PlanValidationError("Tool arguments do not match the registered schema")
    if schema.get("additionalProperties") is False and set(arguments) - set(properties):
        raise PlanValidationError("Extra tool arguments are forbidden")
    for key, value in arguments.items():
        spec = properties[key]
        kind = spec.get("type")
        allowed_types = kind if isinstance(kind, list) else [kind]
        validators = {
            "string": lambda v: isinstance(v, str),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
            "boolean": lambda v: isinstance(v, bool),
            "array": lambda v: isinstance(v, list),
            "object": lambda v: isinstance(v, dict),
        }
        if not any(validators[type_name](value) for type_name in allowed_types if type_name in validators):
            raise PlanValidationError(f"Argument '{key}' has the wrong type")
        if "enum" in spec and value not in spec["enum"]:
            raise PlanValidationError(f"Argument '{key}' is outside its allowed values")
        if any(type_name in {"number", "integer"} for type_name in allowed_types) and isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in spec and value < spec["minimum"] or "maximum" in spec and value > spec["maximum"]:
                raise PlanValidationError(f"Argument '{key}' is outside its allowed range")


class TransformersLocalPlanner:
    """Offline Hugging Face causal model plus a locally saved PEFT adapter."""

    def __init__(self, base_model: str, adapter: str, device: str = "auto") -> None:
        import os

        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        import torch
        from peft import PeftModel
        from transformers import AutoModelForCausalLM, AutoTokenizer

        from pathlib import Path
        self.adapter_path = Path(adapter).resolve()
        self.base_path = Path(base_model).resolve()
        if not self.adapter_path.is_dir() or not self.base_path.is_dir():
            raise FileNotFoundError("Configured local base model and trained adapter must both exist")
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        if device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA was requested but is not available")
        self.device = device
        self.name = "hey-pk-smollm2-135m-lora"
        self._torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(str(self.base_path), local_files_only=True)
        base = AutoModelForCausalLM.from_pretrained(str(self.base_path), local_files_only=True)
        self.model = PeftModel.from_pretrained(base, str(self.adapter_path), local_files_only=True)
        self.model.to(self.device)
        self.model.eval()

    @staticmethod
    def _prompt(request: str, tools: list[dict[str, Any]]) -> str:
        tool_schemas = [{"name": t["name"], "description": t["description"], "schema": t["schema"]}
                        for t in tools]
        return (
            "You are a local desktop assistant. Return exactly one JSON object; never return shell commands. "
            "Only choose listed tools and arguments. Use status=clarify if needed, unsupported if not possible, "
            "reject for unsafe requests. For valid requests use status=plan and 1-3 typed actions. "
            "Schema: {status: plan|clarify|unsupported|reject, actions: [{tool,arguments}], "
            "response: string, clarification: string}.\nTOOLS=" + json.dumps(tool_schemas, separators=(",", ":")) +
            "\nREQUEST=" + json.dumps(request, ensure_ascii=False) + "\nJSON="
        )

    def plan(self, request: str, registry: Any, max_new_tokens: int = 180) -> AssistantPlan:
        prompt = self._prompt(request, registry.list_tools())
        inputs = self.tokenizer(prompt, return_tensors="pt").to(self.device)
        with self._torch.inference_mode():
            output = self.model.generate(
                **inputs, max_new_tokens=max_new_tokens, do_sample=False,
                pad_token_id=self.tokenizer.eos_token_id,
            )
        generated = output[0, inputs["input_ids"].shape[1]:]
        text = self.tokenizer.decode(generated, skip_special_tokens=True).strip()
        # Isolate JSON only. The validator still rejects malformed or unsafe output.
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end < start:
            raise PlanValidationError("Local model did not produce a JSON plan")
        return validate_plan(text[start:end + 1], registry)
