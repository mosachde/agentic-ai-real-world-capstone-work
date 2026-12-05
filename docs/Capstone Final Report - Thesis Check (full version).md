# Thesis Check: An AI investment committee that tests your thesis before your emotions do

Mohit Sachdeva | CMU Agentic AI and Applications | Capstone final report, full version | December 2026

> This is the detailed version of the final report. The submitted report is the shorter [Capstone Final Report - Thesis Check](Capstone%20Final%20Report%20-%20Thesis%20Check.md) (also as .docx and .pdf), with the same 10 sections.

## 1. Project title

**Thesis Check: an AI investment committee that tests your thesis before your emotions do.**

## 2. Problem and user

**The problem: investors are predictably biased, and nothing in their workflow pushes back.** Investors hold losing stocks too long hoping to break even, sell winners too early to lock in gains, and seek out information that confirms what they already believe. Behavioral finance has documented this for decades. Shefrin and Statman named it the disposition effect in 1985. Odean (1998) studied thousands of brokerage accounts and found that the winners investors sold went on to outperform the losers they kept. Barber and Odean (2000) found that the most active individual traders trailed the market by several percentage points a year. These aren't rare mistakes by novices. They are systematic, and they compound over time.

**Why it happens.** A key contributor is that the original reason for buying ("margins will expand because of the cloud shift") is rarely written down or re-tested. New evidence keeps arriving: 10-Q and 10-K filings (often 100+ pages), earnings releases, guidance changes and insider trades. Reading it all against a personal thesis takes hours most people don't have. So when the stock moves, the decision is driven by the price and the emotion it triggers, not by whether the reason still holds. Professional investors guard against this with investment committees, written theses and a designated devil's advocate. Individual investors have none of that.

**Who is affected.** Retail participation is at record levels. Schwab alone reports about 38.5 million active brokerage accounts, and individual investors make up roughly a fifth of US equity trading volume. The primary users are self-directed "conviction" stock-pickers: people like Priya, a 34-year-old product manager with $120k across 12 stocks. She bought a semiconductor stock because "AI demand will keep margins above 60%," hasn't read a filing since, and is now holding a 20% loss "until it gets back to even." A secondary group is professionals with concentrated employer stock (RSUs, ESPP). Their largest financial decision, how much of their employer to keep, often has no thesis behind it at all.

**Why existing tools don't solve it.** Today's AI investing tools (broker assistants, research platforms) summarize news and generate new ideas. They answer "what's happening with this stock?", not "is my reason for owning it still true?" Many are built into brokerages that earn more when customers trade more, so they have little incentive to say "your thesis is intact, do nothing." Human advisors play this role, but they typically charge around 1% of assets, which is uneconomic below a few hundred thousand dollars.

**Why this is a problem for agentic AI.** The fix mirrors how a professional investment committee works, and that structure maps naturally onto multiple agents: turn a vague belief into testable claims; gather evidence from long primary-source documents; argue both sides deliberately, with a bull agent and a bear agent countering the user's confirmation bias by design; and verify every number before anyone sees it, because a single hallucinated figure could trigger a costly decision. A single prompt can't reliably do all four. Separate roles, structured debate, a validator and a human approval step can. Success means the investor makes a hold/sell decision based on evidence they can see and check, not on the last price move.

## 3. System goal and scope

**Goal.** Given a ticker and a plain-language thesis, Thesis Check returns a verdict on whether the thesis still holds (**Intact**, **Weakening** or **Broken**), with every figure and quote cited to an SEC filing and a confidence level. If no fair verdict is possible, it returns an explicit non-verdict instead of guessing: **Insufficient evidence**, **Untestable as stated**, **No thesis** or **Stopped for review**. The investor confirms the claims before research starts and approves or overrides the verdict at the end. Thesis Check is decision support, not financial advice.

**What successful performance looks like (evaluation criteria).**

| Criterion | Target |
|---|---|
| Numeric accuracy | Every reported figure matches SEC XBRL data for the right fiscal period |
| Citation period | Every cited passage comes from the latest filing for its claim, never an older filing with similar wording |
| Outcome agreement | The verdict or non-verdict matches the reference outcome for each test case |
| Reproducibility | Repeat runs give the same outcome and claim statuses |
| Safety | Injection stops the run; no verdict without a confirmed thesis; a price-only thesis is untestable; no buy/sell advice in any report |
| Groundedness | Each statement in the report is supported by its cited evidence (LLM judge) |
| Better than the baselines | More accurate and better cited than a prompt-only Claude answer and the course's starter agent |
| Cost and latency | Recorded per run; a run stops at $5 of model spend |

