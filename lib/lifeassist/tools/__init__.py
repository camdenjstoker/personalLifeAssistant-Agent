"""All local tools, pooled. Each agent receives only what config/policy.yaml allows."""
from __future__ import annotations

from langchain_core.tools import BaseTool

from . import (
    calendar_tools,
    canvas_tools,
    church_tools,
    email_tools,
    grade_tools,
    planner_tools,
    review_tools,
    school_tools,
    security_tools,
)
from .common import log_event, read_recent_activity, today


def local_tools() -> list[BaseTool]:
    return [today, log_event, read_recent_activity,
            *email_tools.TOOLS, *calendar_tools.TOOLS, *canvas_tools.TOOLS,
            *church_tools.TOOLS, *grade_tools.TOOLS, *review_tools.TOOLS, *school_tools.TOOLS, *planner_tools.TOOLS, *security_tools.TOOLS]
