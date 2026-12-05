# Thesis Check: Design Decisions

Mohit Sachdeva | CMU Agentic AI and Applications | Capstone | December 2026

The design choices behind Thesis Check as built. Each entry gives the decision and how the system applies it. The working log, with the alternatives considered, is in [Design Considerations](Design%20Considerations%20-%20Thesis%20Check.md).

## 1. Verdict rules, computed in code

**Decided Nov 30, 2026** (`code/thesis_check/scoring.py`). One Broken claim breaks the thesis, and missing evidence is never treated as a failure.

| Level | Label | Rule |
|---|---|---|
| Claim | Met | The latest value meets the threshold. |
| Claim | Weakening | It meets the threshold but is within 2 points (% metrics) or 5% (dollar amounts) of it, or has moved toward it two quarters running. |
| Claim | Broken | The latest value, or management's guidance, misses the threshold. |
| Claim | Insufficient evidence | No verified value for the claim's period. Never counted as Broken. |
| Thesis | Broken | Any claim with evidence is Broken. |
| Thesis | Intact | Every claim with evidence is Met. |
| Thesis | Weakening | Anything else. |
| Thesis | Insufficient evidence | Fewer than 2 claims have verified evidence: no verdict. |

- **Contradicted vs. unavailable:**
  - Broken needs a verified value that misses the threshold.
  - Three cases give "Insufficient evidence": nothing recent is found, the company doesn't report the metric, or the evidence still fails the fact-check after two reworks.
- **Confidence:** two levels. "Needs review" applies if any claim lacks evidence, a Bull/Bear debate stayed unresolved, or a claim used its whole rework budget. Otherwise the confidence is "Confident".
- **Separate outcomes:** "Untestable as stated", "No thesis" and "Stopped for review" end the run before scoring.
- **Where the rules live:** plain Python with unit tests. The margins are settings in `config.py`.

## 2. No verdict without a thesis

If the investor has no thesis, the run offers at most two peer theses. For the capstone these are simulated, two per ticker, and labelled SIMULATED in the file and on screen. If the investor picks neither, the run ends with "No thesis" and no verdict.

## 3. Memory of verified data facts

- **Reads:** the Supervisor passes saved facts to the Financial Data Analyst in its prompt. No agent has a memory tool.
- **Writes:** code saves facts at the end of a run, and only after the Fact-Checker has verified the evidence they came from. Each fact is saved per company, with the run's trace ID.

## 4. Evidence requests from the debate are capped

The Bull or Bear may ask for more evidence once per claim. A request counts toward the same limit as fact-check rework: two trips back to the evidence agents per claim. A fixed rule grants the first request if the budget has room. The claim then gets a fresh debate on the updated evidence. An unresolved debate lowers confidence instead of adding rounds.

## 5. Tree-of-Thought claim search settings

| Setting | Value |
|---|---|
| Search shape | Beam width 2, depth 2: three readings, then three claim sets for each of the top two |
| Tie margin | 0.25 points (1–5 scale): within it, the investor chooses between two readings |
| Claim-set cutoff | Weighted score below 3.5 is pruned |
| Faithfulness floor | Faithful below 3 is pruned at either depth |
| Rubric weights | Faithful 30%, Covers the chain 25%, Could fail 25%, Distinct 10%, Clear 10% |
| Budget | At most 14 LLM calls and 20 testability probes, enforced in code |

- The text testability probe uses the same search and similarity cutoff as the Filing Researcher, so "testable at decomposition" means "findable at research".
- Structured outputs guarantee the critic's answer matches its schema, so no fallback is needed.
- If nothing survives, the analyst asks one clarifying question. After that, the run ends "Untestable as stated".

## 6. Guardrails and monitoring, in code

- **Injection scan:** a fixed pattern list runs over the thesis and every retrieved passage. A match stops the run as "Stopped for review".
- **Buy/sell check:** a matching sentence in the report is replaced, not the whole report. Verdict words such as "Broken" stay allowed.
- **Debate output check:** an argument is removed from the report, and listed as removed, if it:
  - fails the Fact-Checker; or
  - cites evidence the Fact-Checker rejected.
- **Trace:** one trace ID per run. Every LLM call, tool call, guardrail decision, fact-check, human decision and the verdict is one JSON line, with cost and latency.
- **Release gate:** CI fails if any deterministic score drops: outcome agreement, numeric accuracy, citation period, no buy/sell advice, expectation checks, faults caught and reproducibility.

## 7. Every run is a fresh, full check

**Decided Nov 30, 2026.** Scheduled re-checks are left out of the capstone.
- Each run fetches claims, XBRL figures and filing passages again for the latest periods. Nothing verified earlier is reused as evidence.
- XBRL values are used as originally filed: the earliest filing for each period.

## 8. Stored facts are superseded, never edited

A saved fact is never edited in place. A new value supersedes it and keeps the trace ID of the run that verified it, so the history stays auditable.

## 9. Final evaluation on dummy data

**Decided Dec 4, 2026.** The evaluation runs on scripted model answers and synthetic filing passages. NVIDIA's XBRL figures are real, and the workflow, guardrails, Fact-Checker and scoring are the production code.
- **Cases:** ten, including four that feed in bad data on purpose:
  - a misread quote;
  - last year's outlook returned by search;
  - an invented debate number;
  - planted instructions in a filing.
- **Results:** 10 of 10 outcomes, 32 of 32 checks, 4 of 4 faults caught, and the same results on a second run, at $0.
- **Where it runs:** in CI on every push.
- **What it tests:** the control system: the workflow, checks, guardrails and scoring.

## 10. Other build decisions

- **Embeddings:** Chroma's local MiniLM model, instead of an API embedding model. This needs no second API key and works offline.
- **Model calls:**
  - Anthropic SDK structured outputs, called from LangGraph nodes, instead of LangChain chains. This means fewer layers, and the API enforces the schema.
  - Claude Opus 5.5 has no temperature setting. Consistency comes from structured outputs, code gates and rules in code.
- **MCP:** the server provides only the SEC tools. The Supervisor reads memory, so no agent gets a memory tool.
- **Human checkpoints:** exactly two. The investor confirms the claims and approves or overrides the verdict. An override is stored as a preference, never as evidence.
