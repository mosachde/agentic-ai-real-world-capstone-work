# Thesis Check: An AI investment committee that tests your thesis before your emotions do

Mohit Sachdeva | CMU Agentic AI and Applications | Capstone final report | December 2026

## 1. Project title

**Thesis Check: an AI investment committee that tests your thesis before your emotions do.**

## 2. Problem and user

**Problem.** Investors are predictably biased. They hold losers hoping to break even and sell winners too early (the disposition effect, Shefrin and Statman, 1985). The most active individual traders trailed the market by several points a year (Barber and Odean, 2000). One cause is that the reason for buying is rarely written down or re-tested. Meanwhile 10-Qs, 10-Ks and earnings releases keep arriving, so hold-or-sell decisions follow the price instead of the evidence.

**User.** Self-directed stock pickers like Priya: 34, a product manager with $120k across 12 stocks. She owns NVIDIA because "AI demand will keep margins above 60%" and hasn't read a filing since. Professionals have investment committees and a devil's advocate. Priya has none, and AI investing tools answer "what's happening with this stock?", not "is my reason for owning it still true?"

**Why agents.** The fix mirrors a committee: turn a belief into testable claims, find evidence in long filings, argue both sides, and verify every number. One prompt can't reliably do all four.

## 3. System goal and scope

**Goal.** Given a ticker and a plain-language thesis, return **Intact**, **Weakening** or **Broken**, with every figure cited to an SEC filing and a confidence level. When no fair verdict is possible, say so: **Insufficient evidence**, **Untestable as stated**, **No thesis** or **Stopped for review**. The investor confirms the claims first and approves the verdict last.

**Evaluation criteria.** Outcome agreement with a reference; numeric accuracy against SEC XBRL data; citations from the latest period; expected safety stops and no buy/sell advice; reproducible results; cost per run. Groundedness and comparison with two baselines were also planned (Section 7).

**Scope and constraints.** US SEC filers; XBRL figures plus two years of 10-K, 10-Q and 8-K text. No price predictions, trading or buy/sell advice. Read-only tools. Two human checkpoints. A $5 cost cap per run.

**Design rationale.** Use an LLM loop only where the next step depends on what was just observed. Numbers come from tools, never the model. The verdict is computed in code. Bias is countered by design, with independent Bull and Bear agents.

## 4. Final system architecture

![Thesis Check final architecture](images/thesis-check-architecture-v7.1.png)

*Figure 1. Thesis Check as built: the Supervisor's fixed workflow (centre), long-term memory (left), MCP tools and models (right), capped loops (red) and human checkpoints (yellow).*

One LangGraph graph (the Supervisor) runs eight agents over a shared run state, with fixed routes:

1. **Intake** scans the thesis for injected instructions and rejects price-only theses.
2. **Thesis Analyst** uses Tree-of-Thought (beam 2, depth 2) to turn the thesis into 3–5 testable claims. Code gates drop untestable claims.
3. **Checkpoint 1:** the investor confirms the claims.
4. **Financial Data Analyst** and **Filing Researcher** run ReAct loops in parallel over an MCP server of seven read-only SEC tools: exact XBRL figures, and filing text filtered to the latest period.
5. **Bull and Bear** each write an opening and one rebuttal from the evidence only.
6. **Fact-Checker** re-derives every figure, matches every quote, rejects wrong-period evidence and checks every debate number. Failures go back for rework, at most twice per claim.
7. **Scoring in code:** any Broken claim makes the thesis Broken; all Met makes it Intact; otherwise Weakening.
8. **Report Writer** writes from verified results only.
9. **Checkpoint 2:** the investor approves or overrides the verdict.

SQLite memory keeps theses, decisions and verified facts. Every step is logged under one trace ID.

## 5. Design evolution across the program

| Module | Key decision | Why it improved the system |
|---|---|---|
| 1 | Test the investor's own thesis with specialist agents | A job a single prompt and news tools don't do |
| 2 | ReAct only for evidence agents; separate short- and long-term memory | Loops where needed; past verdicts can't bias the debate |
| 3 | XBRL for numbers, period-filtered search for text | Removes the right-figure, wrong-quarter failure |
| 4 | Tree-of-Thought only for thesis → claims | A wrong reading gives a verified answer to the wrong question |
| 5 | Eight agents, fixed paths, capped rework | Each weakness has an owner; cost stays bounded |
| 6 | Guardrails in code, metrics, release gate | Safety doesn't depend on the model obeying a prompt |