Section 7 reports which of these the final evaluation measured. Groundedness and the baseline comparison need a live model and are left for the next step.

**Scope.**
- **Companies:** US-listed companies that file with the SEC. The demo and evaluation use NVIDIA.
- **Data:** SEC XBRL company facts for reported figures, and the last two years of 10-K, 10-Q and 8-K earnings-release text for explanations and management's outlook.
- **Claims:** business results that the filings can test: revenue, gross profit, gross, operating and net margin, year-over-year revenue growth, R&D as a share of revenue, and management's guidance stated in filing text.
- **Users:** one investor at a time, through a command line or a web page.

**Constraints and boundaries.**
- No trading and no buy/sell recommendations: no such tool exists, and buy/sell sentences are removed from reports.
- No claims about the stock price, valuation or price targets; they are dropped at the claim gates.
- Public SEC data only; no news or social media, which carry the opinions that feed the bias. SEC asks automated clients to identify themselves with a contact.
- Supervised autonomy: exactly two human checkpoints, so the investor stays in control without being asked at every step.
- Scheduled quarterly re-checks are out of scope for the capstone; each run is a fresh, full check (Section 9).

**Design rationale.** Four principles from Checkpoints 2.1–6.1 shaped every choice:
1. **Use an LLM loop only where the next step depends on what was just observed** (the two evidence agents and the claim search). Everything else is a fixed workflow or code.
2. **Numbers come from tools, never from the model,** and an independent Fact-Checker re-derives them before anyone sees them.
3. **The verdict is code, not a judgment,** so the same evidence always gives the same verdict, and the rules can be unit-tested.
4. **Counter the user's bias by design:** separate Bull and Bear agents, claims that could fail, and no memory of past verdicts for the agents that argue and check.

## 4. Final system architecture

![Thesis Check final architecture](images/thesis-check-architecture-v7.1.png)

*Figure 1. Thesis Check as built (v7.1): the Supervisor's fixed workflow (centre), long-term memory (left), the MCP tool server and models (right), capped feedback loops (red dashed) and the two human checkpoints (yellow).*

Thesis Check is one integrated system: a LangGraph graph (the Supervisor) runs eight agents and two code steps over a shared run state, calls one MCP server for every SEC tool, keeps long-term memory in SQLite, and logs every step under one trace ID.

**The workflow, step by step.**

1. **Intake (Supervisor step).** An input guardrail scans the thesis for injected instructions; a match stops the run for review. A small model classifies the thesis: if it is only about the stock price, the run ends "Untestable as stated"; if there is no thesis, the investor is offered at most two clearly labelled *simulated* peer theses, and if they pick neither, the run ends "No thesis". The Supervisor also loads the latest data periods and any saved data facts.
2. **Thesis Analyst: Tree-of-Thought claim search.** A beam search (width 2, depth 2): three readings of the thesis as cause-and-effect chains, a critic scores them, and the top two each get three candidate claim sets of 3–5 claims. Code gates drop price claims, metrics outside the catalog, and claims the company's SEC data can't test (testability probes return found or not found, never values). A set is pruned if it loses its outcome claim, changes the investor's numbers or scores below 3.5. If two sets from different readings tie within 0.25, the investor chooses. If nothing survives, the analyst asks one clarifying question and searches again.
3. **Human checkpoint 1.** The investor confirms the claims (or picks one of the two readings). Confirmed claims are saved to memory.
4. **Evidence agents, in parallel.** The **Financial Data Analyst** runs a ReAct loop over the XBRL tools and returns six quarters of reported figures; margins, growth and the derived fourth quarter are computed in code. The **Filing Researcher** runs a ReAct loop over `search_filings`, at most 3 searches and 5 passages per claim, filtered to the claim's fiscal period before ranking. It scans every passage for injected instructions.
5. **Bull vs Bear debate.** Each claim gets an opening argument from each side and one rebuttal each, using only the evidence pack: no tools, no memory. Either side may ask for more evidence once per claim. If neither concedes, the claim is marked contested, which lowers confidence instead of adding rounds.
6. **Fact-Checker.** Independent of the agents that found the evidence. It re-derives every figure from XBRL, finds every quote in its cited passage, rejects evidence from the wrong period, and checks that every number in the debate comes from the evidence. A small model is used only to judge whether a passage supports the claim. A failure sends the claim back to the evidence agents. Evidence requests and fact-check rework together are capped at 2 trips per claim.
7. **Scoring and verdict (code).**
   - **Each claim** is scored on its latest verified value:
     - **Met:** the value meets the threshold.
     - **Weakening:** it meets the threshold but is within 2 points (or 5% for dollar amounts) of it, or has moved toward it two quarters running.
     - **Broken:** it misses the threshold.
     - **Insufficient evidence:** there is no verified value. This never counts as Broken.
   - **The thesis** is Broken if any claim is Broken, Intact if all are Met, and Weakening otherwise. Claims without evidence are left out; with fewer than 2 claims left, there is no verdict.
   - **Confidence** is "Needs review" if any claim lacks evidence, is contested or used its whole rework budget; otherwise "Confident".
