"""The Supervisor: a LangGraph graph with fixed paths (Checkpoint 5.1).

intake -> [peer_select] -> thesis_analyst -> [clarify] -> confirm_claims (human)
  -> financial_analyst || filing_researcher -> debate -> fact_check
  -> (rework, at most 2 per claim) -> score -> report -> approve_verdict (human) -> finalize

No LLM chooses the route. Each node gets only its part of the run state. Human
checkpoints are LangGraph interrupts, so the investor's approvals are fixed steps that
no agent can skip.
"""

from __future__ import annotations

import json
from typing import Annotated, Callable, List, Optional, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .agents import Ctx
from .agents import advocates, evidence as ev, fact_checker, intake, report_writer, thesis_analyst
from .config import BUDGETS
from .guardrails import is_price_claim
from .schemas import Claim, ClaimResult, EvidenceItem
from .scoring import score_claim, thesis_verdict

EVIDENCE_NODES = ["financial_analyst", "filing_researcher"]


def merge(a: Optional[dict], b: Optional[dict]) -> dict:
    return {**(a or {}), **(b or {})}


def extend(a: Optional[list], b: Optional[list]) -> list:
    return (a or []) + (b or [])


class RunState(TypedDict, total=False):
    ticker: str
    thesis: str
    investor: dict
    status: str                      # running | stopped | done
    verdict_label: str               # set when a run stops early
    stop_reason: str
    stated_numbers: list
    periods: dict
    data_facts: dict
    clarification: str
    tot_log: list
    options: list
    claims: list
    thesis_id: int
    evidence: Annotated[dict, merge]
    pending: list
    notes: dict
    rework_used: dict
    requested: list
    arguments: Annotated[dict, merge]
    fact_checks: Annotated[dict, merge]
    failed_final: list
    results: list
    verdict: dict
    report_md: str
    decisions: Annotated[list, extend]


def _stop(label: str, reason: str) -> dict:
    return {"status": "stopped", "verdict_label": label, "stop_reason": reason}


