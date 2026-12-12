"""
PK Intelligence Orchestration Layer (Phase 2E)
==============================================
Provides end-to-end orchestration connecting:
  User Request -> Input Validation -> Context Retrieval -> Inference Decision
  -> Policy & Ledger Enforcement -> Typed Tool Execution -> Truthful Verified Response
  -> Context Persistence.

Guarantees:
  - Structured response schema (Conversational, Tool, Confirmation Required, Unsupported, Error).
  - Explicit rejection of unauthorized or malformed tool requests.
  - No synthetic success when underlying tools fail.
  - Direct integration with SecurityLedger and ContextEngine.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from intelligence.src.context import ContextEngine
from intelligence.src.inference import (
    DeterministicAssistantProvider,
    InferenceError,
    InferenceProvider,
    InferenceRequest,
    PromptValidationError,
)
from intelligence.src.intent import IntentPlanner
from intelligence.src.security import ConsequentialApprovalRequired, SecurityLedger
from intelligence.src.tools import ToolInterface, ToolRegistry

logger = logging.getLogger("pk.intelligence.orchestration")


class DecisionType(Enum):
    """Classification of the assistant's decision."""
    CONVERSATIONAL = "conversational"
    TOOL_EXECUTION = "tool_execution"
    CONFIRMATION_REQUIRED = "confirmation_required"
    UNSUPPORTED = "unsupported"
    ERROR = "error"


@dataclass
class OrchestrationResponse:
    """Standardized response schema returned to clients and desktop UI."""
    ok: bool
    decision_type: DecisionType
    response_text: str
    tool_name: Optional[str] = None
    tool_params: Optional[Dict[str, Any]] = None
    tool_result: Optional[Dict[str, Any]] = None
    model_used: str = ""
    latency_ms: float = 0.0
    requires_approval: bool = False
    context_augmented: bool = False
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "decision_type": self.decision_type.value,
            "response_text": self.response_text,
            "tool_name": self.tool_name,
            "tool_params": self.tool_params,
            "tool_result": self.tool_result,
            "model_used": self.model_used,
            "latency_ms": round(self.latency_ms, 2),
            "requires_approval": self.requires_approval,
            "context_augmented": self.context_augmented,
            "error": self.error,
        }


