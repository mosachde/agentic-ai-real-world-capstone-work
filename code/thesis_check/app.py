"""Streamlit page for Thesis Check: the same graph as the CLI, with on-screen approvals.

  cd code && .venv/bin/streamlit run thesis_check/app.py

"Scripted demo" mode needs no API key: model answers are canned (demo/offline_demo.py),
the filing passage is synthetic, and NVIDIA's XBRL figures are real (SEC cache).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run from any folder: import the package and demo

import streamlit as st
from langgraph.types import Command

from thesis_check.agents import Ctx
from thesis_check.cli import PROFILES
from thesis_check.config import RUNS_DIR
from thesis_check.graph import build
from thesis_check.llm import LLM
from thesis_check.memory import Memory
from thesis_check.tools import McpTools
from thesis_check.tracing import Trace

st.set_page_config(page_title="Thesis Check", layout="wide")
st.title("Thesis Check")
st.caption("Tests an investor's reason for owning a stock against SEC filings. Decision support, not financial advice.")

profiles = sorted(p.stem for p in PROFILES.glob("*.json"))
with st.sidebar:
    name = st.selectbox("Sample profile", profiles, index=profiles.index("priya") if "priya" in profiles else 0)
    prof = json.loads((PROFILES / f"{name}.json").read_text())
    st.write(f"**{prof['investor']['name']}**: {prof['investor']['description']}")
    ticker = st.text_input("Ticker", prof["ticker"])
    thesis = st.text_area("Thesis", prof["thesis"], height=100)
    mode = st.selectbox("LLM mode", ["scripted demo", "replay", "auto", "live"],
                        help="scripted demo: canned model answers, no API key. replay: recorded Claude responses only, "
                             "no API key. auto: replay when recorded, else call Claude. live: always call Claude.")
    start = st.button("Run check", type="primary")

ss = st.session_state
if mode == "scripted demo":
    st.info("Scripted demo: model answers are canned and the filing passages are synthetic. Scripted theses: Priya's "
            "(sample profile), 'revenue growing more than 120% a year' and 'gross margin above 75% next quarter'. "
            "The workflow, guardrails, checks and NVIDIA's XBRL figures are real.")

if start:
    if ss.get("tools"):
        ss["tools"].close()
    if mode == "scripted demo":
        from demo.scripted import ScriptedLLM, demo_tools
        trace = Trace(out_dir=RUNS_DIR / "demo")
        ss["tools"] = demo_tools()
        llm, memory = ScriptedLLM(trace), Memory(trace.dir / "memory.sqlite")
    else:
        from thesis_check import filings
        if not filings.index_ready(ticker.upper()):
            with st.spinner("Building the filing index from the cache (first run only)..."):
                filings.build_index(ticker.upper(), log=lambda *_: None)
        trace = Trace()
        ss["tools"] = McpTools()
        llm, memory = LLM(trace, cassette=name, mode=mode), Memory()
    ss["ctx"] = Ctx(llm=llm, tools=ss["tools"], trace=trace, memory=memory, ticker=ticker.upper())
    ss["graph"] = build(ss["ctx"])
    ss["cfg"] = {"configurable": {"thread_id": trace.trace_id}, "recursion_limit": 60}
    with st.spinner("Intake and claim search (Tree-of-Thought)..."):
        ss["result"] = ss["graph"].invoke({"ticker": ticker.upper(), "thesis": thesis, "investor": prof["investor"]},
                                          ss["cfg"])


def resume(answer: dict, label: str):
    with st.spinner(label):
        ss["result"] = ss["graph"].invoke(Command(resume=answer), ss["cfg"])
    st.rerun()


def claims_table(claims):
    st.table([{"id": c["id"], "claim": c["text"], "source": c["source"], "metric": c["metric"],
               "test": f"{c['comparator']} {c['threshold']:g}{'%' if c['unit'] == '%' else ' USD'}",
               "period": c["period"], "role": c["role"]} for c in claims])


res = ss.get("result")
if res is not None:
    pending = res.get("__interrupt__")
    if pending:
        p = pending[0].value
        if p["type"] == "peer_theses":
            st.warning(p["message"])
            pick = st.radio("Simulated peer theses", ["None of these"] + p["options"])
            if st.button("Continue"):
                resume({"choice": None if pick == "None of these" else p["options"].index(pick)}, "Continuing...")
        elif p["type"] == "clarify":
            st.info(p["question"])
            ans = st.text_input("Your answer (leave empty to stop)")
            if st.button("Continue"):
                resume({"answer": ans}, "Re-running the claim search...")
        elif p["type"] == "confirm_claims":
            st.subheader("Checkpoint 1: confirm the claims")
            choice = None
            if p.get("options"):
                st.write("Two readings of your thesis scored within the tie margin. Pick one:")
                labels = [f"Option {i}: {o['reading']} (score {o['score']})" for i, o in enumerate(p["options"])]
                choice = labels.index(st.radio("Reading", labels))
                claims_table(p["options"][choice]["claims"])
            else:
                claims_table(p["claims"])
            c1, c2 = st.columns(2)
            if c1.button("Confirm claims", type="primary"):
                resume({"approved": True, "option": choice}, "Evidence agents, debate and fact-check running...")
            if c2.button("Stop"):
                resume({"approved": False}, "Stopping...")
        elif p["type"] == "approve_verdict":
            st.subheader("Checkpoint 2: approve or override the verdict")
            st.markdown(res.get("report_md", ""))
            decision = st.radio("Decision", ["Approve", "Override"])
            to = note = ""
            if decision == "Override":
                to = st.selectbox("Your verdict", ["Intact", "Weakening", "Broken"])
                note = st.text_input("Why?")
            if st.button("Submit", type="primary"):
                resume({"decision": decision.lower(), "override_to": to or None, "note": note}, "Saving...")
    else:
        v = res.get("verdict", {})
        st.success(f"Verdict: {v.get('label')} ({v.get('confidence')})")
        st.markdown(res.get("report_md", ""))
        ctx = ss["ctx"]
        s = ctx.trace.summary()
        st.caption(f"Trace {s['trace_id']}: {s['llm_calls']} LLM calls, {s['tool_calls']} tool calls, "
                   f"${s['cost_usd']:.2f}, {s['seconds']}s. Files in {ctx.trace.dir}")
