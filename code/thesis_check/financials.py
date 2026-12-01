"""Exact reported figures from XBRL, and the metric calculator.

Numbers never come from similarity search (Checkpoint 3.1): they are looked up
exactly from the SEC's XBRL company facts and computed in code (Checkpoint 2.1).
Every figure carries its fiscal period and the accession number of its filing.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Dict, List, Optional

from .schemas import Figure
from .sec_data import company_facts

BASE_CONCEPTS: Dict[str, List[str]] = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "gross_profit": ["GrossProfit"],
    "cost_of_revenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss"],
    "rd_expense": ["ResearchAndDevelopmentExpense"],
}

# Metric catalog: the names a claim may use with source "xbrl".
METRICS: Dict[str, dict] = {
    "revenue_usd": {"unit": "USD", "desc": "Total revenue for the period"},
    "gross_profit_usd": {"unit": "USD", "desc": "Gross profit for the period"},
    "gross_margin_pct": {"unit": "%", "desc": "Gross profit / revenue x 100"},
    "operating_margin_pct": {"unit": "%", "desc": "Operating income / revenue x 100"},
    "net_margin_pct": {"unit": "%", "desc": "Net income / revenue x 100"},
    "revenue_growth_yoy_pct": {"unit": "%", "desc": "Revenue vs the same quarter a year earlier, % change"},
    "rd_to_revenue_pct": {"unit": "%", "desc": "R&D expense / revenue x 100"},
}


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


@lru_cache(maxsize=32)
def _periods(ticker: str, base: str) -> Dict[str, dict]:
    """Quarterly and annual values for one base quantity, as originally filed.

    Returns {period_key: {start, end, value, label, accession, form, filed, derived, kind}}.
    Q4 is derived as the 10-K annual value minus Q1-Q3 of the same fiscal year.
    """
    facts = company_facts(ticker)["facts"]
    entries = []
    for concept in BASE_CONCEPTS[base]:
        entries += facts.get(concept, {}).get("units", {}).get("USD", [])
    by_period: Dict[tuple, dict] = {}
    for e in entries:
        if "start" not in e or e.get("form") not in ("10-Q", "10-K"):
            continue
        key = (e["start"], e["end"])
        # Keep the earliest filing of each period: its fy/fp label the period itself.
        if key not in by_period or e["filed"] < by_period[key]["filed"]:
            by_period[key] = e
    quarters, years = {}, {}
    for (start, end), e in by_period.items():
        span = _days(start, end)
        if 80 <= span <= 100 and e.get("fp") in ("Q1", "Q2", "Q3"):
            quarters[end] = {"start": start, "end": end, "value": float(e["val"]), "label": f"{e['fp']} FY{e['fy']}",
                             "accession": e["accn"], "form": e["form"], "filed": e["filed"], "derived": False,
                             "kind": "quarter", "fy": int(e["fy"])}
        elif 350 <= span <= 380 and e.get("fp") == "FY":
            years[end] = {"start": start, "end": end, "value": float(e["val"]), "label": f"FY{e['fy']}",
                          "accession": e["accn"], "form": e["form"], "filed": e["filed"], "derived": False,
                          "kind": "year", "fy": int(e["fy"])}
    for end, y in years.items():
        qs = [q for q in quarters.values() if y["start"] <= q["start"] and q["end"] < end]
        if len(qs) == 3 and end not in quarters:
            last_q_end = max(q["end"] for q in qs)
            quarters[end] = {"start": last_q_end, "end": end, "value": y["value"] - sum(q["value"] for q in qs),
                             "label": f"Q4 FY{y['fy']}", "accession": y["accession"], "form": "10-K",
                             "filed": y["filed"], "derived": True, "kind": "quarter", "fy": y["fy"]}
    out = {f"Q:{k}": v for k, v in quarters.items()}
    out.update({f"Y:{k}": v for k, v in years.items()})
    return out


def quarter_table(ticker: str) -> List[dict]:
    """Fiscal quarters with labels, oldest first (from revenue facts)."""
    p = _periods(ticker, "revenue")
    return sorted((v for k, v in p.items() if k.startswith("Q:")), key=lambda v: v["end"])


def label_for_date(ticker: str, end: str) -> Optional[str]:
    for q in quarter_table(ticker):
        if q["end"] == end:
            return q["label"]
    return None


def latest_quarter_end_before(ticker: str, day: str) -> tuple[str, str]:
    """(period_end, label) of the latest fiscal quarter ending on or before `day`.

    Extends past the last XBRL quarter in 13-week steps, so an earnings release filed
    before its 10-Q still gets the right quarter label (e.g. Q3 results in an 8-K).
    """
    cands = [(q["end"], q["label"]) for q in quarter_table(ticker)]
    last_end, last_label = cands[-1]
    qn, fy = int(last_label[1]), int(last_label.split("FY")[1])
    cur = date.fromisoformat(last_end)
    for _ in range(8):  # up to two years past the last XBRL quarter
        cur = date.fromordinal(cur.toordinal() + 91)
        qn, fy = (1, fy + 1) if qn == 4 else (qn + 1, fy)
        cands.append((cur.isoformat(), f"Q{qn} FY{fy}"))
    before = [c for c in cands if c[0] <= day]
    if not before:
        raise ValueError(f"No fiscal quarter before {day}")
    return before[-1]


def _series(ticker: str, base: str, kind: str) -> List[dict]:
    p = _periods(ticker, base)
    prefix = "Q:" if kind == "quarter" else "Y:"
    return sorted((v for k, v in p.items() if k.startswith(prefix)), key=lambda v: v["end"])


def metric_series(ticker: str, metric: str, kind: str = "quarter", n: int = 6) -> List[Figure]:
    """Last n values of a catalog metric, oldest first, each with its sources."""
    if metric not in METRICS:
        raise KeyError(f"Unknown metric {metric}; catalog: {sorted(METRICS)}")
    rev = {v["end"]: v for v in _series(ticker, "revenue", kind)}
    unit = METRICS[metric]["unit"]
    figs: List[Figure] = []

    def fig(end, value, inputs, accs, derived):
        r = rev[end]
        return Figure(metric=metric, fiscal_label=r["label"], period_end=end, value=round(value, 4), unit=unit,
                      inputs=inputs, accessions=sorted(set(accs)), derived=derived)

    if metric == "revenue_usd":
        for end, r in rev.items():
            figs.append(fig(end, r["value"], {"revenue": r["value"]}, [r["accession"]], r["derived"]))
    elif metric == "revenue_growth_yoy_pct":
        ends = sorted(rev)
        for end in ends:
            prior = [e for e in ends if 350 <= _days(e, end) <= 380]
            if prior and kind == "quarter":
                a, b = rev[prior[-1]], rev[end]
                figs.append(fig(end, (b["value"] / a["value"] - 1) * 100,
                                {"revenue": b["value"], "revenue_year_earlier": a["value"]},
                                [a["accession"], b["accession"]], a["derived"] or b["derived"]))
    else:
        base = {"gross_profit_usd": "gross_profit", "gross_margin_pct": "gross_profit",
                "operating_margin_pct": "operating_income", "net_margin_pct": "net_income",
                "rd_to_revenue_pct": "rd_expense"}[metric]
        num = {v["end"]: v for v in _series(ticker, base, kind)}
        if metric == "gross_margin_pct" and not num:  # fall back to revenue - cost of revenue
            cost = {v["end"]: v for v in _series(ticker, "cost_of_revenue", kind)}
            num = {e: {**c, "value": rev[e]["value"] - c["value"]} for e, c in cost.items() if e in rev}
        for end, r in rev.items():
            if end not in num:
                continue
            x = num[end]
            if metric == "gross_profit_usd":
                figs.append(fig(end, x["value"], {base: x["value"]}, [x["accession"]], x["derived"]))
            else:
                figs.append(fig(end, x["value"] / r["value"] * 100, {base: x["value"], "revenue": r["value"]},
                                [x["accession"], r["accession"]], x["derived"] or r["derived"]))
    figs.sort(key=lambda f: f.period_end)
    return figs[-n:]


def has_metric(ticker: str, metric: str, kind: str = "quarter") -> bool:
    try:
        return len(metric_series(ticker, metric, kind, n=2)) >= 1
    except (KeyError, FileNotFoundError):
        return False


def verify_figure(ticker: str, metric: str, fiscal_label: str, value: float, unit: str) -> dict:
    """Re-derive a figure from XBRL and compare (Fact-Checker's number verifier)."""
    kind = "year" if fiscal_label.startswith("FY") else "quarter"
    try:
        series = metric_series(ticker, metric, kind, n=40)
    except KeyError as e:
        return {"ok": False, "reason": str(e)}
    match = [f for f in series if f.fiscal_label == fiscal_label]
    if not match:
        return {"ok": False, "reason": f"No XBRL value for {metric} in {fiscal_label}"}
    actual = match[0].value
    tol = 0.05 if unit == "%" else max(abs(actual) * 0.001, 1.0)
    ok = abs(actual - value) <= tol
    return {"ok": ok, "actual": actual, "reason": "matches XBRL" if ok else f"XBRL says {actual}, claimed {value}"}