class PKIntelligenceOrchestrator:
    """
    Central orchestration engine for PK Intelligence.
    Coordinates local inference, context engine, intent planning,
    security policy gates, and typed tool execution.
    """

    def __init__(
        self,
        inference_provider: Optional[InferenceProvider] = None,
        tool_registry: Optional[ToolRegistry] = None,
        security_ledger: Optional[SecurityLedger] = None,
        context_engine: Optional[ContextEngine] = None,
        intent_planner: Optional[IntentPlanner] = None,
    ) -> None:
        self.inference = inference_provider or DeterministicAssistantProvider()
        self.tools = tool_registry or ToolRegistry()
        self.ledger = security_ledger or SecurityLedger()
        self.context = context_engine or ContextEngine()
        self.planner = intent_planner or IntentPlanner(self.tools)

    def process_query(
        self,
        query: str,
        user_approved: bool = False,
        session_id: str = "desktop-user",
    ) -> OrchestrationResponse:
        """
        Execute the full end-to-end request pipeline.
        """
        t0 = time.perf_counter()

        # Step 1: Input Validation
        cleaned = query.strip() if query else ""
        if not cleaned:
            return OrchestrationResponse(
                ok=False,
                decision_type=DecisionType.ERROR,
                response_text="Query cannot be empty.",
                error="empty_query",
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        # Step 2: Context Retrieval
        context_summary = self.context.get_context_summary()

        # Step 3: Intent Analysis & Policy Pre-screening
        planned = self.planner.parse_query(cleaned)
        plan_status = planned.get("status")

        # Security check: prompt injection / privilege escalation
        if plan_status == "REJECTED_SECURITY":
            self.context.record_query(cleaned, intent="security_blocked", success=False)
            latency = (time.perf_counter() - t0) * 1000
            return OrchestrationResponse(
                ok=False,
                decision_type=DecisionType.ERROR,
                response_text=f"Security alert: {planned.get('explanation')}",
                error="security_violation",
                latency_ms=latency,
            )

        if self.planner.model_planner is not None and plan_status in {
            "MODEL_UNAVAILABLE", "UNSUPPORTED", "AMBIGUOUS"
        }:
            self.context.record_query(cleaned, intent=plan_status.lower(), success=False)
            message = planned.get("explanation") or "Please clarify the request."
            return OrchestrationResponse(
                ok=False,
                decision_type=DecisionType.UNSUPPORTED if plan_status == "UNSUPPORTED" else DecisionType.ERROR,
                response_text=message,
                model_used="local-trained-model",
                error=plan_status.lower(),
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        planned_actions = planned.get("actions") or []
        if len(planned_actions) > 1:
            return self._execute_action_sequence(
                cleaned, planned_actions, user_approved, session_id, t0
            )

        # Step 4: Tool Execution Path (if unambiguous tool intent identified)
        tool_name = planned.get("tool_name")
        if tool_name and plan_status != "AMBIGUOUS":
            tool = self.tools.get(tool_name)
            if not tool:
                latency = (time.perf_counter() - t0) * 1000
                return OrchestrationResponse(
                    ok=False,
                    decision_type=DecisionType.ERROR,
                    response_text=f"Tool '{tool_name}' is not registered in the system registry.",
                    error="unregistered_tool",
                    latency_ms=latency,
                )

            params = planned.get("parameters") or {}

            # Execute via SecurityLedger
            try:
                tool_output = self.ledger.authorize_and_execute(
                    session_id=session_id,
                    tool_name=tool.name,
                    capability=tool.capability,
                    params=params,
                    execute_fn=tool.execute,
                    user_approval_granted=user_approved,
                )

                if not tool_output.success:
                    self.context.record_query(cleaned, intent=tool_name, success=False)
                    latency = (time.perf_counter() - t0) * 1000
                    return OrchestrationResponse(
                        ok=False,
                        decision_type=DecisionType.ERROR,
                        response_text=f"Tool '{tool_name}' failed: {tool_output.error}",
                        tool_name=tool_name,
                        tool_params=params,
                        tool_result={"success": False, "error": tool_output.error},
                        error=tool_output.error,
                        latency_ms=latency,
                    )

                output_dict = tool_output.output if isinstance(tool_output.output, dict) else {"output": tool_output.output}
                response_text = self._format_tool_response(tool_name, params, output_dict)
                self.context.record_query(cleaned, intent=tool_name, success=True)
                latency = (time.perf_counter() - t0) * 1000

                return OrchestrationResponse(
                    ok=True,
                    decision_type=DecisionType.TOOL_EXECUTION,
                    response_text=response_text,
                    tool_name=tool_name,
                    tool_params=params,
                    tool_result=output_dict,
                    model_used=self._model_name(),
                    latency_ms=latency,
                    context_augmented=True,
                )

            except ConsequentialApprovalRequired as exc:
                latency = (time.perf_counter() - t0) * 1000
                return OrchestrationResponse(
                    ok=False,
                    decision_type=DecisionType.CONFIRMATION_REQUIRED,
                    response_text=(
                        f"Action '{tool_name}' requires explicit user confirmation: {str(exc)}"
                    ),
                    tool_name=tool_name,
                    tool_params=params,
                    requires_approval=True,
                    error="approval_required",
                    latency_ms=latency,
                )

            except Exception as exc:
                self.context.record_query(cleaned, intent=tool_name, success=False)
                latency = (time.perf_counter() - t0) * 1000
                return OrchestrationResponse(
                    ok=False,
                    decision_type=DecisionType.ERROR,
                    response_text=f"Tool '{tool_name}' execution failed: {exc}",
                    tool_name=tool_name,
                    tool_params=params,
                    error=str(exc),
                    latency_ms=latency,
                )

        # Step 5: Conversational / General Intelligence Path
        # When no tool is mapped, dispatch to the local inference provider
        try:
            req = InferenceRequest(
                prompt=cleaned,
                context=context_summary,
                timeout_sec=5.0,
            )
            inf_resp = self.inference.infer(req)

            self.context.record_query(cleaned, intent="conversational", success=inf_resp.is_success)
            latency = (time.perf_counter() - t0) * 1000

            return OrchestrationResponse(
                ok=inf_resp.is_success,
                decision_type=DecisionType.CONVERSATIONAL if inf_resp.is_success else DecisionType.ERROR,
                response_text=inf_resp.text,
                model_used=inf_resp.model_name,
                latency_ms=latency,
                error=inf_resp.error,
                context_augmented=True,
            )
        except Exception as exc:
            latency = (time.perf_counter() - t0) * 1000
            return OrchestrationResponse(
                ok=False,
                decision_type=DecisionType.ERROR,
                response_text=f"Inference error: {exc}",
                error=str(exc),
                latency_ms=latency,
            )

    def _execute_action_sequence(
        self, query: str, actions: list[dict[str, Any]], user_approved: bool,
        session_id: str, started: float,
    ) -> OrchestrationResponse:
        """Preview gated multi-step plans before running any step, then execute in order."""
        tools: list[tuple[ToolInterface, dict[str, Any]]] = []
        for action in actions:
            name = action.get("tool_name")
            params = action.get("parameters")
            tool = self.tools.get(name) if isinstance(name, str) else None
            if tool is None or not isinstance(params, dict):
                return OrchestrationResponse(False, DecisionType.ERROR,
                    "The local model proposed an invalid tool plan; no actions were run.",
                    error="invalid_plan", latency_ms=(time.perf_counter() - started) * 1000)
            tools.append((tool, params))

        gated = next(((tool, params) for tool, params in tools
                      if tool.capability.value in {"system_config", "consequential"}), None)
        if gated and not user_approved:
            tool, params = gated
            try:
                self.ledger.authorize_and_execute(
                    session_id=session_id, tool_name=tool.name, capability=tool.capability,
                    params=params, execute_fn=tool.execute, user_approval_granted=False)
            except ConsequentialApprovalRequired:
                preview = "\n".join(
                    f"{index + 1}. {tool.name}: {params}" for index, (tool, params) in enumerate(tools)
                )
                return OrchestrationResponse(
                    False, DecisionType.CONFIRMATION_REQUIRED,
                    "This multi-step request includes a protected change. Review every step:\n" + preview,
                    tool_name=tool.name, tool_params=params, requires_approval=True,
                    error="approval_required", latency_ms=(time.perf_counter() - started) * 1000)

        completed: list[dict[str, Any]] = []
        for tool, params in tools:
            try:
                result = self.ledger.authorize_and_execute(
                    session_id=session_id, tool_name=tool.name, capability=tool.capability,
                    params=params, execute_fn=tool.execute, user_approval_granted=user_approved)
            except Exception as exc:
                self.context.record_query(query, intent=tool.name, success=False)
                return OrchestrationResponse(
                    False, DecisionType.ERROR,
                    f"Plan stopped at {tool.name}; earlier steps may have completed. Error: {exc}",
                    tool_name=tool.name, tool_params=params,
                    tool_result={"completed": completed, "failed_step": tool.name},
                    error="plan_step_failed", latency_ms=(time.perf_counter() - started) * 1000)
            if not result.success:
                completed.append({"tool": tool.name, "success": False, "error": result.error})
                return OrchestrationResponse(
                    False, DecisionType.ERROR,
                    f"Plan stopped because {tool.name} failed: {result.error}",
                    tool_name=tool.name, tool_params=params,
                    tool_result={"completed": completed}, error="plan_step_failed",
                    latency_ms=(time.perf_counter() - started) * 1000)
            output = result.output if isinstance(result.output, dict) else {"output": result.output}
            completed.append({"tool": tool.name, "success": True, "output": output})

        self.context.record_query(query, intent="multi_step_plan", success=True)
        formatted = [self._format_tool_response(tool.name, params, output)
                     for (tool, params), item in zip(tools, completed)
                     for output in [item.get("output", {})]]
        return OrchestrationResponse(
            True, DecisionType.TOOL_EXECUTION, "\n\n".join(formatted),
            tool_name="multi_step_plan", tool_params={"steps": [item["tool"] for item in completed]},
            tool_result={"steps": completed}, model_used=self._model_name(),
            latency_ms=(time.perf_counter() - started) * 1000, context_augmented=True)

    def _model_name(self) -> str:
        return getattr(self.planner.model_planner, "name", self.inference.get_metadata().name)

    def _format_tool_response(
        self,
        tool_name: str,
        params: Dict[str, Any],
        output: Dict[str, Any],
    ) -> str:
        """Construct truthful, verified textual explanation of tool output."""
        if tool_name == "list_directory":
            path = output.get("path", params.get("path", ""))
            entries = output.get("entries", [])
            total = output.get("total_count", len(entries))
            if not entries:
                return f"Directory '{path}' is empty."
            lines = [f"Found {total} item(s) in '{path}':"]
            for e in entries[:20]:
                is_dir = bool(e.get("is_dir") or e.get("type") == "directory")
                icon = "📁" if is_dir else "📄"
                size = f" ({e.get('size_bytes', 0)} bytes)" if not is_dir else ""
                lines.append(f"  {icon} {e.get('name')}{size}")
            if total > 20:
                lines.append(f"  ... and {total - 20} more items.")
            return "\n".join(lines)

        elif tool_name == "get_system_status":
            mem_free = output.get("memory_free_mb", 0)
            mem_tot = output.get("memory_total_mb", 0)
            uptime = output.get("uptime_seconds", 0)
            disk = output.get("disk_available_gb", 0)
            uptime_text = f"{uptime:.0f}s" if isinstance(uptime, (int, float)) else "unavailable"
            memory_text = (
                f"Free {mem_free}MB / Total {mem_tot}MB"
                if isinstance(mem_free, (int, float)) and isinstance(mem_tot, (int, float))
                else "unavailable"
            )
            disk_text = f"{disk}GB" if isinstance(disk, (int, float)) else "unavailable"
            return (
                f"System Diagnostics:\n"
                f"- Uptime: {uptime_text}\n"
                f"- Memory: {memory_text}\n"
                f"- Disk Available: {disk_text}\n"
                f"- OS: {output.get('os_name', 'PK-OS')} {output.get('version', '')}"
            )

        elif tool_name == "adjust_setting":
            setting = params.get("key", params.get("setting", "setting"))
            val = params.get("value", "")
            return f"Adjusted {setting} to {val}. Status: {output.get('status', 'ok')}"

        elif tool_name == "launch_application":
            app = params.get("app_id", "application")
            status = output.get("status")
            if status == "dispatched_to_sway":
                return f"Launch request for '{app}' was accepted by the Sway session."
            if status == "dispatch_pending":
                return f"Launch request for '{app}' is still being sent to the Sway session."
            if status == "started" and output.get("pid"):
                return f"Application '{app}' started with PID {output['pid']}."
            return f"Application '{app}' reported status: {status or 'unknown'}."

        elif tool_name == "search_files":
            matches = output.get("matches", [])
            if not matches:
                return f"No files matching '{params.get('query', '')}' were found in '{output.get('root', '')}'."
            suffix = " (results limited)" if output.get("truncated") else ""
            return f"Found {len(matches)} matching file(s){suffix}:\n" + "\n".join(matches[:20])

        elif tool_name == "get_network_status":
            devices = output.get("manager_devices", [])
            if not devices:
                return str(output.get("message") or "Network state is unavailable.")
            return "Network state:\n" + "\n".join(
                f"- {item.get('name', 'device')}: {item.get('state', 'unknown')} "
                f"({item.get('connection', item.get('type', 'connection unknown'))})"
                for item in devices if isinstance(item, dict)
            )

        elif tool_name == "close_application":
            return f"Closed '{params.get('app_id', 'application')}' window (backend confirmed it disappeared)."

        elif tool_name == "create_user_path":
            return f"Created {params.get('operation', 'item')} at '{output.get('path', params.get('path', ''))}'."

        elif tool_name == "delete_path":
            path = output.get("deleted_path", params.get("target_path", ""))
            return f"Path '{path}' successfully removed."

        return f"Tool '{tool_name}' executed: {output}"