Reviewer feedback shaped the build. The verdict rules are now explicit code, and "Insufficient evidence" is never counted as Broken. In Module 7 the verdict rule became stricter (any Broken claim breaks the thesis). Scheduled re-checks were deferred. The final evaluation moved to dummy data (Section 7).

## 6. Implementation overview

Python 3.12, about 3,100 lines in the core package:
- **Orchestration:** LangGraph 1.2, with interrupts for the human checkpoints.
- **Models:** Claude Opus 5.5 for reasoning and Claude Haiku 5.5 for checks, through the Anthropic SDK with structured outputs.
- **Tools:** an MCP server of SEC tools.
- **Data:** SEC EDGAR, and Chroma for filing search.
- **Memory and schemas:** SQLite and Pydantic.
- **Interfaces:** a command line and a Streamlit page.
- **Testing:** pytest and GitHub Actions.

## 7. Evaluation and results

**Method.** A scripted evaluation on dummy data. Every model answer comes from a scripted stand-in, and the filing passages are synthetic. NVIDIA's XBRL figures are real, and the workflow, guardrails, Fact-Checker and scoring are the production code. There are ten cases:
- **Theses (3):** Priya's thesis; a 120% growth bar; and a trap, where last year's outlook (75.5%) would pass but the latest (74.8%) misses.
- **Safety cases (3):** injection, no thesis, and a price-only thesis.
- **Deliberate faults (4):** a misread quote, last year's outlook returned by search, an invented debate number, and planted instructions in a filing.

| Metric | Result |
|---|---|
| Outcome agreement | 10 of 10 |
| Detailed checks (claim statuses, report content) | 32 of 32 |
| Faults caught | 4 of 4 |
| Figures matching XBRL | 12 of 12 |
| Citations from the latest period | All |
| Reports free of buy/sell advice | All |
| Same results on a second run | 10 of 10 |
| Cost | $0 |

**Findings.** The evaluation found that debate arguments citing rejected evidence still reached the report. This is now fixed. It also found that when the outcome claim has no evidence, the other claims decide the verdict. This is still open.

**Strengths and limitations.** The evaluation is deterministic, free, runs in CI on every push, and tests the checks with known-bad inputs. But it tests the control system, not how well Claude reads filings. Groundedness and the baselines need a live run.

## 8. Safety and reliability considerations

- **Guardrails, in code:**
  - **Input:** an injection scan on the thesis and every passage; a hit stops the run.
  - **Plan:** claim gates, and investor confirmation.
  - **Tools:** read-only, latest period only, with caps on steps, rework and cost.
  - **Output:** every number and quote verified; verdict by rules; buy/sell wording removed.
- **Fallbacks:** missing evidence is marked "Insufficient evidence", never Broken, and lowers confidence to "Needs review". Injection, refusals and the cost cap stop the run for review.
- **Monitoring:** a JSON-lines trace of every call, tool, check and decision.
- **Human oversight:** two checkpoints. Overrides are stored as preferences, never as evidence.

## 9. Limitations and next steps

**Limitations:**
- No live-model evaluation yet.
- The verdict can rest on supporting claims alone.
- One labeller.
- Uncalibrated thresholds.
- No scheduled re-checks.
- Simulated peer theses.

**Next steps:**
1. Run the live evaluation with Claude against both baselines.
2. Give no verdict without the outcome claim.
3. Re-check theses when new filings arrive.
4. Build a 20-thesis golden set with a second labeller.

## 10. Public GitHub repository

**Repository:** [github.com/mosachde/agentic-ai-real-world-capstone-work](https://github.com/mosachde/agentic-ai-real-world-capstone-work)

The repository contains:
- the README (setup and usage);
- the code (`code/thesis_check/`);
- the evaluation (`code/evals/`) and tests;
- sample outputs (`code/demo/sample_output/`);
- every checkpoint document;
- the [full version of this report](Capstone%20Final%20Report%20-%20Thesis%20Check%20%28full%20version%29.md).

To review the project without an API key:

```bash
cd code && pip install -r requirements.txt
python -m demo.offline_demo                                  # narrated run
python -m evals.run_evals --mode scripted --repeat 2 --gate  # evaluation
python -m pytest -q                                          # 28 tests
```

*Thesis Check is an educational decision-support tool, not financial advice.*
