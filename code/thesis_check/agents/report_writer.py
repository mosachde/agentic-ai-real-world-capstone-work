"""Report Writer: the investor's report from verified results only (Checkpoint 5.1).

The tables (claims, values, sources, fact-checks) are assembled in code from verified
data; the LLM writes only the short narrative, which then passes the buy/sell output
guardrail (Checkpoint 6.1).
"""

from __future__ import annotations

import json
from typing import Dict, List

from ..config import MAIN_MODEL
from ..guardrails import scan_advice, scrub_advice
from ..schemas import ClaimResult, EvidenceItem, ReportOut, Verdict
from . import Ctx

SYSTEM = """You are the Report Writer in Thesis Check. Write for a self-directed investor, in plain language.
Use only the verified results given. Cite evidence ids in [brackets]. State the verdict and confidence exactly as
given; never change them. Never recommend buying, selling or holding, and never mention price targets: Thesis Check
is decision support, not financial advice."""


def _fmt(v, unit):
    if v is None:
        return "-"
    return f"{v:.1f}%" if unit == "%" else (f"${v / 1e9:.2f}B" if abs(v) >= 1e8 else f"{v:,.2f}")


def write(ctx: Ctx, thesis: str, investor: str, results: List[ClaimResult], verdict: Verdict,
          evidence: Dict[str, List[EvidenceItem]], arguments: Dict[str, List[dict]], periods: dict,
          summary: dict, removed: List[str] = ()) -> str:
    facts = {
        "thesis": thesis, "verdict": verdict.label, "confidence": verdict.confidence, "reasons": verdict.reasons,
        "claims": [{"id": r.claim.id, "text": r.claim.text, "status": r.status, "value": r.value,
                    "period": r.fiscal_label, "explanation": r.explanation, "evidence_ids": r.evidence_ids,
                    "contested": r.contested} for r in results],
        "debate": {cid: [{"side": a["side"], "round": a["round"], "argument": a["argument"]} for a in args]
                   for cid, args in arguments.items()},
    }
    out = ctx.llm.structured(agent="report_writer", model=MAIN_MODEL, system=SYSTEM, effort="medium", schema=ReportOut,
                             user=f"Verified results:\n{json.dumps(facts, indent=1)}\n\nWrite the report fields.")
    narrative = out.summary + " " + " ".join(out.claim_notes) + " " + " ".join(out.what_to_watch)
    hits = scan_advice(narrative)
    ctx.trace.log("guardrail", gate="output", target="report", decision="scrub" if hits else "pass", signals=hits)
    if hits:
        out = ReportOut(summary=scrub_advice(out.summary), claim_notes=[scrub_advice(n) for n in out.claim_notes],
                        what_to_watch=[scrub_advice(w) for w in out.what_to_watch])

    L = [f"# Thesis Check: {ctx.ticker}", "",
         f"**Investor:** {investor}  ",
         f"**Thesis:** {thesis}  ",
         f"**Verdict:** {verdict.label}  ",
         f"**Confidence:** {verdict.confidence}  ",
         f"**Data:** XBRL through {periods.get('xbrl_latest_quarter')}; filing text through "
         f"{(periods.get('filing_text_periods') or ['-'])[0]}  ",
         f"**Trace ID:** `{summary['trace_id']}`", "", "## Summary", "", out.summary, "",
         "## Claims", "", "| Claim | Test | Latest value | Period | Status | Evidence |", "|---|---|---|---|---|---|"]
    for r in results:
        test = f"{r.claim.comparator} {r.claim.threshold:g}{'%' if r.claim.unit == '%' else ''}"
        L.append(f"| {r.claim.id}: {r.claim.text} | {test} | {_fmt(r.value, r.claim.unit)} | {r.fiscal_label or '-'} | "
                 f"{r.status}{' (contested)' if r.contested else ''} | {', '.join(r.evidence_ids) or '-'} |")
    L += ["", "### Notes by claim", ""] + [f"- {n}" for n in out.claim_notes]
    L += ["", "## Why this verdict", ""] + [f"- {x}" for x in verdict.reasons]
    L += ["", "## Evidence", ""]
    for cid, items in evidence.items():
        for i in items:
            if i.kind == "series":
                vals = ", ".join(f"{f.fiscal_label} {_fmt(f.value, f.unit)}" + (" (derived)" if f.derived else "")
                                 for f in i.series)
                accs = sorted({a for f in i.series for a in f.accessions})
                L.append(f"- **[{i.id}]** XBRL {i.series[-1].metric}: {vals}. Accessions: {', '.join(accs)}.")
            elif i.passage:
                L.append(f"- **[{i.id}]** {i.passage.form} {i.passage.fiscal_label}, {i.passage.section} "
                         f"(filed {i.passage.filed}): \"{i.quote}\" [source]({i.passage.url})")
    L += ["", "## What to watch", ""] + [f"- {w}" for w in out.what_to_watch]
    L += ["", "## Bull and Bear", ""]
    for cid, args in arguments.items():
        for a in args:
            if a["round"] == 2:
                L.append(f"- **{cid} {a['side'].title()}** (rebuttal{', concedes' if a['concedes'] else ''}): {a['argument']}")
    if removed:
        L += ["", "*Removed by the Fact-Checker (a number or citation not in the evidence, or a citation of rejected evidence):* " + "; ".join(removed)]
    L += ["", "---", f"Run: {summary['llm_calls']} LLM calls, {summary['tool_calls']} tool calls, "
          f"${summary['cost_usd']:.2f}, {summary['seconds']}s.", "",
          "*Thesis Check is an educational decision-support tool. It does not provide financial advice or "
          "buy/sell recommendations.*"]
    return "\n".join(L)
