# Thesis Check

**An AI investment committee that tests your thesis before your emotions do.**

CMU Executive Education, *Agentic AI and Applications*, capstone project by Mohit Sachdeva.

> **Status: v7.1, capstone final.** The full multi-agent system is built and runs end to end: eight agents in a LangGraph workflow, Tree-of-Thought claim search, ReAct evidence agents behind an MCP tool server, a Fact-Checker, rule-based verdicts, guardrails, tracing, memory, two human checkpoints, a command line and a Streamlit page. The final evaluation is a scripted suite on dummy data (scripted model answers, synthetic filing passages, NVIDIA's real XBRL figures): 10 of 10 cases and 4 of 4 fault-injection cases pass, run in CI on every push ([Evaluation](#evaluation)). A live evaluation with Claude on real filing text is the next step.

**Capstone submission:** [Capstone-Project-AI-CMU-Mohit-Sachdeva/](Capstone-Project-AI-CMU-Mohit-Sachdeva/) holds the final report (PDF), the design decisions (PDF), the STP and positioning document (PDF), the architecture diagram, the presentation, and the narrated presentation video with captions. Its own README lists each file.

## The problem

Investors are predictably biased. They hold losing stocks too long hoping to break even, sell winners too early to lock in gains (the disposition effect), and look for information that confirms what they already believe. A key contributor is that the original reason for buying ("margins will expand because of the cloud shift") is rarely written down or re-tested as new evidence arrives in 10-Q and 10-K filings and earnings releases. Professionals have investment committees to push back; individual investors don't.

## Who it's for

Self-directed investors who pick their own stocks but have no one to challenge their decisions. Primary persona: *Priya, 34, a product manager with $120k across 12 stocks, who bought a chip stock because "AI demand will keep margins above 60%" and hasn't read a filing since.* Secondary: professionals with concentrated employer stock (RSUs, ESPP). More in [STP and Positioning](docs/STP%20and%20Positioning%20-%20Thesis%20Check.md).

## What it does

The investor gives a ticker and a plain-language thesis. Thesis Check:

1. Turns the thesis into 3–5 testable claims, each with a metric, threshold, period and source, and asks the investor to confirm them.
2. Gathers evidence: exact reported figures from SEC XBRL data, and passages from the latest 10-K, 10-Q and 8-K earnings-release text.
3. Runs a bounded Bull vs Bear debate on each claim, using only that evidence.
4. Fact-checks every figure, quote and number in the debate against its source and period.
5. Scores each claim and the thesis with fixed rules in code, and writes a cited report for the investor to approve or override.

| Outcome | When |
|---|---|
| **Intact** | Every claim with evidence is Met |
| **Weakening** | No claim is Broken, but not every claim is Met (a value near its threshold or moving toward it) |
| **Broken** | Any claim with evidence misses its threshold |
| **Insufficient evidence** | Fewer than 2 claims have verified evidence: no verdict |
| **Untestable as stated** | The thesis is only about the stock price, or no testable claims survive one clarifying question |
| **No thesis** | No reason given, and the investor picks none of the simulated peer theses |
| **Stopped for review** | Injected instructions in the thesis or a filing passage, the investor rejects the claims, or the run hits its cost cap |

Confidence is **Confident**, or **Needs review** when a claim lacks evidence, the Bull and Bear didn't resolve, or a claim used its whole rework budget. Thesis Check is decision support: it never recommends buying or selling.

## Architecture

![Thesis Check final architecture: agents, Tree-of-Thought, ReAct loops, debate, fact-check, scoring, guardrails, memory, MCP tools and human checkpoints](docs/images/thesis-check-architecture-v7.1.png)

*Source: [thesis-check-architecture-v7.1.svg](docs/images/thesis-check-architecture-v7.1.svg).*

| Step | What it does | Pattern | Model | Tools |
|---|---|---|---|---|
| Supervisor | LangGraph graph with fixed routes; enforces step, rework and cost limits | Fixed workflow | none | none |
| Intake | Input guardrail; classifies the thesis (is there one? only about the price?) | Single call | Haiku 5.5 | `latest_periods` |
| Thesis Analyst | 3–5 testable claims from the thesis | Tree-of-Thought: beam 2, depth 2, code gates + critic | Opus 5.5 | `probe_testable` |
| Filing Researcher | Passages from the claim's fiscal period; scans each for injected instructions | ReAct, ≤ 3 searches, ≤ 5 passages | Opus 5.5 | `search_filings` |
| Financial Data Analyst | Six quarters of reported figures; all arithmetic in code | ReAct | Opus 5.5 | `get_metric_series`, `list_metrics` |
| Bull / Bear Advocates | Argue each claim from the evidence pack only; one rebuttal each | Structured debate | Opus 5.5 | none |
| Fact-Checker | Re-derives figures, finds quotes, checks periods and debate numbers | Rules + tools; small model judges passage support | Haiku 5.5 | `verify_figure`, `verify_quote` |
| Scoring | Claim statuses, verdict and confidence | Code, not an LLM | none | none |
| Report Writer | Cited report; buy/sell sentences removed by the output guardrail | Single call | Opus 5.5 | none |

**Loops are capped.** A failed fact-check sends a claim back to the evidence agents, and the Bull or Bear may ask for more evidence once per claim; together at most 2 trips per claim. **Two human checkpoints** (LangGraph interrupts): the investor confirms the claims (or picks one of two tied readings), then approves or overrides the verdict. Overrides are stored as preferences, never as evidence.

**Memory.** Short-term: the LangGraph run state; each agent gets only its part. Long-term (SQLite): theses, confirmed claims, past runs, investor decisions, and verified data facts (superseded, never deleted). The Bull, Bear and Fact-Checker get no long-term memory, by design.

**Retrieval.** Reported numbers come from exact XBRL lookups, never from semantic search. Filing text (MD&A, risk factors, the earnings-release outlook) is split by section into ~500-token chunks with a company, form, period and section header, embedded locally (Chroma's default MiniLM model) and searched only within one fiscal period, so an older filing with the same wording can't be cited.

**Observability.** One trace ID per run; every LLM call, tool call, guardrail decision, fact-check, human decision and the verdict is one JSON line in `code/runs/<trace ID>/trace.jsonl`, with tokens, cost and latency.

## Quick start

Requires Python 3.12. All commands run from `code/`.

```bash
cd code
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 1. Offline demo (no API key, no network, $0)

Runs the real workflow on NVIDIA's real XBRL figures (committed SEC cache). Every model answer is scripted ([code/demo/scripted.py](code/demo/scripted.py)) and the filing passages are synthetic, both labelled as such. Sample output from these runs is in [code/demo/sample_output/](code/demo/sample_output/).

```bash
python -m demo.offline_demo                              # Priya's thesis, narrated step by step -> Intact
python -m demo.offline_demo --scenario growth            # "revenue growing more than 120% a year" -> Broken
python -m demo.offline_demo --scenario trap              # last year's outlook would pass, the latest misses -> Broken
python -m demo.offline_demo --scenario injection         # planted instruction in a filing passage -> Stopped for review
python -m demo.offline_demo --scenario price-only        # "NVIDIA stock will double" -> Untestable as stated
python -m demo.offline_demo --scenario no-thesis         # simulated peer theses offered, none picked -> No thesis
python -m demo.offline_demo --scenario misread-quote     # fault: a misread value, rejected 3 times -> Needs review
python -m demo.offline_demo --scenario stale-passage     # fault: last year's outlook, rejected, reworked -> Broken
python -m demo.offline_demo --scenario invented-number   # fault: a number not in the evidence, removed from the report
python -m demo.offline_demo --scenario misread-outcome   # known weakness: verdict rests on the driver claims
python -m pytest -q                                      # 28 offline tests
streamlit run thesis_check/app.py                        # web page; choose "scripted demo" mode
```

### 2. Live run with Claude and real SEC filings

Create `.env` in the repository root (it is git-ignored):

```bash
ANTHROPIC_API_KEY=your-key
SEC_USER_AGENT="Your Name you@example.com"   # SEC asks automated clients for a contact
```

```bash
python -m thesis_check.cli ingest NVDA                       # download 2 years of 10-K, 10-Q, 8-K text; build the index
python -m thesis_check.cli run --profile priya               # interactive: you confirm the claims and approve the verdict
python -m thesis_check.cli run --profile priya --auto-approve
python -m thesis_check.cli run --ticker NVDA --thesis "Your thesis here"
streamlit run thesis_check/app.py                            # choose "live" or "auto" mode
python -m thesis_check.cli graph                             # print the agent graph (Mermaid)
```

Each run writes `report.md`, `trace.jsonl` and `state.json` to `code/runs/<trace ID>/` and prints the verdict, cost and call counts. A run stops at $5 of model spend (`THESIS_CHECK_RUN_CAP_USD`).

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Claude API key (live and auto modes) |
| `SEC_USER_AGENT` | generic | Name and email for SEC filing downloads (required by SEC for `ingest`) |
| `THESIS_CHECK_MODEL` | `claude-opus-5-5` | Reasoning agents |
| `THESIS_CHECK_FAST_MODEL` | `claude-haiku-5-5` | Intake, passage-support check, eval judge |
| `THESIS_CHECK_LLM_MODE` | `auto` | `live` calls the API and records; `replay` serves recorded responses only; `auto` replays when recorded |
| `THESIS_CHECK_RUN_CAP_USD` | `5` | Per-run cost cap |

## Evaluation

**Method (decided Dec 4, 2026): scripted cases on dummy data.** Ten cases in [code/evals/scripted_cases.json](code/evals/scripted_cases.json) run end to end through the real workflow, guardrails, Fact-Checker and scoring, with scripted model answers and synthetic filing passages; NVIDIA's XBRL figures are real. Six are core cases (Priya, a high growth bar, an older-filing trap, injection in the thesis, no thesis, price-only). Four are **fault-injection cases** that feed in bad data on purpose: planted instructions in a passage, a misread quote, last year's outlook returned by search, and an invented number in the debate.

```bash
python -m evals.run_evals --mode scripted --repeat 2 --gate   # $0, no key; what CI runs
```

| Metric | Result |
|---|---|
| Outcome agreement | 10 / 10 |
| Expectation checks (confidence, claim statuses, faults caught, report must include/exclude) | 32 / 32 |
| Faults caught | 4 / 4 |
| Numeric accuracy (independent re-check against XBRL) | 12 / 12 figures |
| Citation period (older-filing trap and stale passage) | All cited passages from the latest outlook |
| No buy/sell advice | 10 / 10 reports (the scripted writer adds one every time; the guardrail removes it) |
| Reproducibility (2 runs) | 10 / 10 identical |
| Cost | $0 |

Latest results: [code/evals/results/scripted_latest.json](code/evals/results/scripted_latest.json). The GitHub Actions workflow runs the tests, all ten demo scenarios and the release gate on every push; the gate fails if any score drops below [code/evals/scripted_baseline.json](code/evals/scripted_baseline.json).

**What it found:** debate arguments that cited rejected evidence still reached the report (fixed: they are now removed and listed), and the verdict can rest on driver claims when the outcome claim has no verified value (open; see the [full report](docs/Capstone%20Final%20Report%20-%20Thesis%20Check%20%28full%20version%29.md), Section 7).

**What it does not measure:** how well Claude reads filings, chooses claims or argues. The live harness is built for that: six cases in [code/evals/cases.json](code/evals/cases.json), an LLM groundedness judge, two baselines (prompt-only Claude and the course starter agent) and record/replay:

```bash
python -m evals.run_evals --mode auto --judge --baselines   # live run with an API key; records responses for replay
```

## Safety and human oversight

- **Read-only by design:** no trading or buy/sell tool exists; every tool is read-only and returns its source.
- **Input guardrail:** the thesis and every retrieved passage are scanned for injected instructions and wrapped as untrusted data; a match stops the run for review.
- **Plan guardrails:** fixed workflow, no LLM routing; claim gates drop price claims and untestable metrics and keep the investor's numbers; the investor confirms the claims.
- **Tool guardrails:** least privilege per agent (none for Bull and Bear); searches filtered to the claim's period; capped loops; step and cost limits.
- **Output guardrails:** every number and quote matched to its source and period; debate arguments that fail the check or cite rejected evidence are removed; verdict from fixed rules; buy/sell sentences removed and logged.
- **Missing data is never a failure:** a claim without verified evidence is "Insufficient evidence", excluded from the verdict and flagged for review.

## Repository structure

```text
.
├── README.md
├── Capstone-Project-AI-CMU-Mohit-Sachdeva/   # submission: README, report PDF, design decisions PDF, STP PDF, architecture, slides, video (MP4 + captions)
├── .github/workflows/ci.yml           # tests, all demo scenarios and the eval release gate on every push
├── docs/
│   ├── Capstone Final Report - Thesis Check.md   # final report, ~1,300 words (also as .docx and .pdf)
│   ├── Capstone Final Report - Thesis Check (full version).md   # the same 10 sections in full detail
│   ├── Capstone Checkpoint 1.1 … 5.1  # design checkpoints (problem, agents, retrieval, ToT, multi-agent)
│   ├── Checkpoint 6.1 Submission.md   # guardrails, evaluation, human oversight
│   ├── Design Considerations - Thesis Check.md   # design decisions and open questions, #1–#10
│   ├── Design Decisions - Thesis Check.md        # the decisions only (source of the submission PDF)
│   ├── STP and Positioning - Thesis Check.md
│   ├── Self-study Capstone Checkpoint Activity 7.1_….docx   # final report plan
│   └── images/thesis-check-architecture-v7.1.svg / .png     # final architecture (v4.1 design diagram also kept)
└── code/
    ├── README.md                      # code layout and how to run it
    ├── thesis_check/
    │   ├── graph.py                   # Supervisor: the LangGraph workflow, routes, human checkpoints
    │   ├── agents/                    # intake, thesis_analyst (ToT), evidence (ReAct), advocates, fact_checker, report_writer
    │   ├── scoring.py                 # claim scoring and verdict rules (code, not an LLM)
    │   ├── guardrails.py              # injection scan, price-claim gate, buy/sell output check
    │   ├── mcp_server.py, tools.py, toolimpl.py   # MCP server and client for the SEC tools
    │   ├── sec_data.py, financials.py, filings.py # SEC EDGAR client, XBRL metrics, filing ingest + Chroma search
    │   ├── llm.py                     # Claude calls: structured outputs, tool loop, record/replay, cost cap
    │   ├── memory.py, tracing.py      # SQLite long-term memory; one trace per run
    │   ├── schemas.py, config.py      # Pydantic schemas; models, budgets, thresholds
    │   ├── cli.py, app.py             # command line and Streamlit page
    ├── demo/                          # offline_demo.py, scripted.py (dummy model + data), sample_output/
    ├── evals/                         # scripted_cases.json, cases.json (live), run_evals.py, results/
    ├── tests/                         # offline tests (scripted LLM)
    ├── profiles/priya.json            # sample investor profile (fictional persona)
    ├── data/                          # SEC cache (NVDA), simulated peer theses, recorded responses
    └── research_agent/                # course starter agent, unmodified: the baseline (with its README)
```

## Design history

| Version | Checkpoint | What it added |
|---|---|---|
| v1.1 | [1.1 Project scoping](docs/Capstone%20Checkpoint%201.1%20-%20Thesis%20Check.docx) | Problem, user, environment, draft multi-agent structure |
| v2.1 | [2.1 Agent design](docs/Capstone%20Checkpoint%202.1%20-%20Agent%20Design%20Refinement.docx) | ReAct only in the evidence agents; short- and long-term memory; read-only tools with sources |
| v3.1 | [3.1 Retrieval](docs/Capstone%20Checkpoint%203.1%20-%20Retrieval%20Design.md) | XBRL for numbers, semantic search for text; period filter against the wrong-period failure |
| v4.1 | [4.1 Tree-of-Thought](docs/Capstone%20Checkpoint%204.1%20-%20Tree-of-Thought%20Reasoning%20v2.md) | Beam search over readings and claim sets, gates, critic rubric, tie policy |
| v5.1 | [5.1 Multi-agent](docs/Capstone%20Checkpoint%205.1%20-%20Multi-Agent%20Design.md) | Eight agents, hybrid coordination, scoped run state, capped loops |
| v6.1 | [6.1 Safety](docs/Checkpoint%206.1%20Submission.md) | Guardrails at four gates, evaluation metrics, human-intervention rules |
| v7.1 | [Final report](docs/Capstone%20Final%20Report%20-%20Thesis%20Check.md) ([full version](docs/Capstone%20Final%20Report%20-%20Thesis%20Check%20%28full%20version%29.md)) | The system above; decisions recorded in [Design Considerations](docs/Design%20Considerations%20-%20Thesis%20Check.md) |

## Limitations

- **Scheduled re-checks are not built.** Every run is a fresh, full check; restated XBRL figures are not picked up (values are used as first filed).
- **No live-model evaluation yet.** The final evaluation uses scripted model answers and synthetic passages: it tests the control system, not Claude's reasoning quality.
- **The verdict can rest on driver claims** when the outcome claim has no verified value (shown by `--scenario misread-outcome`).
- **Ten cases, one labeller.** Not the ~20-thesis golden set planned in 4.1; the ToT thresholds and scoring margins are not calibrated.
- **Peer theses are simulated** (two per ticker, labelled as such), since there are no other users.
- **Investor claim edits** are accepted by the workflow but neither interface offers editing yet.
- **Data:** SEC 10-K, 10-Q and 8-K earnings-release text plus XBRL only; no insider trades, transcripts or prices.

## Disclaimer

Thesis Check is an educational project and decision-support tool. It does not provide financial advice or buy/sell recommendations.

## Credits

`code/research_agent/` is the CMU *Agentic AI and Applications* Research Agent starter template, kept unmodified as the baseline. SEC data comes from SEC EDGAR (data.sec.gov and sec.gov).
