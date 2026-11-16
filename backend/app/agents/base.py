"""Common agent contract and the per-run context."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from app.agents.activity import describe_tool, progress_reporter
from app.agents.llm import LlmGateway
from app.orchestrator.mcp_hub import McpHub
from app.repositories.stores import Repositories


class ToolBelt:
    """Agents reach the outside world only through this, so every call is counted."""

    def __init__(self, hub: McpHub):
        self.hub = hub
        self.calls = 0
        self.watcher = None  # receives (action, tool, calls) so the Live Monitor can show progress

    def call(self, server: str, tool: str, **arguments: Any) -> dict:
        self.calls += 1
        if self.watcher:
            self.watcher(describe_tool(server, tool, arguments), f"{server}.{tool}", self.calls)
        return self.hub.call(server, tool, arguments)

    def note(self, action: str) -> None:
        """Report work that is not a tool call, such as waiting for the AI model."""
        if self.watcher:
            self.watcher(action, None, self.calls)


@dataclass
class AgentContext:
    repos: Repositories
    tools: ToolBelt
    llm: LlmGateway
    tokens_used: int = 0


@dataclass
class AgentResult:
    next_stage: str
    summary: str
    detail: dict = field(default_factory=dict)
    status: str = "SUCCESS"


@dataclass
class SubRun:
    summary: str = ""
    status: str = "SUCCESS"


@contextmanager
def sub_agent_run(context: AgentContext, document_id, agent: str) -> Iterator[SubRun]:
    """Log a specialist working inside another agent as a run of its own."""
    repos, tools = context.repos, context.tools
    run_id = repos.runs.start(document_id, agent)
    calls, tokens, parent = tools.calls, context.tokens_used, tools.watcher
    if parent:
        parent(f"Handed over to the {agent}", None, calls)
    report = progress_reporter(repos, [run_id])
    tools.watcher = lambda action, tool, total: report(action, tool, total - calls)
    run = SubRun()
    try:
        yield run
    finally:
        tools.watcher = parent
        repos.runs.finish(run_id, run.status, run.summary, {}, tools.calls - calls, context.tokens_used - tokens)


def remove_if_already_received(document: dict, order_no: str, context: AgentContext) -> bool:
    """An email's order is only known after reading it, so its duplicates are caught here."""
    repos = context.repos
    if not repos.documents.is_duplicate(document["sha256"], order_no):
        return False
    mailbox = repos.intake.mailbox(document["source_id"])
    repos.intake.add_event(
        source_type=document["source_type"], source_id=document["source_id"], source_name=mailbox["name"] if mailbox else document["sender"],
        message_ref=document["source_ref"], file_name=document["original_name"], sender=document["sender"], subject=None,
        outcome="DUPLICATE", reason=f"This exact file was already received for order {order_no}.",
    )
    context.tools.call("storage", "discard_file", path=document["temp_path"])
    repos.documents.delete(document["id"])
    return True


def file_under_order(document: dict, order_no: str, context: AgentContext) -> None:
    """Move a document out of NoOrder once its order number is known."""
    moved = context.tools.call("storage", "file_under_order", path=document["temp_path"], order_no=order_no, received_at=document["received_at"].isoformat())
    context.repos.documents.set_path(id=document["id"], temp_path=moved["path"])


class DocumentAgent(ABC):
    """A pipeline stage that works on one document."""

    name: str
    handles_stage: str

    @abstractmethod
    def run(self, document: dict, context: AgentContext) -> AgentResult: ...
