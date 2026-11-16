"""MCP client hub.

Starts every MCP server as a child process over stdio and exposes a synchronous
``call`` for the agent threads. CPU-heavy servers run several instances, and a
session is borrowed for the length of each call so calls never queue behind each
other on the same process.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.core.config import BACKEND_ROOT

CALL_TIMEOUT = timedelta(minutes=15)
START_TIMEOUT_SECONDS = 180


class McpToolError(RuntimeError):
    pass


@dataclass(frozen=True)
class ToolSpec:
    server: str
    name: str
    description: str
    input_schema: dict


class McpHub:
    def __init__(self, servers: dict[str, tuple[str, int]]):
        """``servers`` maps a logical name to (python module, instance count)."""
        self._servers = servers
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="mcp-hub", daemon=True)
        self._pools: dict[str, asyncio.Queue] = {}
        self._tools: dict[str, list[ToolSpec]] = {}
        self._stop: asyncio.Event | None = None
        self._tasks: list[asyncio.Task] = []

    # ------------------------------------------------------------- lifecycle
    def start(self) -> None:
        self._thread.start()
        asyncio.run_coroutine_threadsafe(self._start_all(), self._loop).result(START_TIMEOUT_SECONDS)

    def stop(self) -> None:
        async def shutdown() -> None:
            self._stop.set()
            await asyncio.gather(*self._tasks, return_exceptions=True)

        asyncio.run_coroutine_threadsafe(shutdown(), self._loop).result(30)
        self._loop.call_soon_threadsafe(self._loop.stop)

    async def _start_all(self) -> None:
        self._stop = asyncio.Event()
        ready: list[asyncio.Future] = []
        for name, (module, instances) in self._servers.items():
            self._pools[name] = asyncio.Queue()
            for _ in range(instances):
                future = self._loop.create_future()
                ready.append(future)
                self._tasks.append(self._loop.create_task(self._run_server(name, module, future)))
        await asyncio.gather(*ready)

    async def _run_server(self, name: str, module: str, ready: asyncio.Future) -> None:
        """One task owns each connection, because its cancel scope must stay in one task."""
        params = StdioServerParameters(command=sys.executable, args=["-m", module], env=dict(os.environ), cwd=str(BACKEND_ROOT))
        try:
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    if name not in self._tools:
                        listed = await session.list_tools()
                        self._tools[name] = [ToolSpec(name, t.name, t.description or "", t.inputSchema) for t in listed.tools]
                    self._pools[name].put_nowait(session)
                    ready.set_result(True)
                    await self._stop.wait()
        except Exception as exc:
            if not ready.done():
                ready.set_exception(RuntimeError(f"MCP server '{name}' failed to start: {exc}"))
            else:
                raise

    # ------------------------------------------------------------------ calls
    def tools(self, server: str) -> list[ToolSpec]:
        return self._tools[server]

    def call(self, server: str, tool: str, arguments: dict[str, Any]) -> dict:
        future = asyncio.run_coroutine_threadsafe(self._call(server, tool, arguments), self._loop)
        return future.result()

    async def _call(self, server: str, tool: str, arguments: dict[str, Any]) -> dict:
        pool = self._pools[server]
        session: ClientSession = await pool.get()
        try:
            result = await session.call_tool(tool, arguments, read_timeout_seconds=CALL_TIMEOUT)
        finally:
            pool.put_nowait(session)
        text = "".join(block.text for block in result.content if getattr(block, "type", "") == "text")
        if result.isError:
            raise McpToolError(f"{server}.{tool}: {text[:1000]}")
        if result.structuredContent is not None:
            return result.structuredContent
        return json.loads(text) if text else {}