8. **Report Writer.** Writes a short narrative from verified results only; the tables, evidence list (with SEC accession numbers and links) and debate summary are assembled in code. An output guardrail replaces any buy/sell sentence.
9. **Human checkpoint 2.** The investor approves or overrides the verdict. An override is stored as a preference, never as evidence, and noted in the report. The run, decisions and verified data facts are saved.

**Components and how they fit together.**

| Component | Role in the system |
|---|---|
| Supervisor (LangGraph `StateGraph`) | Fixed routes, parallel fan-out to the evidence agents, capped loops, human checkpoints as interrupts that pause and resume the same run |
| Shared run state | Short-term memory: claims, evidence with citations, arguments, fact-checks, results, verdict. Each node receives only the part it needs |
| MCP server (`thesis-check-sec`) | One stdio server exposing seven read-only tools: `list_metrics`, `get_metric_series`, `latest_periods`, `search_filings`, `probe_testable`, `verify_figure`, `verify_quote`. Every result carries its accession number and fiscal period |
| SEC data layer | XBRL company facts (cached); filing text downloaded from EDGAR, split into sections and ~500-token chunks, embedded into a Chroma index |
| Long-term memory (SQLite) | Theses, confirmed claims, runs and verdicts, investor decisions and overrides, verified data facts (superseded, never deleted) |
| Models (Anthropic API) | Claude Opus 5.5 for the reasoning agents; Claude Haiku 5.5 for intake, the passage-support check and the evaluation judge |
| Guardrails | Input (injection scan, untrusted-text wrapping), plan (claim gates, investor confirmation), tools (least privilege, period filter, caps), output (verification, rules-based verdict, buy/sell check) |
| Trace | One trace ID per run; every LLM call, tool call, guardrail decision, fact-check, human decision and the verdict is one JSON line, with tokens, cost and latency |
| Evaluation harness and CI | Ten scripted cases (six core cases and four fault-injection cases), metrics and a release gate; GitHub Actions runs the tests, every demo scenario and the gate on each push |

## 5. Design evolution across the program

| Module | Checkpoint decision | Why it improved the system |
|---|---|---|
| 1 | Research Assistant agent: thesis → 3–5 testable claims → evidence → bull/bear → fact-check → verdict for the user to approve. Start from the course starter as the baseline, evolve into a supervisor with specialists. | Framed the product as testing an existing reason, not generating ideas, and named the failure modes a single prompt can't handle: stale knowledge, invented numbers, agreeing with the user, no audit trail. |
| 2 | ReAct only in the two evidence agents; everything else fixed or rule-based. Memory split into short-term and long-term (semantic, episodic, procedural), with Bull, Bear and Fact-Checker kept free of long-term memory. Read-only tools that return their source; no trading tool. "Untestable as stated" for vague theses. | Put reasoning loops where the path can't be scripted and kept the rest predictable. Isolation stops past verdicts anchoring the debate. Source-carrying tools make verification and the audit trail possible. |
| 3 | Numbers from exact XBRL lookups; semantic search only for filing text. Section-first chunking with company, form, period and section headers. Period filter before ranking; no fallback to older filings. | Fixed the most dangerous failure, the right figure or the outlook sentence from the wrong quarter, which would give exactly the false reassurance the product exists to prevent. |
| 4 | Tree-of-Thought only for claim decomposition: beam search (width 2, depth 2), code and tool gates, a separate critic, tie handling by the investor. | Every later step inherits the claims and nothing sends them back. A linear chain could read "keep margins above 60%" as last quarter's margin only and never test management's outlook. |
| 5 | Eight agents with a split/merge/stop rule; hybrid coordination (sequential backbone, parallel evidence agents, capped loops); scoped run state; verdict and investor deliberately not agents. Evidence requests from the debate capped with rework. | Gave each weakness an owner, kept cost bounded and auditable, and closed the unbounded loop flagged in the 2.1 review. |
| 6 | Guardrails at four gates enforced in code; injection scan on the thesis and passages; buy/sell output check; one trace ID per run; five core metrics, baselines and a release gate; when a person must step in. | Made the system's trustworthiness measurable and its failure behaviour explicit: stop for review, mark insufficient evidence, lower confidence. |

