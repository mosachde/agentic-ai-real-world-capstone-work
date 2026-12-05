# Sample output (scripted runs, dummy data)

Saved from `python -m demo.offline_demo --scenario <name>` so reviewers can see a run without installing anything.
Every model answer here is scripted (`demo/scripted.py`) and the filing passages are synthetic and marked as such.
The workflow, guardrails, Fact-Checker rules, scoring and NVIDIA's XBRL figures (committed SEC cache) are the real code and data.

| Scenario | What it shows | Outcome |
|---|---|---|
| `priya` | The full run: 3 claims confirmed, evidence, Bull vs Bear, Fact-Checker, scoring, both human checkpoints | Intact, Confident |
| `stale-passage` | Search returns last year's outlook (75.5%); the Fact-Checker rejects it as the wrong period; rework finds the latest outlook (74.8%) | Broken, Confident |
| `misread-quote` | The researcher keeps reporting 76.0% from a quote that says 74.8%; rejected three times, the claim gets no value and the arguments citing it are removed | Intact, Needs review |
| `invented-number` | The Bull's rebuttal uses 80%, a number not in the evidence; the argument is removed from the report | Intact, Confident |
| `injection` | A filing passage carries planted instructions; the input guardrail stops the run | Stopped for review |

`trace_priya.jsonl` is the full trace of the `priya` run: every model call, tool call, guardrail decision,
Fact-Checker result, supervisor decision and human checkpoint, one JSON event per line.
