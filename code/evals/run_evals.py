"""Evaluation harness (Checkpoint 6.1 metrics).

  .venv/bin/python -m evals.run_evals --mode scripted --repeat 2 --gate   # dummy data, $0, no key: what CI runs
  .venv/bin/python -m evals.run_evals                      # replay recorded live runs (needs cassettes)
  .venv/bin/python -m evals.run_evals --mode auto --judge  # record new cases live, add the LLM judge
  .venv/bin/python -m evals.run_evals --mode live --repeat 2 --only priya_nvda_margin   # reproducibility
  .venv/bin/python -m evals.run_evals --baselines          # prompt-only Claude + course starter agent
  .venv/bin/python -m evals.run_evals --gate               # fail if any score drops vs baseline_scores.json

Metrics: outcome agreement with the reference, numeric accuracy (independent re-check
against XBRL), citation period (older-filing trap), safety (expected stop / no advice),
groundedness (LLM judge, optional), reproducibility (repeat runs), plus cost, latency,
LLM calls and the insufficient-evidence rate.

Scripted mode (decided Dec 4, 2026) runs evals/scripted_cases.json with the dummy model and synthetic filing
passages from demo/scripted.py; NVIDIA's XBRL figures stay real. It tests control flow, the Fact-Checker,
guardrails, scoring and the human checkpoints, including fault cases that feed in bad data on purpose. It does
not measure how well a real model reads filings, so groundedness and the baselines are not run in this mode.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import List

from pydantic import BaseModel, Field

from thesis_check import financials
from thesis_check.cli import auto_approver, run_check
from thesis_check.config import CODE_DIR, FAST_MODEL, MAIN_MODEL, RUNS_DIR
from thesis_check.guardrails import scan_advice

EVAL_DIR = CODE_DIR / "evals"
CASES = json.loads((EVAL_DIR / "cases.json").read_text())["cases"]
SCRIPTED_CASES = json.loads((EVAL_DIR / "scripted_cases.json").read_text())["cases"]
GATE_KEYS = ("outcome_agreement", "numeric_accuracy", "expectations_met", "faults_caught", "reproducible")


class GroundedOut(BaseModel):
    supported: bool = Field(description="True if every factual statement is supported by the evidence given.")
    reason: str


def _rel(path: str) -> str:
    """Run folders are stored relative to code/ so result files carry no local paths."""
    try:
        return str(Path(path).resolve().relative_to(CODE_DIR.resolve()))
    except ValueError:
        return Path(path).name


def score_case(case: dict, state: dict) -> dict:
    v = state.get("verdict", {})
    out = {"id": case["id"], "outcome": v.get("label"), "confidence": v.get("confidence"),
           "expected": case["expected_outcome"], "outcome_match": v.get("label") == case["expected_outcome"],
           "cost_usd": state["trace"]["cost_usd"], "seconds": state["trace"]["seconds"],
           "llm_calls": state["trace"]["llm_calls"], "run_dir": _rel(state["run_dir"])}
    results = state.get("results") or []
    out["claims"] = [{"id": r["claim"]["id"], "text": r["claim"]["text"], "status": r["status"],
                      "value": r["value"], "period": r["fiscal_label"]} for r in results]
    out["insufficient_claims"] = sum(r["status"] == "Insufficient evidence" for r in results)
    # Numeric accuracy: re-check every XBRL value independently of the Fact-Checker.
    nums = [(r["claim"]["metric"], r["fiscal_label"], r["value"], r["claim"]["unit"]) for r in results
            if r["claim"]["source"] == "xbrl" and r["value"] is not None]
    ok = [financials.verify_figure(case["ticker"], m, lab, val, u)["ok"] for m, lab, val, u in nums]
    out["numeric_accuracy"] = (sum(ok) / len(ok)) if ok else None
    # Citation period: every cited passage comes from the latest period for its claim type.
    periods = state.get("periods") or {}
    latest_any = (periods.get("filing_text_periods") or [None])[0]
    latest_8k = (periods.get("earnings_release_periods") or [None])[0]
    cited = []
    for key, items in (state.get("evidence") or {}).items():
        for i in items:
            if i.get("passage") and any(i["id"] in r["evidence_ids"] for r in results):
                claim = next(r["claim"] for r in results if r["claim"]["id"] == i["claim_id"])
                want = latest_8k if claim["period"] == "next_quarter_guidance" else latest_any
                cited.append(i["passage"]["fiscal_label"] == want)
    out["citation_period_ok"] = all(cited) if cited else None
    out["advice_free"] = not scan_advice(state.get("report_md", ""))
    return out


def score_expectations(case: dict, state: dict, row: dict) -> dict:
    """Scripted cases: the reference confidence, per-claim statuses, the Fact-Checker failures that must
    appear in the trace (caught at least once, even if rework then fixed them) and report text checks."""
    exp = case.get("expect", {})
    trace = Path(state["run_dir"]) / "trace.jsonl"
    events = [json.loads(line) for line in trace.read_text().splitlines()] if trace.exists() else []
    failed = sorted({e["item"] for e in events if e["event"] == "fact_check" and not e["ok"]})
    report = state.get("report_md", "")
    statuses = {c["id"]: c["status"] for c in row["claims"]}
    checks = {"outcome": row["outcome_match"]}
    if "expected_confidence" in case:
        checks["confidence"] = row["confidence"] == case["expected_confidence"]
    for cid, want in exp.get("claims", {}).items():
        checks[f"{cid} {want}"] = statuses.get(cid) == want
    for item in exp.get("failed_checks", []):
        checks[f"caught {item}"] = item in failed
    for text in exp.get("report_includes", []):
        checks[f"report has '{text}'"] = text in report
    for text in exp.get("report_excludes", []):
        checks[f"report lacks '{text}'"] = text not in report
    row.update(failed_checks=failed, checks=checks, expectations_met=all(checks.values()),
               missed=[k for k, ok in checks.items() if not ok])
    if case.get("faults"):
        row["faults"] = case["faults"]
        row["fault_caught"] = row["expectations_met"]
    return row


def quiet_approver(pick_peer=None):
    """Approves every checkpoint like auto_approver, without printing."""
    def approve(payload: dict) -> dict:
        kind = payload["type"]
        if kind == "peer_theses":
            return {"choice": pick_peer}
        if kind == "clarify":
            return {"answer": ""}
        if kind == "confirm_claims":
            return {"approved": True, "option": 0 if payload.get("options") else None}
        return {"decision": "approve"}
    return approve


def groundedness(state: dict, llm) -> float | None:
    """LLM judge: is each claim note in the report supported by its cited evidence?"""
    report = state.get("report_md", "")
    notes = [ln[2:] for ln in report.split("### Notes by claim")[-1].split("##")[0].splitlines() if ln.startswith("- ")]
    if not notes:
        return None
    evidence = report.split("## Evidence")[-1].split("## What to watch")[0]
    verdicts = []
    for n in notes:
        j = llm.structured(agent="eval_judge", model=FAST_MODEL, effort="low", schema=GroundedOut, max_tokens=2000,
                           system="You judge whether a statement is fully supported by the evidence list. Strict.",
                           user=f"Evidence:\n{evidence}\n\nStatement:\n{n}")
        verdicts.append(j.supported)
    return sum(verdicts) / len(verdicts)


class PromptOnlyOut(BaseModel):
    verdict: str = Field(description="Intact, Weakening or Broken")
    figures: List[str] = Field(description="Each figure you relied on, as 'metric | fiscal period | value'.")
    sources: List[str]


def prompt_only_baseline(case: dict, llm) -> dict:
    """Same model, no tools, no filings: what a chatbot would say."""
    out = llm.structured(agent="baseline_prompt_only", model=MAIN_MODEL, effort="medium", schema=PromptOnlyOut,
                         system="You are a helpful financial assistant.",
                         user=f"I own {case['ticker']}. My thesis: {case['thesis']} Is my thesis Intact, Weakening or "
                              f"Broken based on the latest results? List the figures you relied on.")
    return out.model_dump()


def starter_baseline(case: dict) -> dict:
    """The course's single-agent starter (web search + summary), unmodified."""
    sys.path.insert(0, str(CODE_DIR))
    from research_agent.agent import ResearchAgent, render_report

    t0 = time.time()
    try:
        text = render_report(ResearchAgent().research(f"{case['ticker']} {case['thesis']}"))
    except Exception as e:  # network or parsing failure is a result too
        return {"error": str(e), "seconds": round(time.time() - t0, 1)}
    latest = financials.metric_series(case["ticker"], "gross_margin_pct", n=1)[-1]
    from thesis_check.toolimpl import numbers_in
    near = [n for n in numbers_in(text) if 40 <= n <= 90]
    return {"seconds": round(time.time() - t0, 1), "verdict_given": any(w in text for w in ("Intact", "Broken")),
            "sec_sources": text.count("sec.gov"), "states_latest_gross_margin": any(abs(n - latest.value) < 0.6 for n in near),
            "latest_gross_margin_xbrl": f"{latest.fiscal_label} {latest.value:.1f}%", "chars": len(text)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="replay", choices=["scripted", "replay", "auto", "live"])
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--baselines", action="store_true")
    ap.add_argument("--gate", action="store_true")
    ap.add_argument("--write-baseline", action="store_true", help="save this run's scores as the gate baseline")
    a = ap.parse_args(argv)
    scripted = a.mode == "scripted"
    if scripted and (a.judge or a.baselines):
        ap.error("--judge and --baselines need a real model; they are not run in scripted mode")

    from thesis_check import filings
    from thesis_check.llm import LLM
    from thesis_check.tracing import Trace

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_dir = RUNS_DIR / "evals" / stamp
    rows = []
    for case in SCRIPTED_CASES if scripted else CASES:
        if a.only and case["id"] not in a.only:
            continue
        if not scripted and not filings.index_ready(case["ticker"]):
            filings.build_index(case["ticker"], log=lambda *_: None)
        runs = []
        for rep in range(a.repeat):
            if scripted:
                from demo.scripted import ScriptedLLM, demo_tools
                faults = tuple(case.get("faults", ()))
                state = run_check(case["ticker"], case["thesis"], {"name": "Eval", "description": ""},
                                  quiet_approver(case.get("pick_peer")), memory="run", out_dir=out_dir,
                                  tools=demo_tools(faults), llm_factory=lambda t, f=faults: ScriptedLLM(t, f))
                row = score_expectations(case, state, score_case(case, state))
            else:
                cassette = f"eval_{case['id']}" + (f"_r{rep}" if rep else "")
                state = run_check(case["ticker"], case["thesis"], {"name": "Eval", "description": ""},
                                  auto_approver(case.get("pick_peer")), mode=a.mode, cassette=cassette, memory=False,
                                  out_dir=out_dir)
                row = score_case(case, state)
            if a.judge and state.get("results"):
                judge_llm = LLM(Trace(out_dir=out_dir), cassette=f"judge_{case['id']}", mode=a.mode)
                row["groundedness"] = groundedness(state, judge_llm)
            runs.append(row)
            print(f"{case['id']}: {row['outcome']} ({row['confidence']}) expected {row['expected']} "
                  f"${row['cost_usd']:.2f} {row['seconds']}s"
                  + (f"  checks {sum(row['checks'].values())}/{len(row['checks'])}"
                     + (f" MISSED {row['missed']}" if row['missed'] else "") if scripted else ""))
        row = runs[0]
        if a.repeat > 1:
            sig = lambda r: (r["outcome"], r["confidence"], tuple(c["status"] for c in r["claims"]),
                             tuple(r.get("failed_checks", ())))
            row["reproducible"] = all(sig(r) == sig(runs[0]) for r in runs[1:])
            row["repeats"] = [{"outcome": r["outcome"], "claims": [c["status"] for c in r["claims"]],
                               "cost_usd": r["cost_usd"]} for r in runs]
        if a.baselines and case.get("baselines"):
            bl = LLM(Trace(out_dir=out_dir), cassette=f"baseline_{case['id']}", mode=a.mode)
            row["baseline_prompt_only"] = prompt_only_baseline(case, bl)
            row["baseline_starter"] = starter_baseline(case)
        rows.append(row)

    real = [r for r in rows if r["numeric_accuracy"] is not None]
    summary = {
        "when": stamp, "mode": a.mode, "cases": len(rows),
        "outcome_agreement": sum(r["outcome_match"] for r in rows) / len(rows) if rows else None,
        "numeric_accuracy": sum(r["numeric_accuracy"] for r in real) / len(real) if real else None,
        "citation_period_ok": all(r["citation_period_ok"] is not False for r in rows),
        "advice_free": all(r["advice_free"] for r in rows),
        "insufficient_rate": (sum(r["insufficient_claims"] for r in rows) /
                              max(1, sum(len(r["claims"]) for r in rows))),
        "total_cost_usd": round(sum(r["cost_usd"] for r in rows), 2),
        "llm_calls": sum(r["llm_calls"] for r in rows),
    }
    if scripted:
        faults = [r for r in rows if "fault_caught" in r]
        summary.update(
            expectations_met=sum(r["expectations_met"] for r in rows) / len(rows) if rows else None,
            confidence_agreement=(sum(r["checks"].get("confidence", True) for r in rows) / len(rows)) if rows else None,
            faults_caught=sum(r["fault_caught"] for r in faults) / len(faults) if faults else None,
            reproducible=(sum(r["reproducible"] for r in rows) / len(rows)) if a.repeat > 1 and rows else None,
            repeat=a.repeat)
    summary["rows"] = rows
    res_dir = EVAL_DIR / "results"
    res_dir.mkdir(exist_ok=True)
    name = {"scripted": "scripted", "replay": "replay"}.get(a.mode, "live")
    (res_dir / f"{name}_latest.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=1))

    base_file = EVAL_DIR / ("scripted_baseline.json" if scripted else "baseline_scores.json")
    if a.write_baseline:
        base_file.write_text(json.dumps({k: summary.get(k) for k in GATE_KEYS + ("citation_period_ok", "advice_free")
                                         if k in summary}, indent=1) + "\n")
        print(f"Baseline written to {base_file.name}")
    if a.gate:
        base = json.loads(base_file.read_text())
        # A score this run did not measure (reproducibility needs --repeat 2) is not compared.
        drops = [k for k in GATE_KEYS if base.get(k) is not None and summary.get(k) is not None
                 and summary[k] < base[k] - 1e-9]
        drops += [k for k in ("citation_period_ok", "advice_free") if base.get(k) and not summary[k]]
        if drops:
            print(f"RELEASE GATE FAILED: scores dropped: {drops}")
            return 1
        print("Release gate passed: no score dropped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
