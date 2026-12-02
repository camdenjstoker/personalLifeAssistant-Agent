"""The guard: every tool an agent gets is wrapped here (AGENTS.md Rules 2 + 3).

wrapped call ─► policy.decide(agent, tool)
                 ├─ DENY    → log "violation", return a refusal string (the agent sees why)
                 ├─ APPROVE → interrupt() pauses the graph; owner answers yes/no
                 │             no  → log "declined", return a refusal string
                 └─ ALLOW / approved yes → run tool, log "ok" or "error"

Why a refusal *string* rather than an exception: the agent reads it as a tool result
and can explain the denial to the orchestrator instead of crashing the run.

Note on interrupt(): on resume LangGraph re-executes this tool from the top, and
interrupt() then returns the owner's answer. Nothing is logged before the interrupt,
so the resume does not produce duplicate log lines.
"""
from __future__ import annotations

from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from langgraph.types import interrupt

from .audit_log import AuditLog
from .policy import Decision, Policy


def _approved(answer: Any) -> bool:
    if isinstance(answer, bool):
        return answer
    if isinstance(answer, dict):
        return bool(answer.get("approved"))
    if isinstance(answer, str):
        return answer.strip().lower() in {"y", "yes", "approve", "approved", "ok"}
    return False


def _summ(result: Any) -> str:
    text = result if isinstance(result, str) else repr(result)
    return f"{len(text)} chars"


def guard_tool(tool: BaseTool, *, agent: str, policy: Policy, log: AuditLog) -> BaseTool:
    name = tool.name

    def _gate(kwargs: dict[str, Any]) -> str | None:
        decision, reason = policy.decide_call(agent, name, kwargs)
        if decision is Decision.DENY:
            log.record(agent=agent, event="violation", tool=name, decision="deny",
                       args=kwargs, detail=reason)
            return (f"DENIED by policy: {reason}. Do not retry or work around this; "
                    f"report it to the orchestrator.")
        if decision is Decision.APPROVE:
            answer = interrupt({
                "type": "approval_request",
                "agent": agent,
                "tool": name,
                "args": kwargs,
                "reason": reason,
                "question": f"{agent} wants to run {name}. Approve?",
            })
            if not _approved(answer):
                note = answer.get("note") if isinstance(answer, dict) else None
                log.record(agent=agent, event="declined", tool=name, decision="declined",
                           args=kwargs, detail=note)
                return (f"The owner DECLINED {name}."
                        + (f" Their note: {note}" if note else "")
                        + " Do not retry; propose an alternative or move on.")
            log.record(agent=agent, event="approved", tool=name, decision="approved", args=kwargs)
        return None

    def _run(**kwargs: Any) -> Any:
        if (refusal := _gate(kwargs)) is not None:
            return refusal
        try:
            result = tool.invoke(kwargs)
        except Exception as exc:  # noqa: BLE001 — logged and surfaced to the agent
            log.record(agent=agent, event="error", tool=name, args=kwargs,
                       detail=f"{type(exc).__name__}: {exc}")
            return f"ERROR from {name}: {type(exc).__name__}: {exc}"
        log.record(agent=agent, event="tool_call", tool=name, decision="allow",
                   args=kwargs, detail=_summ(result))
        return result

    async def _arun(**kwargs: Any) -> Any:
        if (refusal := _gate(kwargs)) is not None:
            return refusal
        try:
            result = await tool.ainvoke(kwargs)
        except Exception as exc:  # noqa: BLE001
            log.record(agent=agent, event="error", tool=name, args=kwargs,
                       detail=f"{type(exc).__name__}: {exc}")
            return f"ERROR from {name}: {type(exc).__name__}: {exc}"
        log.record(agent=agent, event="tool_call", tool=name, decision="allow",
                   args=kwargs, detail=_summ(result))
        return result

    return StructuredTool(
        name=name,
        description=tool.description,
        args_schema=tool.args_schema,
        func=_run,
        coroutine=_arun,
        metadata={**(tool.metadata or {}), "guarded_for": agent},
    )


def tools_for(agent: str, candidates: list[BaseTool], *, policy: Policy,
              log: AuditLog) -> list[BaseTool]:
    """Give an agent only the tools its allowlist covers (wrapped).

    Filtering up front keeps the LLM from even seeing tools it can't use; the guard
    still re-checks at call time (defense in depth — e.g. if the policy file changes
    mid-session or a tool is renamed).
    """
    allowed = []
    for tool in candidates:
        decision, _ = policy.decide(agent, tool.name)
        if decision is not Decision.DENY:
            allowed.append(guard_tool(tool, agent=agent, policy=policy, log=log))
    return allowed
