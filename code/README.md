# Thesis Check: code

This folder holds Thesis Check: eight agents in one LangGraph workflow that test an investor's stock thesis against SEC filings and return a cited verdict of Intact, Weakening or Broken. The investor confirms the claims at the start and approves the verdict at the end.

The [main README](../README.md) covers the problem, the design and the evaluation. This page covers the code and how to run it.

## Layout

| Path | What it holds |
|---|---|
| `thesis_check/graph.py` | The Supervisor: the LangGraph workflow, its fixed routes and the two human checkpoints |
| `thesis_check/agents/` | The agents: Intake, Thesis Analyst (Tree-of-Thought), the two evidence agents (ReAct), Bull and Bear, Fact-Checker, Report Writer |
| `thesis_check/scoring.py` | Claim scoring and the verdict rules, in code |
| `thesis_check/guardrails.py` | Injection scan, price-claim gate, buy/sell wording check |
| `thesis_check/mcp_server.py`, `tools.py`, `toolimpl.py` | The MCP server of read-only SEC tools, and its client |
| `thesis_check/sec_data.py`, `financials.py`, `filings.py` | SEC EDGAR client, XBRL figures, filing download and Chroma search |
| `thesis_check/llm.py` | Claude calls: structured outputs, tool loop, record and replay, cost cap |
| `thesis_check/memory.py`, `tracing.py` | SQLite long-term memory; one JSON-lines trace per run |
| `thesis_check/schemas.py`, `config.py` | Pydantic schemas; models, budgets and thresholds |
| `thesis_check/cli.py`, `app.py` | Command line and Streamlit page |
| `demo/` | Offline demo with scripted model answers, plus sample output |
| `evals/` | Evaluation: scripted cases, live cases, the release-gate baseline and results |
| `tests/` | Offline tests; no API key needed |
| `profiles/priya.json` | Sample investor profile (a fictional persona) |
| `data/` | SEC cache for NVIDIA, simulated peer theses, recorded model responses |
| `research_agent/` | The course starter agent, unmodified, kept as a baseline ([its README](research_agent/README.md)) |

## Setup

Python 3.12. Run every command from this folder.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Run without an API key

These commands run the real workflow, guardrails, Fact-Checker and scoring at no cost. Model answers are scripted and filing passages are synthetic; NVIDIA's XBRL figures are real.

```bash
python -m demo.offline_demo                                  # Priya's thesis, step by step -> Intact
python -m demo.offline_demo --scenario trap                  # any of the ten scenarios below
python -m evals.run_evals --mode scripted --repeat 2 --gate  # the 10-case evaluation and its release gate
python -m pytest -q                                          # 28 offline tests
streamlit run thesis_check/app.py                            # web page; choose "scripted demo" mode
```

Scenarios: `priya`, `growth`, `trap`, `injection`, `price-only`, `no-thesis`, `misread-quote`, `stale-passage`, `invented-number`, `misread-outcome`.

## Run with Claude and real filings

Create `.env` in the repository root (it is git-ignored):

```bash
ANTHROPIC_API_KEY=your-key
SEC_USER_AGENT="Your Name you@example.com"   # SEC asks automated clients for a contact
```

```bash
python -m thesis_check.cli ingest NVDA               # download two years of 10-K, 10-Q and 8-K text; build the index
python -m thesis_check.cli run --profile priya       # you confirm the claims and approve the verdict
python -m thesis_check.cli run --ticker NVDA --thesis "Your thesis here" --auto-approve
python -m thesis_check.cli graph                     # print the agent graph (Mermaid)
```

Each run writes `report.md`, `trace.jsonl` and `state.json` to `runs/<trace ID>/`, and stops at $5 of model spend. Models and limits are set by the environment variables in [Configuration](../README.md#configuration).

*Thesis Check is an educational decision-support tool, not financial advice.*
