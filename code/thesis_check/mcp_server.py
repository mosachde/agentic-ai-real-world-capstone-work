"""MCP server that serves the read-only SEC tools to the agents (Checkpoints 4.1, 5.1).

Run standalone:  python -m thesis_check.mcp_server   (stdio transport)
The agents start it as a subprocess and talk to it through an MCP client session,
so the same tools could be used by any MCP client (e.g. Claude Code).
"""

from __future__ import annotations

from typing import List, Optional

from mcp.server.mcpserver import MCPServer

from . import toolimpl

server = MCPServer(
    name="thesis-check-sec",
    instructions="Read-only SEC tools for Thesis Check: XBRL figures, filing search, and verification.",
)


@server.tool(description="List the metric catalog for claims answered from exact XBRL figures.")
def list_metrics() -> dict:
    return toolimpl.list_metrics()


@server.tool(description="Last n reported values of a catalog metric (oldest first), with fiscal period and accession.")
def get_metric_series(ticker: str, metric: str, kind: str = "quarter", n: int = 6) -> dict:
    return toolimpl.get_metric_series(ticker, metric, kind, n)


@server.tool(description="Latest fiscal quarter in XBRL and the fiscal periods with indexed filing text.")
def latest_periods(ticker: str) -> dict:
    return toolimpl.latest_periods(ticker)


@server.tool(description="Search 10-K, 10-Q and 8-K earnings-release text within ONE fiscal period (default: latest).")
def search_filings(ticker: str, query: str, period: str = "latest", forms: Optional[List[str]] = None, k: int = 5) -> dict:
    return toolimpl.search_filings(ticker, query, period, forms, k)


@server.tool(description="Can a claim be tested from this company's SEC data? Returns found/not found only, never values.")
def probe_testable(ticker: str, source: str, metric: str = "", query: str = "", period: str = "latest") -> dict:
    return toolimpl.probe_testable(ticker, source, metric, query, period)


@server.tool(description="Re-derive a figure from XBRL and compare it with a claimed value.")
def verify_figure(ticker: str, metric: str, fiscal_label: str, value: float, unit: str) -> dict:
    return toolimpl.verify_figure(ticker, metric, fiscal_label, value, unit)


@server.tool(description="Check that a quote appears in the cited passage and states the given value.")
def verify_quote(chunk_id: str, quote: str, value: Optional[float] = None) -> dict:
    return toolimpl.verify_quote(chunk_id, quote, value)


if __name__ == "__main__":
    server.run("stdio")