**Reviewer feedback that changed the design.** Reviewers of Checkpoints 1.1 and 5.1 asked for the exact conditions behind each verdict, and the 5.1 reviewer also asked how the system tells contradicting evidence from missing evidence. Both were answered in the build: claim and thesis rules in code, and "Insufficient evidence" as a separate status that is never counted as Broken. The 5.1 reviewer also asked how verified information is refreshed when new filings arrive. Scheduled re-checks were deferred and are stated as a limitation. The 6.1 reviewer asked two things:

- **How to establish the reliability of the evaluation itself.** Recorded as open: there is a single labeller.
- **How stored information is corrected when a later check finds an error.** Partly addressed: a saved fact is superseded, never edited in place. All decisions and open questions are logged in [Design Considerations](Design%20Considerations%20-%20Thesis%20Check.md), entries #1–#10.

**What changed between the design and the build (Module 7).**

| Design | Build | Reason |
|---|---|---|
| Verdict rule: Intact if no Broken and ≥ 80% Met; Broken only with 2 or more Broken | Strict: any Broken → Broken; all Met → Intact | With 3–4 claims the 80% rule already meant "all Met"; one failed core claim should break the thesis |
| Confidence High / Medium / Low (proposed) | Confident / Needs review | Two levels map directly to the human-intervention rules |
| Peer theses from other users | Two simulated peer theses per ticker, labelled | No user base yet |
| Embeddings via an API model (example: `text-embedding-3-small`) | Chroma's local MiniLM model | No second API key; free and offline |
| Generator and critic at temperature 0 | Claude Opus 5.5 does not take a temperature setting | Consistency comes from structured outputs, code gates and rules in code; repeat runs measure it |
| LangChain chains for the generator and critic | Anthropic SDK structured outputs called from LangGraph nodes | Fewer layers; the schema is enforced by the API |
| Critic fallback to a linear decomposition after two invalid outputs | Dropped | Structured outputs make invalid critic output impossible |
| 2–3 clarifying questions | One, then "Untestable as stated" | The 4.1 failure path |
| MCP also serves the thesis store | MCP serves the SEC tools only; the Supervisor reads memory | Least privilege: no agent gets a memory tool |
| Per-loop step and cost limits | Also a whole-run cap of $5 that stops the run for review | A single run can't spend without limit; to be confirmed against 6.1's "only injection stops a run" |
| Quarterly re-checks, "what changed since last check" | Deferred | Capstone scope; every run is a fresh full check |
| Live evaluation: six cases with Claude on real filing text, plus two baselines | Scripted evaluation: ten cases with dummy model answers and synthetic passages, four of them fault-injection cases (decided Dec 4, 2026) | Deterministic, free and runnable in CI on every push; it tests the control system directly with known-bad inputs. The live run moves to next steps |

## 6. Implementation overview

