"""Command-line interface.

  python -m thesis_check.cli ingest NVDA            # download + cache filings, build the index
  python -m thesis_check.cli index NVDA             # rebuild the index from the cached filings
  python -m thesis_check.cli run --profile priya    # interactive run (you approve claims and verdict)
  python -m thesis_check.cli run --profile priya --auto-approve --mode replay   # scripted, no API key
  python -m thesis_check.cli graph                  # print the agent graph (Mermaid)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import CODE_DIR

PROFILES = CODE_DIR / "profiles"


def _print_claims(claims):
    for c in claims:
        test = f"{c['comparator']} {c['threshold']:g}{'%' if c['unit'] == '%' else ' USD'}"
        print(f"  {c['id']}. {c['text']}\n      [{c['source']}: {c['metric']} {test}, {c['period']}, role {c['role']}]")


def interactive_approver(payload: dict) -> dict:
    kind = payload["type"]
    print()
    if kind == "peer_theses":
        print(payload["message"])
        for i, t in enumerate(payload["options"]):
            print(f"  [{i}] (simulated) {t}")
        ans = input("Pick a number, or press Enter for none: ").strip()
        return {"choice": int(ans) if ans.isdigit() else None}
    if kind == "clarify":
        print(payload["question"])
        return {"answer": input("> ").strip()}
    if kind == "confirm_claims":
        if payload.get("options"):
            print("Two readings of your thesis scored within the tie margin. Pick one:")
            for i, o in enumerate(payload["options"]):
                print(f"\n  Option [{i}] reading: {o['reading']} (score {o['score']})")
                _print_claims(o["claims"])
            ans = input("\nOption number (Enter = 0), or 'n' to stop: ").strip().lower()
            if ans == "n":
                return {"approved": False}
            return {"approved": True, "option": int(ans) if ans.isdigit() else 0}
        print("Thesis Check will test these claims:")
        _print_claims(payload["claims"])
        return {"approved": input("\nConfirm these claims? [Y/n] ").strip().lower() != "n"}
    if kind == "approve_verdict":
        v = payload["verdict"]
        print(f"Verdict: {v['label']} ({v['confidence']}). Report: {payload['report_path']}")
        for r in v["reasons"]:
            print(f"  - {r}")
        ans = input("Approve [a] or override [o]? ").strip().lower()
        if ans.startswith("o"):
            to = input("Your verdict (Intact / Weakening / Broken): ").strip()
            return {"decision": "override", "override_to": to, "note": input("Why? ").strip()}
        return {"decision": "approve"}
    raise ValueError(kind)


def auto_approver(pick_peer=None):
    def approve(payload: dict) -> dict:
        kind = payload["type"]
        print(f"[auto-approve] {kind}")
        if kind == "peer_theses":
            return {"choice": pick_peer}
        if kind == "clarify":
            return {"answer": ""}
        if kind == "confirm_claims":
            _print_claims(payload["claims"])
            return {"approved": True, "option": 0 if payload.get("options") else None}
        return {"decision": "approve"}
    return approve


def run_check(ticker: str, thesis: str, investor: dict, approver, mode: str = None, cassette: str = "default",
              memory: bool = True, tools=None, out_dir: Path = None, llm_factory=None) -> dict:
    """Run one thesis check end to end. Returns the final state plus trace summary.

    `llm_factory(trace)` replaces Claude with another model client (the scripted evaluation uses this).
    """
    from .agents import Ctx
    from .graph import build, run
    from .llm import LLM, BudgetExceeded, LLMRefusal
    from .memory import Memory
    from .tools import McpTools
    from .tracing import Trace

    trace = Trace(out_dir=out_dir)
    own_tools = tools is None
    tools = tools or McpTools()
    try:
        llm = llm_factory(trace) if llm_factory else LLM(trace, cassette=cassette, mode=mode)
        ctx = Ctx(llm=llm, tools=tools, trace=trace, memory=(Memory(trace.dir / "memory.sqlite") if memory == "run"
                                                               else Memory() if memory else None), ticker=ticker.upper())
        graph = build(ctx)
        trace.log("config", cassette=cassette)
        try:
            state = run(graph, {"ticker": ticker.upper(), "thesis": thesis, "investor": investor}, approver,
                        thread_id=trace.trace_id)
        except (BudgetExceeded, LLMRefusal) as e:
            # Fail safely: stop, log, and hand the run to a person (Module 6 playbook).
            reason = f"{type(e).__name__}: {e}"
            trace.log("run_end", verdict="Stopped for review", reason=reason, **trace.summary())
            (trace.dir / "report.md").write_text(
                f"# Thesis Check: {ticker.upper()}\n\n**Outcome:** Stopped for review  \n**Reason:** {reason}  \n"
                f"**Trace ID:** `{trace.trace_id}`\n\nNo verdict was issued.\n")
            state = {"verdict": {"label": "Stopped for review", "confidence": "Needs review", "reasons": [reason]},
                     "stop_reason": reason}
    finally:
        if own_tools:
            tools.close()
    (trace.dir / "state.json").write_text(json.dumps({k: v for k, v in state.items() if not k.startswith("__")},
                                                     indent=1, default=str))
    state["trace"] = trace.summary()
    state["run_dir"] = str(trace.dir)
    return state


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="thesis-check")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_ing = sub.add_parser("ingest", help="download filings and build the index")
    p_ing.add_argument("ticker")
    p_ing.add_argument("--years", type=int, default=2)
    p_idx = sub.add_parser("index", help="rebuild the index from cached filings")
    p_idx.add_argument("ticker")
    p_run = sub.add_parser("run", help="run a thesis check")
    p_run.add_argument("--profile", help="profile name in code/profiles (e.g. priya)")
    p_run.add_argument("--ticker")
    p_run.add_argument("--thesis")
    p_run.add_argument("--auto-approve", action="store_true")
    p_run.add_argument("--pick-peer", type=int, default=None)
    p_run.add_argument("--mode", choices=["auto", "live", "replay"], default=None)
    p_run.add_argument("--cassette", default=None, help="replay file name in data/replay (default: profile or 'default')")
    sub.add_parser("graph", help="print the agent graph as Mermaid")
    a = ap.parse_args(argv)

    if a.cmd == "ingest":
        from . import filings, sec_data
        sec_data.company_facts(a.ticker, refresh=True)
        sec_data.submissions(a.ticker, refresh=True)
        filings.ingest(a.ticker, a.years)
        print(f"indexed {filings.build_index(a.ticker)} chunks")
        return 0
    if a.cmd == "index":
        from . import filings
        print(f"indexed {filings.build_index(a.ticker)} chunks")
        return 0
    if a.cmd == "graph":
        from .agents import Ctx
        from .graph import build
        print(build(Ctx(llm=None, tools=None, trace=None, memory=None, ticker="X")).get_graph().draw_mermaid())
        return 0

    profile = {}
    if a.profile:
        profile = json.loads((PROFILES / f"{a.profile}.json").read_text())
    ticker = a.ticker or profile.get("ticker")
    thesis = a.thesis or profile.get("thesis")
    if not ticker or not thesis:
        ap.error("give --profile, or --ticker and --thesis")
    investor = profile.get("investor", {"name": "Investor", "description": ""})
    from . import filings
    if not filings.index_ready(ticker):
        print(f"Building the filing index for {ticker} from the cache (first run only)...")
        filings.build_index(ticker, log=lambda *_: None)
    approver = auto_approver(a.pick_peer) if a.auto_approve else interactive_approver
    state = run_check(ticker, thesis, investor, approver, mode=a.mode, cassette=a.cassette or a.profile or "default")
    v = state.get("verdict", {})
    print(f"\nVerdict: {v.get('label')} ({v.get('confidence')})")
    print(f"Report:  {state['run_dir']}/report.md")
    print(f"Trace:   {state['run_dir']}/trace.jsonl")
    t = state["trace"]
    print(f"Cost:    ${t['cost_usd']:.2f} | {t['llm_calls']} LLM calls | {t['tool_calls']} tool calls | {t['seconds']}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
