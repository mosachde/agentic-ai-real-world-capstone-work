"""Tool clients used by the agents.

- McpTools: talks to the MCP server (mcp_server.py) over stdio. Used in real runs.
- LocalTools: calls the same functions in-process. Used by unit tests.

Both return plain dicts. The agents never see a write, trade or email tool.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import sys
import threading
from typing import Any, Dict, List, Optional, Protocol

from .config import CODE_DIR


class ToolClient(Protocol):
    def call(self, name: str, args: Dict[str, Any]) -> dict: ...
    def close(self) -> None: ...


class LocalTools:
    def __init__(self, overrides: Optional[dict] = None):
        from . import toolimpl

        self.registry = {**toolimpl.REGISTRY, **(overrides or {})}

    def call(self, name: str, args: Dict[str, Any]) -> dict:
        return self.registry[name](**args)

    def close(self) -> None:
        pass


class McpTools:
    """MCP client session held by one background task; thread-safe `call`."""

    def __init__(self, timeout: float = 120.0):
        self.timeout = timeout
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        self._ready: concurrent.futures.Future = concurrent.futures.Future()
        self._queue: Optional[asyncio.Queue] = None
        asyncio.run_coroutine_threadsafe(self._runner(), self._loop)
        self._ready.result(timeout=timeout)
        self.tool_names: List[str] = self._tool_names

    async def _runner(self) -> None:
        from mcp import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        params = StdioServerParameters(command=sys.executable, args=["-m", "thesis_check.mcp_server"],
                                       cwd=str(CODE_DIR), env=dict(os.environ))
        self._queue = asyncio.Queue()
        try:
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    listed = await session.list_tools()
                    self._tool_names = [t.name for t in listed.tools]
                    self._ready.set_result(True)
                    while True:
                        item = await self._queue.get()
                        if item is None:
                            break
                        name, args, fut = item
                        try:
                            res = await session.call_tool(name, args)
                            fut.set_result(res)
                        except Exception as e:  # surfaced to the caller
                            fut.set_exception(e)
        except Exception as e:
            if not self._ready.done():
                self._ready.set_exception(e)

    def call(self, name: str, args: Dict[str, Any]) -> dict:
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self._loop.call_soon_threadsafe(self._queue.put_nowait, (name, args, fut))
        res = fut.result(timeout=self.timeout)
        if getattr(res, "is_error", False):
            text = " ".join(getattr(c, "text", "") for c in res.content)
            return {"error": text or "tool error"}
        sc = getattr(res, "structured_content", None)
        if isinstance(sc, dict):
            return sc["result"] if set(sc) == {"result"} and isinstance(sc["result"], dict) else sc
        text = next((c.text for c in res.content if getattr(c, "type", "") == "text"), "{}")
        return json.loads(text)

    def close(self) -> None:
        if self._queue is not None:
            self._loop.call_soon_threadsafe(self._queue.put_nowait, None)


# Anthropic tool definitions exposed to the two evidence agents (strict schemas).
SEARCH_TOOL = {
    "name": "search_filings",
    "description": ("Search the company's 10-K, 10-Q and 8-K earnings-release text within ONE fiscal period. "
                    "period='latest' (default) or a label like 'Q3 FY2027'. forms: optional list, e.g. ['8-K'] for "
                    "earnings releases and outlook, ['10-Q','10-K'] for MD&A. Returns up to 5 passages with chunk_id "
                    "and citation. Never returns older periods."),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "period": {"type": "string"},
            "forms": {"type": "array", "items": {"type": "string", "enum": ["10-K", "10-Q", "8-K"]}},
        },
        "required": ["query", "period", "forms"],
        "additionalProperties": False,
    },
    "strict": True,
}

SERIES_TOOL = {
    "name": "get_metric_series",
    "description": ("Exact reported values of a catalog metric from XBRL, oldest first, with fiscal period and "
                    "accession. kind='quarter' or 'year'. Use list_metrics to see the catalog."),
    "input_schema": {
        "type": "object",
        "properties": {
            "metric": {"type": "string"},
            "kind": {"type": "string", "enum": ["quarter", "year"]},
            "n": {"type": "integer"},
        },
        "required": ["metric", "kind", "n"],
        "additionalProperties": False,
    },
    "strict": True,
}

LIST_METRICS_TOOL = {
    "name": "list_metrics",
    "description": "List the XBRL metric catalog.",
    "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    "strict": True,
}