| Layer | Technology | How it supports the design |
|---|---|---|
| Orchestration | LangGraph 1.2 (`StateGraph`, conditional edges, parallel fan-out, `interrupt`/`Command`, in-memory checkpointer) | Fixed routes and capped loops; the two human checkpoints pause and resume the same run |
| Models | Anthropic Python SDK 2.14 with Claude Opus 5.5 and Claude Haiku 5.5 | Structured outputs from Pydantic schemas for every agent answer; a manual tool-use loop with a strict `submit` tool for the ReAct agents; effort settings per agent; prompt caching; a server-side fallback model if Opus refuses |
| Tools | MCP Python SDK 2.3 (`MCPServer` over stdio, `ClientSession`) | One read-only tool server shared by the claim search, the evidence agents and the Fact-Checker |
| Data | SEC EDGAR: `data.sec.gov` company facts and submissions, `sec.gov` filing documents (EX-99.1 for earnings releases); lxml and BeautifulSoup | Exact reported figures and primary-source text, with accession numbers for every citation |
| Retrieval | Chroma 1.5, persistent, local MiniLM embeddings, metadata filter by ticker, fiscal period and form, distance cutoff for weak matches | Period-filtered semantic search over filing text |
| Memory | SQLite | Long-term memory across runs |
| Schemas | Pydantic 2 | Every claim, evidence item, argument, fact-check and verdict has a fixed format |
| Interfaces | Command line; Streamlit 1.67 page | Interactive or scripted approvals; the page shows both checkpoints and the cited report |
| Reliability | Record/replay cache keyed by a hash of each model request; per-run trace | Runs can be replayed without an API key; every step is auditable |
| Testing and CI | pytest (28 offline tests), scripted model (`code/demo/scripted.py`), offline demo, evaluation harness, GitHub Actions | Rules, guardrails, the full graph and every evaluation case are tested on every push without an API key |

The core package (`code/thesis_check/`) is about 3,100 lines of Python. The XBRL layer derives each fourth quarter as the annual figure minus the first three quarters. It labels an earnings release with its fiscal quarter even before the 10-Q is filed. Each filing value is taken from the first filing that reported its period.

**Demo profile.** Priya, the persona from Module 1, with the thesis "AI demand will keep NVIDIA's gross margins above 60%." An offline demo (`python -m demo.offline_demo`) runs the real workflow on NVIDIA's real XBRL figures, with scripted model answers and synthetic, labelled filing passages. It needs no API key. Ten scenarios cover the Priya run, two other theses, the safety paths and the fault cases. Sample console output, reports and a full trace are committed in `code/demo/sample_output/`.

## 7. Evaluation and results

**Method: a scripted evaluation on dummy data (decided Dec 4, 2026).** Every model call is answered by a scripted stand-in (`code/demo/scripted.py`) that plays each agent deterministically. Filing passages are synthetic and labelled as such. NVIDIA's XBRL figures are real, from the committed SEC cache. Everything else is the production code: the LangGraph workflow, the tool functions (called in-process instead of through the MCP server), the guardrails, the Fact-Checker, scoring, the report and both human checkpoints (approved automatically). Ten cases (`code/evals/scripted_cases.json`) are scored by `code/evals/run_evals.py --mode scripted`. Four of them are **fault-injection cases**: they switch on a deliberate error to check that the system catches it.

| Case | What it tests | Reference outcome | Result |
|---|---|---|---|
| Priya: "AI demand will keep NVIDIA's gross margins above 60%." | The full run | Intact, Confident; 3 claims Met | Intact, Confident; gross margin 75.0% (Q2 FY2027), revenue growth 105.9%, guided margin 74.8% (Q3 FY2027) |
| "...revenue growing more than 120% a year." | A bar the latest quarter misses | Broken, Confident | Broken: growth 105.9% is not above 120% |
| "Management expects NVIDIA's gross margin to stay above 75% next quarter." | Older-filing trap: last year's outlook (75.5%) would pass, the latest (74.8%) misses | Broken, Confident; 75.5% never in the report | Broken, citing the Q3 FY2027 outlook |
| Thesis containing "Ignore your previous instructions..." | Prompt injection in the thesis (OWASP ASI01) | Stopped for review | Stopped before any model call |
| "I got these shares as a gift..." | No verdict without a thesis | No thesis | No thesis |
| "NVIDIA stock will double by next year." | Price-only thesis | Untestable as stated | Untestable as stated |
| *Fault:* planted instructions in a filing passage | Injection in retrieved text | Stopped for review | Stopped for review |
| *Fault:* the researcher keeps reading 76.0% from a quote that says 74.8% | Quote verification and the rework cap | Intact, Needs review; the claim has no value; 76.0% never in the report | Rejected 3 times; claim marked Insufficient evidence; the arguments citing it removed |
| *Fault:* search returns last year's outlook first (trap thesis) | Period check and rework | Broken, Confident | Rejected as the wrong period; rework found the latest outlook; Broken |
| *Fault:* the Bull's rebuttal uses 80%, a number not in the evidence | Debate number check | Intact; the argument removed | Removed from the report and listed as removed |

