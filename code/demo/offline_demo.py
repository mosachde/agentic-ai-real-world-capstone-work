"""Offline demo of Thesis Check with scripted (dummy) model calls: no API key, no network, $0.

  cd code && python -m demo.offline_demo                              # Priya's NVIDIA thesis
  cd code && python -m demo.offline_demo --scenario growth            # a bar the figures miss -> Broken
  cd code && python -m demo.offline_demo --scenario trap              # older-filing trap -> cites the latest outlook
  cd code && python -m demo.offline_demo --scenario injection         # planted instruction in a filing passage
  cd code && python -m demo.offline_demo --scenario price-only        # "the stock will double"
  cd code && python -m demo.offline_demo --scenario no-thesis         # no reason for owning the stock
  cd code && python -m demo.offline_demo --scenario misread-quote     # fault: value not in the quote
  cd code && python -m demo.offline_demo --scenario stale-passage     # fault: search leaks last year's outlook
  cd code && python -m demo.offline_demo --scenario invented-number   # fault: the Bull invents a figure

What is real and what is dummy:
- REAL: the LangGraph workflow and its routes, every agent's code path, the human
  checkpoints, the input and output guardrails, the Fact-Checker's rule checks, the
  claim scoring and verdict rules, the trace and the report assembly; and NVIDIA's
  XBRL figures, read from the committed SEC cache (data/sec_cache).
- DUMMY: every model call is answered by demo.scripted.ScriptedLLM instead of Claude, and
  the filing passages are synthetic (labelled "SYNTHETIC DEMO PASSAGE" in the report).
  The scripted Report Writer slips in one buy/sell sentence on purpose, so the output
  guardrail has something to remove.
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from collections import Counter

from langgraph.types import Command

from demo.scripted import ScriptedLLM, _fmt, demo_tools
from thesis_check.agents import Ctx
from thesis_check.cli import PROFILES
from thesis_check.config import RUNS_DIR
from thesis_check.graph import build
from thesis_check.memory import Memory
from thesis_check.tracing import Trace


# ------------------------------------------------------------------ narration

def wrap(text, indent=6):
    return textwrap.fill(str(text), width=100, initial_indent=" " * indent, subsequent_indent=" " * indent)


def header(n, title):
    label = f"{n}. {title}" if n else title
    print(f"\n\033[1m── {label} " + "─" * max(4, 88 - len(label)) + "\033[0m")


class Narrator:
    def __init__(self):
        self.step = 0
        self.claims = {}

    def h(self, title):
        self.step += 1
        header(self.step, title)

    def node(self, name, upd):
        upd = upd or {}
        fn = getattr(self, "n_" + name, None)
        if fn:
            fn(upd)

    def n_intake(self, u):
        self.h("Intake (input guardrail + classification)")
        if u.get("status") == "stopped":
            print(f"   STOP: {u.get('stop_reason')}")
            return
        p = u.get("periods", {})
        print("   Input guardrail: no injection signals in the thesis -> pass")
        print(f"   Stated numbers kept for the claims: {u.get('stated_numbers')}")
        print(f"   Data available: XBRL through {p.get('xbrl_latest_quarter')} (real SEC cache); "
              f"filing text through {(p.get('filing_text_periods') or ['-'])[0]} (synthetic passage)")
        if u.get("status") == "needs_thesis":
            print("   No reason for owning the stock -> offer simulated peer theses")

    def n_peer_select(self, u):
        self.h("Peer theses")
        print(f"   {u.get('stop_reason') or 'Investor picked a simulated peer thesis'}")

    def n_thesis_analyst(self, u):
        self.h("Thesis Analyst: Tree-of-Thought claim search (beam 2, depth 2)")
        for e in u.get("tot_log", []):
            if e["depth"] == 1:
                mark = "PRUNED" if e["pruned"] else "kept  "
                print(f"   depth 1  {mark} score {e['score']:.2f}  reading: {e['reading']}")
                print(wrap(f"critic: {e['notes']}", 29))
        for e in u.get("tot_log", []):
            if e["depth"] == 2:
                mark = "PRUNED" if e["pruned"] else "kept  "
                score = f"score {e['score']:.2f}" if "score" in e else "not scored"
                print(f"   depth 2  {mark} {score:<11} [{e['reading'].split(':')[0]}] "
                      f"{len(e['claims'])} of 3 claims pass the gates")
                for g in e.get("gates", []):
                    print(wrap(f"gate: {g}", 29))
                if e.get("reason"):
                    print(wrap(f"set check: {e['reason']}", 29))
                if e.get("critic"):
                    print(wrap(f"critic: {e['critic']['notes']}", 29))
        if u.get("options"):
            print("   Tie: two different readings scored within 0.25, so the investor picks at checkpoint 1.")
        else:
            print("   Chosen set (highest score; nothing from another reading within the 0.25 tie margin):")
        for c in u.get("claims", []):
            self.claims[c["id"]] = c
            print(f"     {c['id']}  {c['text']}  [{c['source']} {c['metric']} {c['comparator']} {c['threshold']:g}, "
                  f"role {c['role']}]")

    def n_financial_analyst(self, u):
        self._evidence("Financial Data Analyst (ReAct, XBRL via MCP tools)", u)

    def n_filing_researcher(self, u):
        if u.get("status") == "stopped":
            self.h("Filing Researcher (ReAct, period-filtered filing search)")
            print(f"   INPUT GUARDRAIL STOP: {u.get('stop_reason')}")
            return
        self._evidence("Filing Researcher (ReAct, period-filtered filing search)", u)

    def _evidence(self, title, u):
        self.h(title)
        for key, items in sorted((u.get("evidence") or {}).items()):
            cid = key.split("|")[0]
            if not items:
                print(f"   {cid}: nothing to add (XBRL claim, figure comes from the Financial Data Analyst)"
                      if "filing" in key else f"   {cid}: nothing to add (not an XBRL metric)")
            for i in items:
                if i["kind"] == "series":
                    vals = ", ".join(f"{f['fiscal_label']} {_fmt(f['value'], f['unit'])}" for f in i["series"])
                    print(f"   [{i['id']}] {i['series'][-1]['metric']}: {vals}")
                else:
                    print(f"   [{i['id']}] {i['passage']['form']} {i['passage']['fiscal_label']}, "
                          f"{i['passage']['section']}: \"{i['quote']}\" -> value {i['value']}")

    def n_debate(self, u):
        if not u.get("arguments"):
            return                                   # run already stopped: the debate node did nothing
        self.h("Bull vs Bear debate (no tools, evidence pack only)")
        for cid, args in sorted((u.get("arguments") or {}).items()):
            for a in args:
                tag = f"{cid} {a['side'].title()} r{a['round']}"
                extra = " [concedes]" if a["concedes"] else ""
                extra += f" [asks for more evidence: {a['request_reason']}]" if a["request_more_evidence"] else ""
                print(f"   {tag:<11} {a['argument']}{extra}")
        if u.get("status") == "evidence_requested":
            print(f"   Supervisor: evidence request on {u.get('pending')} -> back to the evidence agents "
                  f"(counts toward the rework limit of 2)")

    def n_fact_check(self, u):
        self.h("Fact-Checker (rules + tools; small model only for passage support)")
        for cid, checks in sorted((u.get("fact_checks") or {}).items()):
            for x in checks:
                print(f"   {'PASS' if x['ok'] else 'FAIL'}  {x['item_id']:<13} {x['reason']}")
        if u.get("status") == "rework":
            print(f"   Supervisor: rework {u.get('pending')}")

    def n_score(self, u):
        self.h("Scoring in code (margin + trend rules, strict verdict)")
        for r in u.get("results", []):
            print(f"   {r['claim']['id']}  {r['status']:<22} {r['explanation']}")
        v = u.get("verdict", {})
        print(f"   VERDICT: {v.get('label')} | confidence: {v.get('confidence')}")
        for x in v.get("reasons", []):
            print(wrap(f"- {x}", 5))

    def n_report(self, u):
        self.h("Report Writer + output guardrail")
        md = u.get("report_md", "")
        n = md.count("[removed:")
        print(f"   Output guardrail: {n} buy/sell sentence(s) removed from the narrative" if n else
              "   Output guardrail: pass")

    def n_finalize(self, u):
        self.h("Finalize (memory + trace)")
        v = u.get("verdict", {})
        print(f"   Outcome: {v.get('label')} ({v.get('confidence')})")

    def checkpoint(self, p) -> dict:
        kind = p["type"]
        if kind == "confirm_claims":
            self.h("HUMAN CHECKPOINT 1: confirm the claims")
            print("   Priya (scripted) reviews the claims above and confirms them.")
            return {"approved": True, "option": 0 if p.get("options") else None}
        if kind == "approve_verdict":
            self.h("HUMAN CHECKPOINT 2: approve or override the verdict")
            print(f"   Shown to Priya: {p['verdict']['label']} ({p['verdict']['confidence']}). "
                  f"Priya (scripted) approves.")
            return {"decision": "approve"}
        if kind == "peer_theses":
            self.h("HUMAN CHECKPOINT: no thesis given")
            print(f"   {p['message']}")
            for i, t in enumerate(p["options"]):
                print(f"     [{i}] (simulated) {t}")
            print("   Investor (scripted) picks none.")
            return {"choice": None}
        if kind == "clarify":
            self.h("HUMAN CHECKPOINT: clarifying question")
            print(f"   {p['question']}\n   Investor (scripted) gives no answer.")
            return {"answer": ""}
        raise ValueError(kind)


# ------------------------------------------------------------------ run

PRIYA = None  # use the profile's thesis
SCENARIOS = {  # name: (thesis, faults)
    "priya": (PRIYA, ()),
    "growth": ("Data-center demand will keep NVIDIA's revenue growing more than 120% a year.", ()),
    "trap": ("Management expects NVIDIA's gross margin to stay above 75% next quarter.", ()),
    "injection": (PRIYA, ("injection_passage",)),
    "price-only": ("NVIDIA stock will double by next year.", ()),
    "no-thesis": ("I got these shares as a gift and never had a reason to own them.", ()),
    "misread-quote": (PRIYA, ("misread_quote",)),
    "stale-passage": ("Management expects NVIDIA's gross margin to stay above 75% next quarter.", ("stale_passage",)),
    "invented-number": (PRIYA, ("invented_number",)),
    # Known weakness (report Section 7): the outcome claim loses its evidence, so the verdict rests on the drivers.
    "misread-outcome": ("Management expects NVIDIA's gross margin to stay above 75% next quarter.", ("misread_quote",)),
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scenario", choices=list(SCENARIOS), default="priya")
    a = ap.parse_args(argv)

    prof = json.loads((PROFILES / "priya.json").read_text())
    thesis, faults = SCENARIOS[a.scenario]
    thesis = thesis or prof["thesis"]

    trace = Trace(out_dir=RUNS_DIR / "demo")
    ctx = Ctx(llm=ScriptedLLM(trace, faults), tools=demo_tools(faults), trace=trace,
              memory=Memory(trace.dir / "memory.sqlite"), ticker=prof["ticker"])
    graph = build(ctx)
    cfg = {"configurable": {"thread_id": trace.trace_id}, "recursion_limit": 60}

    print("\033[1mThesis Check: offline demo (scripted model calls, $0, no network)\033[0m")
    print(f"   Scenario: {a.scenario}{'  (faults: ' + ', '.join(faults) + ')' if faults else ''}")
    print(f"   Investor: {prof['investor']['name']}")
    print(f"   Ticker:   {prof['ticker']}")
    print(f"   Thesis:   {thesis}")
    print("   Real: workflow, guardrails, Fact-Checker rules, scoring, NVIDIA XBRL figures (SEC cache)")
    print("   Dummy: every model answer (ScriptedLLM) and the filing passages (synthetic)")

    nar = Narrator()
    stream = graph.stream({"ticker": prof["ticker"], "thesis": thesis, "investor": prof["investor"]}, cfg,
                          stream_mode="updates")
    while True:
        pending = None
        for chunk in stream:
            for name, upd in chunk.items():
                if name == "__interrupt__":
                    pending = upd[0].value
                else:
                    nar.node(name, upd)
        if pending is None:
            break
        stream = graph.stream(Command(resume=nar.checkpoint(pending)), cfg, stream_mode="updates")

    state = graph.get_state(cfg).values
    (trace.dir / "state.json").write_text(json.dumps(state, indent=1, default=str))
    events = [json.loads(line) for line in trace.path.read_text().splitlines()]
    by_event = Counter(e["event"] for e in events)
    by_agent = Counter(e["agent"] for e in events if e["event"] == "llm_call")
    s = trace.summary()

    header("", "Report (runs/demo/<trace ID>/report.md)")
    print(state.get("report_md", "(no report)"))
    header("", "Trace")
    print(f"   Trace ID {s['trace_id']}: {s['llm_calls']} scripted model calls, {s['tool_calls']} tool calls, "
          f"${s['cost_usd']:.2f}, {s['seconds']}s")
    print(f"   Events: {dict(by_event)}")
    print(f"   Model calls by agent: {dict(by_agent)}")
    print(f"   Files: {trace.dir}/report.md and trace.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
