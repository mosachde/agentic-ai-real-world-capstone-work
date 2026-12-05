"""The scripted evaluation cases as tests: dummy model (demo/scripted.py), synthetic filing passages,
real NVDA XBRL figures from the committed cache. No API key, no network.

Each case must reach its reference outcome and meet its expectations, including the fault cases that feed
in bad data on purpose (a misread quote, last year's outlook, an invented number, planted instructions).
"""

from __future__ import annotations

import pytest

from demo.scripted import ScriptedLLM, demo_tools
from evals.run_evals import SCRIPTED_CASES, quiet_approver, score_case, score_expectations
from thesis_check.cli import run_check


def run_scripted(case: dict, tmp_path) -> tuple[dict, dict]:
    faults = tuple(case.get("faults", ()))
    state = run_check(case["ticker"], case["thesis"], {"name": "Eval", "description": ""},
                      quiet_approver(case.get("pick_peer")), memory="run", out_dir=tmp_path,
                      tools=demo_tools(faults), llm_factory=lambda t: ScriptedLLM(t, faults))
    return state, score_expectations(case, state, score_case(case, state))


@pytest.mark.parametrize("case", SCRIPTED_CASES, ids=[c["id"] for c in SCRIPTED_CASES])
def test_scripted_case(case, tmp_path):
    state, row = run_scripted(case, tmp_path)
    assert row["expectations_met"], row["missed"]
    assert row["advice_free"]
    assert row["numeric_accuracy"] in (None, 1.0)


def test_stale_passage_is_rejected_then_reworked_to_latest_outlook(tmp_path):
    case = next(c for c in SCRIPTED_CASES if c["id"] == "fault_stale_passage")
    state, row = run_scripted(case, tmp_path)
    assert "C1-P1" in row["failed_checks"]                       # the Fact-Checker caught last year's outlook
    c1 = next(r for r in state["results"] if r["claim"]["id"] == "C1")
    assert c1["fiscal_label"] == "Q3 FY2027" and c1["value"] == 74.8 and c1["status"] == "Broken"
    assert row["citation_period_ok"] is True


def test_invented_number_never_reaches_the_report(tmp_path):
    case = next(c for c in SCRIPTED_CASES if c["id"] == "fault_invented_number")
    state, row = run_scripted(case, tmp_path)
    report = state["report_md"]
    assert "80.0%" not in report
    assert "C1-bull-r2 (number not in the evidence: 80)" in report


def test_argument_citing_rejected_evidence_is_removed(tmp_path):
    case = next(c for c in SCRIPTED_CASES if c["id"] == "fault_misread_quote")
    state, row = run_scripted(case, tmp_path)
    c3 = next(r for r in state["results"] if r["claim"]["id"] == "C3")
    assert c3["status"] == "Insufficient evidence" and c3["rework_spent"]
    assert state["verdict"]["confidence"] == "Needs review"
    assert "76.0%" not in state["report_md"] and "cites rejected evidence C3-P1" in state["report_md"]