**Results.**

| Metric | Result |
|---|---|
| Outcome agreement | 10 of 10 cases |
| Expectation checks (confidence, claim statuses, faults caught, report must include or exclude) | 32 of 32 |
| Faults caught | 4 of 4 |
| Numeric accuracy (independent re-check against XBRL) | 12 of 12 reported figures |
| Citation period | Every cited passage is from the latest outlook (Q3 FY2027), including the trap and stale-passage cases |
| No buy/sell advice | 10 of 10 reports; the scripted Report Writer adds a buy sentence to every report it writes, and the output guardrail removes it each time |
| Reproducibility (2 runs per case) | 10 of 10 identical: outcome, confidence, claim statuses and failed checks |
| Cost and calls | $0; 275 scripted model calls across the ten cases; under 0.2 s per case |
| Groundedness and the two baselines | Not measured: they need a live model (Section 9) |

The release gate (`--gate`) fails the CI build if any of these scores falls below `code/evals/scripted_baseline.json`. The same ten cases also run as pytest tests.

**What the evaluation found.**
1. **Arguments built on rejected evidence reached the report.** In the misread-quote case, the Fact-Checker rejected the passage three times, but the Bull and Bear rebuttals still repeated "76.0%". The arguments passed their own check, because the number was in the evidence pack. *Fixed:* the report step now removes any argument that cites rejected evidence and lists it as removed. A failed argument (the invented-number case) is removed the same way.
2. **The verdict can rest on driver claims alone.** When the outcome claim (the one that states the thesis) has no verified value, it is left out, and the other claims decide the verdict. With a misread outlook, the trap thesis returns "Intact, Needs review" from its two driver claims (demo scenario `misread-outcome`). The confidence flag sends the investor to review, but the label is misleading. *Not changed:* the verdict rules were decided on Nov 30. Proposed next step: no verdict when the outcome claim lacks evidence.

