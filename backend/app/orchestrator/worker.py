"""The orchestrator process.

A fixed pipeline in plain code: Intake > Classifier > Analyst > Validator > human
review > Publisher. Document state lives in PostgreSQL, so a crash loses nothing
and the worker can be restarted, or scaled out, safely.

Run with: python -m app.orchestrator.worker
"""
from __future__ import annotations

import logging
import signal
import threading

from app.agents.analyst import PdfAnalystAgent
from app.agents.activity import progress_reporter
from app.agents.base import AgentContext, DocumentAgent, ToolBelt
from app.agents.classifier import ClassifierAgent
from app.agents.intake import IntakeAgent
from app.agents.llm import LlmGateway
from app.agents.publisher import PublisherAgent
from app.agents.validator import ValidatorAgent
from app.core.config import get_settings
from app.core.db import Database
from app.orchestrator.mcp_hub import McpHub
from app.repositories.stores import Repositories

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("worker")

IDLE_SLEEP_SECONDS = 2
INTAKE_INTERVAL_SECONDS = 5
HEARTBEAT_SECONDS = 10
PIPELINE: list[DocumentAgent] = [ClassifierAgent(), PdfAnalystAgent(), ValidatorAgent()]
AGENT_BY_STAGE = {agent.handles_stage: agent for agent in PIPELINE}


class Worker:
    def __init__(self):
        self.settings = get_settings()
        self.db = Database(self.settings.database_url, max_size=self.settings.worker_concurrency + 4)
        self.repos = Repositories(self.db)
        self.llm = LlmGateway(self.repos)
        count = self.settings.worker_concurrency
        self.hub = McpHub({
            "mailbox": ("app.mcp_servers.mailbox_server", 1),
            "storage": ("app.mcp_servers.storage_server", 1),
            "pdf": ("app.mcp_servers.pdf_server", count),
            "knowledge": ("app.mcp_servers.knowledge_server", 1),
            "client": ("app.mcp_servers.client_api_server", 1),
        })
        self.stopping = threading.Event()

    def _context(self) -> AgentContext:
        return AgentContext(self.repos, ToolBelt(self.hub), self.llm)

    # ------------------------------------------------------------- pipeline
    def process_one(self) -> bool:
        document = self.repos.documents.claim(list(AGENT_BY_STAGE), self.settings.stage_lock_minutes, self.settings.max_stage_attempts)
        if document is None:
            return False
        agent = AGENT_BY_STAGE[document["pipeline_stage"]]
        context = self._context()
        run_id = self.repos.runs.start(document["id"], agent.name)
        context.tools.watcher = progress_reporter(self.repos, [run_id])
        try:
            result = agent.run(document, context)
        except Exception as exc:
            log.exception("%s failed on %s", agent.name, document["id"])
            terminal = document["attempts"] >= self.settings.max_stage_attempts
            self.repos.runs.finish(run_id, "FAILED", str(exc), {}, context.tools.calls, context.tokens_used)
            self.repos.documents.release_with_error(document["id"], str(exc)[:1000], terminal)
            return True
        self.repos.runs.finish(run_id, result.status, result.summary, result.detail, context.tools.calls, context.tokens_used)
        self.repos.documents.advance(document["id"], result.next_stage)
        return True

    def _pipeline_loop(self) -> None:
        while not self.stopping.is_set():
            try:
                worked = self.process_one()
            except Exception:
                log.exception("Pipeline loop error")
                worked = False
            if not worked:
                self.stopping.wait(IDLE_SLEEP_SECONDS)

    # --------------------------------------------------------------- intake
    def _intake_loop(self) -> None:
        while not self.stopping.is_set():
            try:
                agent = IntakeAgent(self._context())
                for mailbox in self.repos.intake.mailboxes_due():
                    agent.poll_mailbox(mailbox)
                for folder in self.repos.intake.folders_due():
                    agent.poll_folder(folder)
            except Exception:
                log.exception("Intake loop error")
            self.stopping.wait(INTAKE_INTERVAL_SECONDS)

    # -------------------------------------------------------------- publish
    def _publish_loop(self) -> None:
        while not self.stopping.is_set():
            try:
                if self.repos.settings.get("upload_settings")["mode"] == "AUTO":
                    self.repos.uploads.queue_all_ready()
                documents = self.repos.uploads.claim_next()
                if documents:
                    PublisherAgent(self._context()).publish(documents)
                    continue
            except Exception:
                log.exception("Publish loop error")
            self.stopping.wait(IDLE_SLEEP_SECONDS)

    def _heartbeat(self) -> None:
        """Lets the Live Monitor tell a quiet worker from a stopped one."""
        try:
            self.repos.monitor.heartbeat()
        except Exception:
            log.warning("Heartbeat failed", exc_info=True)

    def run(self) -> None:
        log.info("Starting MCP servers")
        self.hub.start()
        log.info("MCP servers ready: %s", {name: [t.name for t in self.hub.tools(name)] for name in ("mailbox", "storage", "pdf", "knowledge", "client")})
        threads = [threading.Thread(target=self._pipeline_loop, name=f"pipeline-{i}", daemon=True) for i in range(self.settings.worker_concurrency)]
        threads += [threading.Thread(target=self._intake_loop, name="intake", daemon=True), threading.Thread(target=self._publish_loop, name="publish", daemon=True)]
        for thread in threads:
            thread.start()
        log.info("Worker running")
        while not self.stopping.is_set():
            self._heartbeat()
            self.stopping.wait(HEARTBEAT_SECONDS)
        for thread in threads:
            thread.join(timeout=30)
        self.hub.stop()
        self.db.close()


def main() -> None:
    worker = Worker()
    signal.signal(signal.SIGINT, lambda *_: worker.stopping.set())
    signal.signal(signal.SIGTERM, lambda *_: worker.stopping.set())
    worker.run()


if __name__ == "__main__":
    main()
