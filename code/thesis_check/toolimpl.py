"""SEC tools shared by the agents (served over MCP by mcp_server.py).

Every tool is read-only and returns its result together with its source (filing,
period, accession), which is what makes verification and the audit trail possible
(Checkpoint 2.1). There is no trading or buy/sell tool, by design.
"""

from __future__ import annotations

import re
from typing import List, Optional

from . import filings, financials


def list_metrics() -> dict:
    """Metric catalog for claims answered from exact XBRL figures."""
    return {"metrics": {k: v for k, v in financials.METRICS.items()}}


def get_metric_series(ticker: str, metric: str, kind: str = "quarter", n: int = 6) -> dict:
    """Last n reported values of a catalog metric (oldest first), each with fiscal period and accession."""
    try:
        figs = financials.metric_series(ticker, metric, kind=kind, n=n)
    except KeyError as e:
        return {"error": str(e), "values": []}
    return {"metric": metric, "kind": kind, "values": [f.model_dump() for f in figs]}


def latest_periods(ticker: str) -> dict:
    """Latest fiscal quarter in XBRL, and the fiscal periods that have indexed filing text."""
    qt = financials.quarter_table(ticker)
    return {"xbrl_latest_quarter": qt[-1]["label"] if qt else None,
            "xbrl_latest_quarter_end": qt[-1]["end"] if qt else None,
            "filing_text_periods": filings.indexed_periods(ticker)[:6],
            "earnings_release_periods": filings.indexed_periods(ticker, ["8-K"])[:4]}


def search_filings(ticker: str, query: str, period: str = "latest", forms: Optional[List[str]] = None,
                   k: int = 5) -> dict:
    """Search filing text within one fiscal period. Never falls back to older periods."""
    passages = filings.search_filings(ticker, query, period=period, forms=forms, k=k)
    return {"period": period, "count": len(passages), "passages": [p.model_dump() for p in passages]}


def probe_testable(ticker: str, source: str, metric: str = "", query: str = "", period: str = "latest") -> dict:
    """Can this claim be tested from this company's SEC data? Returns found / not found only, never values."""
    if source == "xbrl":
        return {"found": financials.has_metric(ticker, metric)}
    forms = ["8-K"] if period == "next_quarter_guidance" else None
    hits = filings.search_filings(ticker, query or metric, period="latest", forms=forms, k=1)
    return {"found": bool(hits)}


def verify_figure(ticker: str, metric: str, fiscal_label: str, value: float, unit: str) -> dict:
    """Re-derive a figure from XBRL and compare it with the claimed value."""
    return financials.verify_figure(ticker, metric, fiscal_label, value, unit)


_NUM = re.compile(r"(\$?)(\d[\d,]*\.?\d*)\s*(%|percent|billion|million)?", re.I)


def numbers_in(text: str) -> List[float]:
    """Numbers stated in a quote, scaled to plain units (billion -> 1e9)."""
    out = []
    for m in _NUM.finditer(text):
        n = float(m.group(2).replace(",", ""))
        scale = (m.group(3) or "").lower()
        out.append(n * 1e9 if scale == "billion" else n * 1e6 if scale == "million" else n)
    return out


def verify_quote(chunk_id: str, quote: str, value: Optional[float] = None) -> dict:
    """Does the quote appear in the cited passage, and does it state the value?"""
    p = filings.get_chunk(chunk_id)
    if p is None:
        return {"found": False, "reason": "cited passage does not exist"}
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
    found = norm(quote) in norm(p.text) if quote else False
    value_ok = None
    if value is not None:
        tol = lambda x: max(abs(value) * 0.0005, 0.05)
        value_ok = any(abs(n - value) <= tol(n) for n in numbers_in(quote))
    return {"found": found, "value_in_quote": value_ok, "fiscal_label": p.fiscal_label, "form": p.form,
            "period_end": p.period_end, "accession": p.accession}


REGISTRY = {
    "list_metrics": list_metrics,
    "get_metric_series": get_metric_series,
    "latest_periods": latest_periods,
    "search_filings": search_filings,
    "probe_testable": probe_testable,
    "verify_figure": verify_figure,
    "verify_quote": verify_quote,
}