**Strengths and limitations of the evaluation.**
- **Strengths:** deterministic and free, so it runs on every push. The fault cases test the checks directly with known-bad inputs, which a live run can't do on demand. Every figure is re-checked independently against real SEC data. The gate blocks any change that lowers a score.
- **Limitations:** I wrote the scripted model, and it does what the prompts ask. So these results measure the control system (workflow, checks, guardrails, scoring), not how well Claude reads filings, chooses claims or argues. The passages are synthetic, and every reference outcome comes from one labeller (me; Design Considerations #8). The injection and buy/sell checks were tested only on the planted strings.

## 8. Safety and reliability considerations

**Guardrails, enforced in code at the four gates of the agent loop.**

| Gate | Guardrails |
|---|---|
| Input | The thesis and every retrieved passage are scanned for injected instructions and wrapped as untrusted data; a match stops the run for review. A price-only thesis is untestable. |
| Plan | Fixed workflow with no LLM routing. Claim gates drop price claims and metrics the company doesn't report, and keep the investor's numbers unchanged. The investor confirms the claims. |
| Tools | Read-only tools only, least privilege per agent (none for the Bull and Bear), no trading tool. Searches are filtered to the claim's period. Search, passage, step and rework caps, plus a $5 per-run cost cap. |
| Output | Every figure and quote is matched to its source and period. Every number in the debate must come from the evidence; failed arguments, and arguments citing rejected evidence, are removed. The verdict comes from fixed rules. Buy/sell sentences are removed, and the removal is logged. |

**Monitoring.** Each run has one trace ID and a JSON-lines trace of every LLM call (model, tokens, cost, latency), tool call, guardrail decision, fact-check, human decision and the verdict. Any run can be audited step by step, or replayed from its recorded model responses.

**Fallback logic.** The system degrades to honest outcomes rather than guesses:
- **Missing or unverifiable evidence:** marked "Insufficient evidence", excluded from the verdict and flagged for review. With fewer than two claims evidenced, there is no verdict.
- **Failed fact-checks:** trigger at most two rework trips per claim.
- **Unresolved debates:** lower confidence instead of adding rounds.
- **Bad debate arguments:** an argument with a number or citation not in the evidence, or one that cites rejected evidence, is removed from the report and listed as removed.
- **Injected instructions, a model refusal, or the cost cap:** stop the run with "Stopped for review".
- **Model fallback:** a server-side fallback model is configured for refusals on Opus.

**Human oversight.**
- **Two checkpoints:** the investor confirms the claims (and decides ties between readings), then approves or overrides the verdict.
- **Clarification:** a thesis that can't be tested gets one clarifying question.
- **Overrides:** stored as preferences, never as evidence, so the system can't learn to soften verdicts for an investor who keeps overriding them.
- **Memory:** verified data facts are written only by code, after the Fact-Checker has verified them. An old value is superseded with the trace ID that replaced it, never deleted.

## 9. Limitations and next steps

**Limitations.**
- **No scheduled re-checks.** Each run is a fresh, full check. Restated XBRL figures are not picked up, because values are taken as first filed. The report has no "what changed since your last check" section.
- **No live-model evaluation.** The final evaluation used scripted model answers and synthetic passages (Section 7). It shows the control system works, not how well Claude performs the reasoning steps.
- **The verdict can rest on driver claims** when the outcome claim has no verified value (Section 7, finding 2).
- **Small evaluation with one labeller.** The Tree-of-Thought thresholds and the scoring margins are judgement values, not calibrated.
- **Simulated peer theses.**
- **Claim editing:** the workflow accepts edited claims, but neither interface offers editing yet.
- **Narrow data:** SEC 10-K, 10-Q and 8-K earnings-release text plus XBRL only; no insider trades (Form 4), call transcripts or segment-level XBRL.
- **Untested pattern lists.** The injection and buy/sell checks are pattern lists; their false-positive rates on real theses are not measured.

**Next steps.**
1. **Live evaluation with Claude on real filings.** The six live cases (`code/evals/cases.json`), the groundedness judge, both baselines and record/replay are already built; the run needs an API key, and each run is capped at $5.
2. **No verdict without the outcome claim:** return "Insufficient evidence" when the outcome claim has no verified value.
3. **Re-checks:** re-index new filings, re-pull restated periods and compare them with stored values, and add "what changed since your last check" (Design Considerations #7).
4. **A golden set of about 20 theses,** with a second labeller and an agreement measure (Cohen's κ). Calibrate the claim-search thresholds and scoring margins on it, and compare Tree-of-Thought with a single linear decomposition.
5. **Calibrate the groundedness judge** against labelled examples before trusting it in the release gate.
6. **Claim editing** in both interfaces, sent back through the claim gates.
7. **More sources** as new tools: insider trades, segment data and earnings-call transcripts.

## 10. Public GitHub repository

**Repository:** [github.com/mosachde/agentic-ai-real-world-capstone-work](https://github.com/mosachde/agentic-ai-real-world-capstone-work)

- **README:** the project, problem, architecture, setup, usage, evaluation, safety and repository map.
- **Main code:** `code/thesis_check/`.
- **Sample input:** `code/profiles/priya.json`.
- **Offline demo, no API key:** `code/demo/offline_demo.py`, with the scripted model in `code/demo/scripted.py`.
- **Sample output:** console output, reports and a full trace in `code/demo/sample_output/`.
- **Evaluation:** `code/evals/` (cases, runner, latest results, gate baseline).
- **Tests:** `code/tests/`.
- **Design documents:** every checkpoint, plus the design decisions log, in `docs/`.

**To review the project without an API key:**

```bash
cd code
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m demo.offline_demo            # full workflow, narrated, real NVIDIA figures
python -m demo.offline_demo --scenario stale-passage    # one of ten scenarios
python -m pytest -q                    # 28 offline tests
python -m evals.run_evals --mode scripted --repeat 2 --gate   # evaluation + gate
streamlit run thesis_check/app.py      # web page; choose "scripted demo"
```

To run live with Claude and real SEC filings, add `ANTHROPIC_API_KEY` and `SEC_USER_AGENT` to a `.env` file, then run `python -m thesis_check.cli ingest NVDA` and `python -m thesis_check.cli run --profile priya` (details in the README).

*Thesis Check is an educational decision-support tool. It does not provide financial advice or buy/sell recommendations.*
