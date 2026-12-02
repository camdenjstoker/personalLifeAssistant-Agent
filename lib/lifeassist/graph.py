"""Assemble the team: four guarded specialist agents under a delegation-only orchestrator.

    owner ⇄ orchestrator ──transfer_to_*──► email_manager | calendar_manager
                                            weekly_planner | security_officer

Each agent's system prompt is its spec body from lib/agents/<name>.md plus the shared
rules in lib/agents/_shared_rules.md (single source of truth — edit the spec, not code).
"""
from __future__ import annotations

from typing import Any

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph_supervisor import create_supervisor

from .audit_log import AuditLog
from .guard import tools_for
from .mcp import ServerStatus, load_mcp_tools
from .policy import Policy
from .settings import load_env, model_for, paths
from .tools import local_tools

WORKERS = ("email_manager", "calendar_manager", "weekly_planner", "security_officer")
ORCHESTRATOR = "orchestrator"


def _strip_frontmatter(text: str) -> str:
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            return text[end + 4:].lstrip()
    return text


def load_spec(name: str) -> str:
    specs = paths().specs
    body = _strip_frontmatter((specs / f"{name}.md").read_text(encoding="utf-8"))
    shared = specs / "_shared_rules.md"
    if shared.exists():
        body += "\n\n" + _strip_frontmatter(shared.read_text(encoding="utf-8"))
    return body


def assign_tools(pool: list[BaseTool], policy: Policy, log: AuditLog) -> dict[str, list[BaseTool]]:
    return {name: tools_for(name, pool, policy=policy, log=log)
            for name in (ORCHESTRATOR, *WORKERS)}


async def build_workflow(*, include_mcp: bool = True) -> tuple[Any, list[ServerStatus]]:
    """Uncompiled supervisor graph + MCP server statuses."""
    load_env()
    p = paths()
    policy = Policy.load(p.config / "policy.yaml")
    log = AuditLog(p.audit_log)

    pool: list[BaseTool] = list(local_tools())
    statuses: list[ServerStatus] = []
    if include_mcp:
        mcp_tools, statuses = await load_mcp_tools(p.config / "mcp_servers.json", log)
        pool.extend(mcp_tools)

    assigned = assign_tools(pool, policy, log)
    workers = [
        create_agent(
            model=init_chat_model(model_for(name)),
            tools=assigned[name],
            system_prompt=load_spec(name),
            name=name,
        )
        for name in WORKERS
    ]
    workflow = create_supervisor(
        workers,
        model=init_chat_model(model_for(ORCHESTRATOR)),
        tools=assigned[ORCHESTRATOR],
        prompt=load_spec(ORCHESTRATOR),
        supervisor_name=ORCHESTRATOR,
        output_mode="last_message",
        add_handoff_back_messages=True,
    )
    log.record(agent="system", event="team_built",
               detail=f"tools per agent: { {k: len(v) for k, v in assigned.items()} }; "
                      f"mcp loaded: {[s.name for s in statuses if s.loaded_tools]}")
    return workflow, statuses


async def build_team(*, checkpointer: Any = None, include_mcp: bool = True
                     ) -> tuple[Any, list[ServerStatus]]:
    """Compiled team for the CLI (in-memory checkpointer so approvals can pause/resume)."""
    workflow, statuses = await build_workflow(include_mcp=include_mcp)
    saver = checkpointer if checkpointer is not None else InMemorySaver()
    return workflow.compile(checkpointer=saver, name="life_assistant"), statuses


async def studio_graph():
    """Entry point for LangGraph Studio / `langgraph dev` (see langgraph.json).
    The platform supplies persistence, so no checkpointer here."""
    workflow, _ = await build_workflow()
    return workflow.compile(name="life_assistant")