def build(ctx: Ctx):
    tr = ctx.trace

    def node(name: str):
        def deco(fn: Callable):
            def wrapped(state: RunState):
                tr.log("node_start", node=name)
                out = fn(state)
                tr.log("node_end", node=name, keys=sorted((out or {}).keys()))
                return out
            return wrapped
        return deco

    def claims_of(state) -> List[Claim]:
        return [Claim(**c) for c in state.get("claims", [])]

    def evidence_of(state) -> dict:
        by_claim = {}
        for key, items in (state.get("evidence") or {}).items():
            cid = key.split("|")[0]
            by_claim.setdefault(cid, []).extend(EvidenceItem(**i) for i in items)
        return by_claim

    # ------------------------------------------------------------------ nodes
    @node("intake")
    def n_intake(state):
        tr.log("run_start", ticker=ctx.ticker, investor=state["investor"].get("name"),
               llm_mode=getattr(ctx.llm, "mode", None))
        hits = intake.check_injection(ctx, state["thesis"])
        if hits:
            return _stop("Stopped for review", f"Injected instructions found in the thesis: {hits}")
        info = intake.classify(ctx, ctx.ticker, state["thesis"])
        periods = ctx.call_tool("supervisor", "latest_periods", {"ticker": ctx.ticker})
        facts = ctx.memory.data_facts(ctx.ticker) if ctx.memory else {}
        out = {"status": "running", "stated_numbers": info.stated_numbers, "periods": periods, "data_facts": facts,
               "pending": [], "rework_used": {}, "requested": [], "failed_final": [], "notes": {}}
        if not info.has_thesis:
            out["status"] = "needs_thesis"
        elif info.price_only:
            out.update(_stop("Untestable as stated", "The thesis is only about the stock price; Thesis Check tests "
                                                     "claims about the business."))
        return out

    @node("peer_select")
    def n_peer(state):
        options = intake.peer_theses(ctx.ticker)
        if not options:
            return _stop("No thesis", "No thesis was given and no peer theses are available.")
        choice = interrupt({"type": "peer_theses", "simulated": True, "options": options,
                            "message": "You gave no reason for owning this stock. These theses are SIMULATED "
                                       "examples of what other holders might believe. Pick one, or none."})
        idx = (choice or {}).get("choice")
        tr.log("human", checkpoint="peer_theses", decision=idx)
        if idx is None or not (0 <= int(idx) < len(options)):
            return {**_stop("No thesis", "The investor chose none of the simulated peer theses; no verdict without "
                                         "a confirmed thesis."),
                    "decisions": [{"checkpoint": "peer_theses", "decision": "none"}]}
        thesis = options[int(idx)]
        info = intake.classify(ctx, ctx.ticker, thesis)
        return {"thesis": thesis, "status": "running", "stated_numbers": info.stated_numbers,
                "decisions": [{"checkpoint": "peer_theses", "decision": f"picked simulated thesis {idx}"}]}

    @node("thesis_analyst")
    def n_analyst(state):
        res = thesis_analyst.search(ctx, state["thesis"], state.get("stated_numbers", []), state["periods"],
                                    clarification=state.get("clarification", ""))
        out = {"tot_log": res.log, "options": res.options, "claims": [c.model_dump() for c in res.claims]}
        if res.untestable:
            out["status"] = "untestable"
        return out

    @node("clarify")
    def n_clarify(state):
        if state.get("clarification"):
            return _stop("Untestable as stated", "No testable claim set survived the claim search, even after one "
                                                 "clarifying question.")
        ans = interrupt({"type": "clarify", "question": "Thesis Check could not turn your thesis into claims the "
                         "filings can test. Which business result do you expect (for example a margin, revenue "
                         "growth, or management's outlook), and above or below what number?"})
        text = (ans or {}).get("answer", "").strip()
        tr.log("human", checkpoint="clarify", decision=bool(text))
        if not text:
            return _stop("Untestable as stated", "No testable claim set survived the claim search.")
        return {"clarification": text, "status": "running",
                "decisions": [{"checkpoint": "clarify", "decision": text}]}

    @node("confirm_claims")
    def n_confirm(state):
        ans = interrupt({"type": "confirm_claims", "claims": state["claims"], "options": state.get("options", [])})
        ans = ans or {}
        if not ans.get("approved"):
            tr.log("human", checkpoint="confirm_claims", decision="rejected")
            return {**_stop("Stopped for review", "The investor did not confirm the claims."),
                    "decisions": [{"checkpoint": "confirm_claims", "decision": "rejected"}]}
        claims = state["claims"]
        if ans.get("option") is not None and state.get("options"):
            claims = state["options"][int(ans["option"])]["claims"]
        if ans.get("claims"):
            edited = [Claim(**c) for c in ans["claims"]]
            claims = [c.model_dump() for c in edited if not is_price_claim(c.text)]
        tr.log("human", checkpoint="confirm_claims", decision="approved", n_claims=len(claims))
        tid = None
        if ctx.memory:
            tid = ctx.memory.save_thesis(state["investor"]["name"], ctx.ticker, state["thesis"])
            ctx.memory.save_confirmed_claims(tid, claims)
        return {"claims": claims, "thesis_id": tid, "pending": [c["id"] for c in claims],
                "decisions": [{"checkpoint": "confirm_claims", "decision": "approved"}]}

    def evidence_node(agent: str):
        @node(agent)
        def n(state):
            todo = [c for c in claims_of(state) if c.id in set(state.get("pending", []))]
            if not todo or state.get("status") == "stopped":
                return {}
            try:
                found = ev.gather(ctx, "financial_data_analyst" if agent == "financial_analyst" else "filing_researcher",
                                  todo, state["periods"], state.get("data_facts", {}), state.get("notes", {}))
            except ev.InjectionFound as e:
                return _stop("Stopped for review", f"{e}: {e.signals}")
            return {"evidence": found}
        return n

    @node("debate")
    def n_debate(state):
        if state.get("status") == "stopped":
            return {}
        claims = [c for c in claims_of(state) if c.id in set(state.get("pending", []))]
        args = advocates.debate(ctx, claims, evidence_of(state))
        requested, used, notes = list(state.get("requested", [])), dict(state.get("rework_used", {})), {}
        again = []
        for c in claims:
            if c.id not in requested and advocates.wants_evidence(args.get(c.id, [])) and used.get(c.id, 0) < BUDGETS.rework_per_claim:
                requested.append(c.id)
                used[c.id] = used.get(c.id, 0) + 1
                again.append(c.id)
                notes[c.id] = "; ".join(a["request_reason"] for a in args[c.id] if a["request_more_evidence"])
        tr.log("supervisor", step="debate_done", evidence_requests=again)
        return {"arguments": args, "requested": requested, "rework_used": used, "notes": notes,
                "pending": again if again else [c.id for c in claims],
                "status": "evidence_requested" if again else "running"}

    @node("fact_check")
    def n_fact(state):
        # Check the claims just (re)worked plus any claim not yet checked.
        done = set(state.get("fact_checks") or {})
        claims = [c for c in claims_of(state) if c.id in set(state.get("pending", [])) or c.id not in done]
        checks, failed = fact_checker.check(ctx, claims, evidence_of(state), state.get("arguments", {}),
                                            state["periods"])
        used, final, notes, again = dict(state.get("rework_used", {})), list(state.get("failed_final", [])), {}, []
        for cid in failed:
            if used.get(cid, 0) < BUDGETS.rework_per_claim:
                used[cid] = used.get(cid, 0) + 1
                again.append(cid)
                notes[cid] = "; ".join(x["reason"] for x in checks[cid] if not x["ok"]) or "no verified value found"
            elif cid not in final:
                final.append(cid)
        tr.log("supervisor", step="fact_check_done", rework=again, failed_final=final)
        return {"fact_checks": checks, "rework_used": used, "failed_final": final, "notes": notes,
                "pending": again, "status": "rework" if again else "running"}

    @node("score")
    def n_score(state):
        evid, checks = evidence_of(state), state.get("fact_checks", {})
        results = []
        for c in claims_of(state):
            ok_ids = {x["item_id"] for x in checks.get(c.id, []) if x["ok"]}
            items = [i for i in evid.get(c.id, []) if i.id in ok_ids]
            series = next((i for i in items if i.kind == "series"), None)
            passage = next((i for i in items if i.kind == "passage" and i.value is not None), None)
            value, label, trend = None, "", []
            if c.id in state.get("failed_final", []):
                pass  # evidence still failed after the rework budget: no verified value
            elif series is not None:
                value, label, trend = series.value, series.fiscal_label, [f.value for f in series.series]
            elif passage is not None:
                value, label = passage.value, passage.fiscal_label
            status, why = score_claim(c, value, trend)
            spent = c.id in state.get("failed_final", [])
            results.append(ClaimResult(claim=c, status=status, value=value, fiscal_label=label, trend=trend,
                                       explanation=why, evidence_ids=sorted(ok_ids & {i.id for i in evid.get(c.id, [])}),
                                       contested=advocates.contested(state.get("arguments", {}).get(c.id, [])),
                                       rework_spent=spent))
        verdict = thesis_verdict(results)
        tr.log("verdict", label=verdict.label, confidence=verdict.confidence, reasons=verdict.reasons)
        return {"results": [r.model_dump() for r in results], "verdict": verdict.model_dump()}

    @node("report")
    def n_report(state):
        from .schemas import Verdict
        results = [ClaimResult(**r) for r in state["results"]]
        # A debate argument that failed the Fact-Checker (a number or citation not in the evidence), or that cites
        # evidence the Fact-Checker rejected, never reaches the investor: it is left out and listed as removed.
        failed = {x["item_id"]: x["reason"] for checks in (state.get("fact_checks") or {}).values()
                  for x in checks if not x["ok"]}
        args, removed = {}, []
        for cid, lst in (state.get("arguments") or {}).items():
            for a in lst:
                iid = f"{cid}-{a['side']}-r{a['round']}"
                bad = sorted(set(a.get("cited_evidence_ids") or []) & set(failed))
                if iid in failed:
                    removed.append(f"{iid} ({failed[iid]})")
                elif bad:
                    removed.append(f"{iid} (cites rejected evidence {', '.join(bad)})")
                else:
                    args.setdefault(cid, []).append(a)
        if removed:
            tr.log("guardrail", gate="output", target="debate", decision="removed", items=removed)
        md = report_writer.write(ctx, state["thesis"], state["investor"]["name"], results, Verdict(**state["verdict"]),
                                 evidence_of(state), args, state["periods"], tr.summary(), removed=removed)
        (tr.dir / "report.md").write_text(md)
        return {"report_md": md}

    @node("approve_verdict")
    def n_approve(state):
        ans = interrupt({"type": "approve_verdict", "verdict": state["verdict"], "report_path": str(tr.dir / "report.md")})
        ans = ans or {"decision": "approve"}
        tr.log("human", checkpoint="approve_verdict", decision=ans.get("decision"), override_to=ans.get("override_to"))
        if ctx.memory:
            ctx.memory.save_decision(tr.trace_id, "verdict", ans.get("decision", "approve"),
                                     ans.get("override_to") or ans.get("note", ""))
        md = state["report_md"]
        if ans.get("decision") == "override":
            md += (f"\n\n**Investor override:** the investor recorded '{ans.get('override_to')}' instead of "
                   f"'{state['verdict']['label']}'. Overrides are stored as preferences, not evidence; they do not "
                   f"change how claims are scored.")
            (tr.dir / "report.md").write_text(md)
        return {"report_md": md, "decisions": [{"checkpoint": "approve_verdict", **ans}]}

    @node("finalize")
    def n_final(state):
        if state.get("status") == "stopped" or not state.get("verdict"):
            label = state.get("verdict_label", "Stopped for review")
            md = (f"# Thesis Check: {ctx.ticker}\n\n**Thesis:** {state.get('thesis')}  \n**Outcome:** {label}  \n"
                  f"**Reason:** {state.get('stop_reason', '')}  \n**Trace ID:** `{tr.trace_id}`\n\n"
                  "No verdict was issued.\n\n*Thesis Check is an educational decision-support tool. It does not "
                  "provide financial advice or buy/sell recommendations.*\n")
            (tr.dir / "report.md").write_text(md)
            verdict = {"label": label, "confidence": "Needs review", "reasons": [state.get("stop_reason", "")]}
        else:
            md, verdict = state["report_md"], state["verdict"]
        # Data facts: saved only after the Fact-Checker verified them, by code, at the end of the run.
        if ctx.memory and state.get("results"):
            for r in state["results"]:
                if r["claim"]["source"] == "xbrl" and r["status"] != "Insufficient evidence":
                    ctx.memory.save_data_fact(ctx.ticker, f"metric:{r['claim']['metric']}",
                                              {"available": True, "latest": r["fiscal_label"]}, tr.trace_id)
        if ctx.memory:
            ctx.memory.save_run(tr.trace_id, state.get("thesis_id"), ctx.ticker, verdict["label"],
                                verdict["confidence"], tr.summary())
        tr.log("run_end", verdict=verdict["label"], confidence=verdict["confidence"], **tr.summary())
        return {"status": "done", "verdict": verdict, "report_md": md}

    # ------------------------------------------------------------------ routes
    def r_intake(state):
        if state.get("status") == "stopped":
            return "finalize"
        return "peer_select" if state.get("status") == "needs_thesis" else "thesis_analyst"

    def r_running(nxt):
        return lambda state: "finalize" if state.get("status") == "stopped" else nxt

    def r_analyst(state):
        return "clarify" if state.get("status") == "untestable" else "confirm_claims"

    def r_clarify(state):
        return "finalize" if state.get("status") == "stopped" else "thesis_analyst"

    def r_confirm(state):
        return "finalize" if state.get("status") == "stopped" else EVIDENCE_NODES

    def r_debate(state):
        if state.get("status") == "stopped":
            return "finalize"
        return EVIDENCE_NODES if state.get("status") == "evidence_requested" else "fact_check"

    def r_fact(state):
        return EVIDENCE_NODES if state.get("status") == "rework" else "score"

    g = StateGraph(RunState)
    g.add_node("intake", n_intake)
    g.add_node("peer_select", n_peer)
    g.add_node("thesis_analyst", n_analyst)
    g.add_node("clarify", n_clarify)
    g.add_node("confirm_claims", n_confirm)
    g.add_node("financial_analyst", evidence_node("financial_analyst"))
    g.add_node("filing_researcher", evidence_node("filing_researcher"))
    g.add_node("debate", n_debate)
    g.add_node("fact_check", n_fact)
    g.add_node("score", n_score)
    g.add_node("report", n_report)
    g.add_node("approve_verdict", n_approve)
    g.add_node("finalize", n_final)

    g.add_edge(START, "intake")
    g.add_conditional_edges("intake", r_intake, ["peer_select", "thesis_analyst", "finalize"])
    g.add_conditional_edges("peer_select", r_running("thesis_analyst"), ["thesis_analyst", "finalize"])
    g.add_conditional_edges("thesis_analyst", r_analyst, ["clarify", "confirm_claims"])
    g.add_conditional_edges("clarify", r_clarify, ["thesis_analyst", "finalize"])
    g.add_conditional_edges("confirm_claims", r_confirm, EVIDENCE_NODES + ["finalize"])
    g.add_edge(EVIDENCE_NODES, "debate")
    g.add_conditional_edges("debate", r_debate, EVIDENCE_NODES + ["fact_check", "finalize"])
    g.add_conditional_edges("fact_check", r_fact, EVIDENCE_NODES + ["score"])
    g.add_edge("score", "report")
    g.add_edge("report", "approve_verdict")
    g.add_edge("approve_verdict", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=InMemorySaver())


def run(graph, inputs: dict, approver: Callable[[dict], dict], thread_id: str) -> dict:
    """Drive the graph through its human checkpoints. `approver` answers each interrupt."""
    cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
    result = graph.invoke(inputs, cfg)
    while result.get("__interrupt__"):
        payload = result["__interrupt__"][0].value
        result = graph.invoke(Command(resume=approver(payload)), cfg)
    return result
