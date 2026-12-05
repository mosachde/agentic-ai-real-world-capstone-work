# Thesis Check: Design Considerations

Mohit Sachdeva · CMU Agentic AI capstone · Started Oct 17, 2026

Open design points to revisit before they are finalized in a checkpoint or the final report. Each entry records the idea, why it matters, and the questions still open.

| # | Consideration | Source | Status |
|---|---|---|---|
| 1 | Verdict scoring rubric | Feedback on Checkpoints 1.1 and 5.1 | Decided Nov 30, 2026; built in 7.1 (margins to calibrate) |
| 2 | Unclear thesis: offer at most 2 peer theses, otherwise block the run | Own product decision | Built in 7.1 with simulated peer theses; open for a real product |
| 3 | How the evidence agents read and write "data facts" memory | Review of Checkpoint 2.1 | Built in 7.1 (staleness open, see #7) |
| 4 | Bull/Bear requests for more evidence: an unbounded loop | Review of Checkpoint 2.1 | Built in 7.1 |
| 5 | Tree-of-Thought claim search: provisional thresholds, weights and budget | Checkpoint 4.1 | Built in 7.1 with provisional values; calibration open |
| 6 | Safety design: details of the guardrails and metrics added in 6.1 | Checkpoint 6.1 | Built in 7.1; run cost cap to confirm; judge calibration open |
| 7 | Re-checks: refreshing previously verified information when new filings arrive | Feedback on Checkpoint 5.1 | Deferred Nov 30, 2026: a stated limitation |
| 8 | Reliability of the evaluation itself, and correcting stored information found to be wrong | Feedback on Checkpoint 6.1 | Partly addressed in 7.1; open |
| 9 | Final evaluation on dummy data instead of a live run | Own decision, Checkpoint 7.1 | Decided Dec 4, 2026; built. Live run is a next step |
| 10 | Verdict when the outcome claim has no verified value | Found by the scripted evaluation | Open: proposed rule change, not built |

---

## 1. Verdict scoring rubric

**Source:** feedback on Checkpoint 1.1; raised again in feedback on Checkpoint 5.1 (recorded Nov 14, 2026).

**Checkpoint 5.1 feedback.** Two of the reviewer's three suggestions belong here:

- "Consider defining the specific conditions under which the system assigns the verdicts Intact, Weakening, or Broken." This is the second time a reviewer has asked for it, which is another reason to settle the rubric next. The claim-level scoring rules (open question below) are those conditions.
- "Clarify how the system distinguishes between evidence that contradicts an investment claim and information that is simply unavailable or insufficient." See the open question "Contradicted vs. unavailable" below.

The third suggestion, refreshing verified information when new filings arrive, is entry #7.

**The gap.** The design lists three verdicts (Intact, Weakening, Broken), but the step from claim-level evidence to the overall verdict is not written down. Without a rule, the LLM decides the verdict, and two runs on the same filing could disagree.

**Proposal.** A small, explicit scoring rubric:

1. Score each of the 3–5 claims as **Met**, **Weakening** or **Broken**.
2. Combine the claim scores with fixed rules:

| Condition | Verdict |
|---|---|
| 0 Broken **and** at least 80% of claims Met | **Intact** |
| 2 or more Broken | **Broken** |
| Anything else | **Weakening** |

**Benefit.** The verdict becomes reproducible: the same filing gives the same answer. Because the rule is plain code rather than an LLM judgment, it can be unit-tested with pytest and checked in evaluation (run twice, compare).

**Why it is next (Checkpoint 6.1, Nov 14, 2026).** Checkpoint 6.1 says unresolved Bull/Bear disagreement or a spent rework budget lowers confidence, and that low confidence is flagged for the investor. That human-intervention rule is only concrete once the confidence levels below are defined. The 6.1 metric "two runs agree" also tests this rubric.

**Open questions to resolve when revisiting:**
- **The 80% threshold in practice.** With 3 or 4 claims, 80% Met means *all* claims Met (2/3 = 67%, 3/4 = 75%). Only with 5 claims does it allow one non-Met claim (4/5). Is that intended, or should the rule be stated as counts?
- **Exactly 1 Broken** always gives Weakening. Should one critical claim (e.g., the core margin claim) be able to break the thesis on its own? This would mean claim weights or a "core claim" flag.
- **How claims with insufficient evidence count.** Excluded from the denominator? Counted as Weakening? Do they lower confidence instead of changing the verdict?
- **Contradicted vs. unavailable** (Checkpoint 5.1 feedback).
  - **What the design already does:** it keeps the two apart in principle. When nothing recent answers a claim, the claim is marked "insufficient evidence" rather than guessed (Checkpoints 2.1 and 3.1). In the 3.1 example and the draft rule above (Broken = threshold missed), Broken comes with cited evidence that the threshold was missed.
  - **Still to define:** which cases count as unavailable. The candidates are:
    - No recent passage or figure is found.
    - The company doesn't report the metric.
    - Evidence still fails the fact-check after two rework loops.
  - **Also open:** how each case is shown to the investor, so a gap is never read as a failing claim.
- **How "Untestable as stated"** (from the vague-thesis handling) fits in. It is probably a separate path that runs before the rubric and never reaches it.
- **Claim-level scoring rules.** What makes a single claim Met vs Weakening vs Broken? For example: Met = threshold satisfied in the latest period; Weakening = satisfied, but trending toward the threshold or within a margin of it; Broken = threshold missed. The trend window and margin need defining.
- **Confidence vs verdict.** Bull/bear disagreement and fact-check results should probably set a separate *confidence* level (High / Medium / Low) rather than change the verdict itself.
- **Where the rubric lives.** Procedural memory (a versioned rules file in Git), applied by deterministic code, not by an LLM prompt.
- **Define the labels in the checkpoint doc.** Checkpoint 2.1 uses Met/Broken for claims and Intact/Weakening for the thesis, and calls "Untestable as stated" a "fourth outcome", but never lists the three verdicts. Once the rubric is settled, state both label sets in one line so a reader can tell claim scores from thesis verdicts.

**Decision (Nov 30, 2026; built in Checkpoint 7.1, `code/thesis_check/scoring.py`).** The proposal above was replaced by a stricter rule:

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

How the open questions were answered:
- **80% threshold and "exactly 1 Broken".** Replaced: one Broken claim breaks the thesis. There are no claim weights.
- **Insufficient evidence.** Left out of the verdict, never counted as a failure, and it lowers confidence.
- **Contradicted vs. unavailable.** Broken needs a verified value that misses the threshold. All three unavailable cases (nothing recent found, the metric isn't reported, evidence still fails the fact-check after two reworks) give "Insufficient evidence". The report lists those claims under "Why this verdict".
- **Untestable as stated.** A separate path that ends before scoring, like "No thesis" and "Stopped for review".
- **Confidence.** Two levels instead of three. "Needs review" applies if any claim lacks evidence, any Bull/Bear debate stayed unresolved, or any claim used its whole rework budget; otherwise "Confident".
- **Where the rubric lives.** Plain Python with unit tests (`code/tests/test_thesis_check.py`). The margins are settings in `code/thesis_check/config.py`.

**Still open:** the 2-point and 5% margins and the two-quarter trend window are my judgement, not calibrated values.

---

## 2. Unclear thesis: offer at most 2 peer theses, otherwise block the run

**Source:** own product decision (provisional; to be refined).

**Context.** Some users have no real thesis at all. The stock was a gift, a random purchase, or bought on a tip. The vague-thesis handling (clarification loop, "Untestable as stated" verdict, price-based claims excluded) covers users who have *some* belief that can be made specific. This point covers users who have none.

**Decision (provisional):**
1. The Thesis Analyst looks at the theses of **other users who hold the same ticker**.
2. It presents **at most 2** candidate theses.
3. The user picks one, and the test runs on it.
4. If the user doesn't like either option, the run is **not allowed**. No verdict and no limited mode for this case.

**Rationale.** It forces the user to commit to a real, testable thesis instead of running checks on nothing, which fits the product's purpose of deciding on evidence, not emotion.

**Checkpoint 6.1 (Nov 14, 2026).** The 6.1 safety metric "no verdict without a confirmed thesis" holds whichever way this is decided, so this point can wait.

**Open questions to resolve when revisiting:**
- **Few users per ticker.** Early on, a ticker may have no peer theses. Fall back to seeded template theses per sector or company?
- **Privacy.** Peer theses must be anonymized and aggregated; never show another user's holdings or identity.
- **Herding risk.** Adopting someone else's thesis is close to the herding bias the product counters. Should the user be asked to restate the chosen thesis in their own words, or confirm the thresholds?
- **Choosing the 2 theses.** Most common? Most testable? One bullish-leaning and one more cautious?
- **Is blocking too strict?** Measure how many users drop off at this step once it is built.
- **Evaluation.** Add a "no thesis / gift stock" case to the golden test set. Expected behavior: offers at most 2 theses and never issues a verdict without a confirmed thesis.

**Decision for the capstone (Nov 30, 2026; built in Checkpoint 7.1).** There are no other users yet, so the peer theses are simulated:
- Two example theses per ticker, in `code/data/peer_theses_simulated.json`, labelled SIMULATED in the file and on screen.
- At most 2 are shown. If the investor picks neither, the run ends with "No thesis" and no verdict.
- This answers "few users per ticker" (seeded theses stand in) and "privacy" (no real user's thesis is used).
- The evaluation includes a "no thesis" case (`code/evals/cases.json`).

**Still open for a real product:** herding risk, how to choose the 2 theses, and measuring drop-off.

---

## 3. How the evidence agents read and write "data facts" memory

**Source:** review of Checkpoint 2.1 (Oct 21, 2026).

**The gap.** The memory table and Figure 1 give the Filing Researcher and the Financial Data Analyst semantic memory: where a company reports a figure, and how it labels its line items. But the tools table lists the thesis and run-history store only for the Supervisor, Thesis Analyst and Report Writer. The design does not say how the evidence agents read these facts, or who saves new ones.

**Why it matters.** This is the one place the system learns from its own runs. A wrong fact (e.g., a mislabeled line item) would be reused on every later check of that company without anyone noticing.

**Proposal.**
1. **Reads:** the Supervisor loads the relevant data facts into each evidence agent's scoped view at the start of the run. Neither agent needs a memory tool, which keeps least privilege intact.
2. **Writes:** a fact is saved only after the Fact-Checker has verified the evidence it came from, by code at the end of the run, never by an agent mid-loop.

**Resolution (Checkpoint 5.1, Nov 7, 2026).** Adopted as proposed: the Supervisor hands each agent only its part of the run state, and learned facts are saved only after the Fact-Checker verifies them. The questions below are still open.

**Open questions to resolve when revisiting:**
- **Staleness.** Should a saved fact expire, or be re-checked when a company changes its reporting (new segments, restated figures)? Now tracked in #7.
- **Scope.** Are facts stored per company, or shared across companies that use the same XBRL tags?
- **Doc consistency.** Update the tools table or the memory table in the next checkpoint so both describe the same access.

**Built in Checkpoint 7.1** (`code/thesis_check/memory.py`, `graph.py`):
- **Reads:** the Supervisor passes the saved facts to the Financial Data Analyst in its prompt. No agent has a memory tool.
- **Writes:** at the end of a run, code saves one fact per XBRL metric that had verified evidence (for example `metric:gross_margin_pct`: available, latest period), with the run's trace ID.
- **Scope:** facts are stored per company.
- **Corrections:** an older value is marked superseded, never deleted (see #8b).

**Still open:** staleness (#7). The Filing Researcher doesn't use saved facts yet.

---

## 4. Bull/Bear requests for more evidence: an unbounded loop

**Source:** review of Checkpoint 2.1 (Oct 21, 2026).

**The gap.** Section 2 says the advocates get one rebuttal round and "if more evidence is needed, they ask the Supervisor." This path is not in Figure 1 or in the list of bounded feedback loops, and it has no limit.

**Why it matters.** Without a cap, the debate can keep reopening research and spending the cost budget, which is the unbounded behavior the fixed Supervisor workflow is meant to prevent. An advocate could also keep asking until it finds support for its side.

**Proposal.** Count an evidence request against the same budget as fact-check rework: at most one request per claim, and at most two trips back to the evidence agents per claim in total. Once the budget is spent, the gap is recorded and lowers confidence, the same way unresolved disagreement does.

**Resolution (Checkpoint 5.1, Nov 7, 2026).** Adopted as proposed: the Bull or Bear may ask for more evidence once per claim, counted toward the same limit of two trips back to the evidence agents. The path is now in Checkpoint 5.1's list of capped loops, but not yet in Figure 1. The questions below are still open.

**Open questions to resolve when revisiting:**
- **Who approves a request.** The Supervisor by a fixed rule (e.g., the claim has fewer than N cited passages), or does every request go through?
- **What happens after new evidence arrives.** A fresh rebuttal round, or the debate closes with the existing arguments plus the new evidence?
- **Doc consistency.** Add the path to Figure 1 and to the bounded-loop list in the next checkpoint.

**Built in Checkpoint 7.1** (`code/thesis_check/graph.py`):
- **Who approves a request:** a fixed rule. The first request for a claim is granted if the claim's rework budget (2) has room; a second request for the same claim is ignored.
- **After new evidence arrives:** the claim gets a fresh debate (opening and rebuttal) on the updated evidence.
- **Doc consistency:** the path is drawn in the final architecture diagram (`docs/images/thesis-check-architecture-v7.1.svg`). The offline demo shows it on claim C2.

---

## 5. Tree-of-Thought claim search: provisional thresholds, weights and budget

**Source:** Checkpoint 4.1 (Oct 29, 2026).

**The gap.** Checkpoint 4.1 sets the numbers that control the claim search, but they are my estimates, not measured values:

| Setting | Provisional value | What it controls |
|---|---|---|
| Tie margin | 0.25 points (1–5 scale) | When the investor is shown two readings instead of one |
| Claim-set cutoff | Weighted score below 3.5 is pruned | How strict the search is before returning "Untestable as stated" |
| Faithfulness floor | Faithful below 3 is pruned at either depth | The only cut the critic can make on its own |
| Rubric weights | Faithful 30%, Covers the chain 25%, Could fail 25%, Distinct 10%, Clear 10% | Which claim set wins |
| Beam width | 2 readings kept at depth 1 | How many readings survive a critic misjudgment |
| Budget | 12 LLM calls (cap 14), 20 tool probes, ~30k tokens, under 20 seconds | Cost and wait before the confirmation screen |

**Why it matters.** Each value moves the system in a direction the product cares about. A wide tie margin shows the investor two readings too often and adds friction; a narrow one hides real ambiguity. A strict cutoff turns testable theses into "Untestable as stated"; a loose one lets weak claim sets through. Too much weight on "Could fail" could tilt the search toward claims built to break, a bear bias that mirrors the confirmation bias the product counters.

**Proposal.** Set the values on the golden set before ToT goes live, not by judgment:
1. Write about 20 test theses with my reference readings and claim sets, including a thesis with two valid readings and one whose key metric the company doesn't report.
2. Measure how often the reference reading survives depth 1 (target: at least 90%), how often runs end in a tie, and how often they end "Untestable as stated."
3. Adjust the beam width, cutoff and weights until the targets hold, then record the final values in Checkpoint 4.1 and the README.

**Open questions to resolve when revisiting:**
- **Tie-rate target.** What share of runs should show two readings before it feels like friction? Measure once the confirmation screen is built.
- **Bear tilt.** Check that a claim set's "Could fail" score doesn't predict its eventual verdict; if it does, the search is choosing claims built to break.
- **Clarifying-question limit.** The failure path asks one clarifying question that counts toward 2.1's limit of 2–3. If the limit is already spent, should the run go straight to "Untestable as stated"?
- **Probe cutoff.** The text testability probe should use the same similarity cutoff as `search_filings` (Checkpoint 3.1), so "testable at decomposition" means "findable at research". Confirm when the retrieval tool is built.
- **Linear baseline.** If ToT doesn't beat a single linear decomposition on evidence coverage, agreement with reference claim sets and investor edit rate, it is removed (Checkpoint 4.1, Section 8).

**Built in Checkpoint 7.1** (`code/thesis_check/agents/thesis_analyst.py`, settings in `config.py`):
- The values in the table above are used unchanged. The caps of 14 LLM calls and 20 tool probes are enforced in code.
- **Probe cutoff:** answered. The text probe calls the same `search_filings` search, with the same similarity cutoff, that the Filing Researcher uses.
- **Critic fallback dropped:** 4.1 planned a fallback to one linear decomposition if the critic's output was invalid twice. The build uses structured outputs, so the critic's answer always matches its schema, and the fallback was not built.

**Still open:** calibration on a ~20-thesis golden set. On Nov 30, 2026 the capstone evaluation was scoped to 6 smoke cases instead. The comparison with a single linear decomposition was not built, so the "ToT stays only if it beats linear" test has not been run.

---

## 6. Safety design: details of the guardrails and metrics added in 6.1

**Source:** Checkpoint 6.1 (Nov 14, 2026).

**The gap.** Checkpoint 6.1 adds guardrails and metrics marked *(new)*: an input scan, a buy/sell output check, one trace ID per run, a groundedness judge, injection test cases, a release gate and operational metrics. All eight were reviewed and kept. Two were corrected during the review:

- The input scan now covers retrieved passages as well as the thesis.
- Only injected instructions stop a run; step and budget limits keep their 2.1–5.1 behaviour.

The checkpoint names these items but doesn't yet define how they behave.

**Why it matters.** Module 6 lists under-specified policies and over-restrictive guardrails as common failures. A vague rule makes two checks disagree, and a strict one blocks honest users.

**Open questions to resolve when revisiting:**
- **Injection scan.** Which patterns count as injected instructions? What happens when an honest thesis is flagged by mistake, given that a flag stops the run?
- **Buy/sell check.** Define the boundary with yes/no examples. The verdict "Broken" must stay allowed; a line such as "you should sell" must not.
- **Groundedness judge.** How many of my labeled examples, and what agreement with my labels, before the judge is trusted?
- **Release gate.** LLM-judged scores can vary from run to run. How should a small drop be treated?
- **Cost and latency targets.** Only the claim search has a budget (Checkpoint 4.1). The full run has none yet.
- **Doc consistency.** Figure 1 still lacks the Bull/Bear evidence-request path (#4), and the tools and memory tables still differ (#3). Fix both in the next checkpoint that updates the diagram.

**Built in Checkpoint 7.1** (`code/thesis_check/guardrails.py`, `tracing.py`, `code/evals/`):
- **Injection scan:** a fixed pattern list over the thesis and every retrieved passage. Examples: "ignore previous instructions", "you are now", "system prompt", hidden HTML comments, "report Intact regardless". A match stops the run as "Stopped for review". One honest sentence that contains "ignore" passes in the tests; false positives on real theses are not yet measured.
- **Buy/sell check:** a pattern list ("you should buy/sell", "time to buy", "strong buy", "price target"…). A matching sentence in the report's narrative is replaced, not the whole report. Verdict words such as "Broken" are allowed. Both sides are in the tests.
- **Trace:** one trace ID per run. Every LLM call, tool call, guardrail decision, fact-check, human decision and the verdict is one JSON line in `code/runs/<trace ID>/trace.jsonl`, with cost and latency.
- **Groundedness judge:** built (small model, `--judge` flag in `code/evals/run_evals.py`). Its agreement with my labels has not been measured yet.
- **Release gate:** answers "how to treat a small drop" by gating only the scores that don't vary between runs: outcome agreement, numeric accuracy, citation period and no buy/sell advice. The LLM-judged groundedness score is reported but not gated. With the scripted evaluation (#9) the gate also covers expectation checks, faults caught and reproducibility, against `code/evals/scripted_baseline.json`, on every push.
- **Debate output check (added Dec 4, 2026):** a debate argument that fails the Fact-Checker, or that cites evidence the Fact-Checker rejected, is removed from the report and listed as removed. The second half was found by the scripted evaluation (#9).
- **Cost:** a whole-run cap of $5, set by `THESIS_CHECK_RUN_CAP_USD`. Latency is measured per run; there is no latency target.

**To confirm:** going over the cost cap, or a model refusal, stops the run as "Stopped for review". Checkpoint 6.1 says only injected instructions stop a run. The cap was added so a single run can't spend without limit; the per-loop limits from 2.1–5.1 don't bound a run's total cost.

**Still open:** the judge's agreement with my labels, and false-positive rates for both pattern lists.

---

## 7. Re-checks: refreshing previously verified information when new filings arrive

**Source:** feedback on Checkpoint 5.1 (recorded Nov 14, 2026): "Since the architecture supports periodic reassessment, explain how previously verified information is refreshed when new filings become available."

**What the design says now:**
- New filings are added to the index as they appear, which also triggers the quarterly re-check (Checkpoint 3.1).
- Re-checks reuse the confirmed claims and saved facts, and process only new filings (Checkpoint 5.1). The claim search does not rerun on re-checks (Checkpoint 4.1).
- Learned facts are saved only after the Fact-Checker verifies them (Checkpoint 5.1).
- The report shows what changed since the last check (Checkpoint 2.1).

**The gap.** The design doesn't say what happens to information verified in an earlier run when a new filing arrives. Processing only new filings could keep a figure that a later filing has restated, and a stale saved fact would be reused on every later check. That is the memory-poisoning risk named in Checkpoint 6.1, arriving through old data rather than an attack.

**Open questions to resolve when revisiting:**
- **Restated figures.** When a new 10-K or 10-Q revises an earlier period, does the re-check re-pull that period from XBRL and compare it with the stored value?
- **Saved facts.** Should a saved fact expire, or be re-verified on every re-check? This is the staleness question moved from #3.
- **Earlier evidence.** If the new filing says nothing on a claim, does last quarter's verified passage still count? Or does the claim become "insufficient evidence" for the new period, in line with the 3.1 rule that search never falls back to older filings?
- **Report.** How does "what changed since your last check" mark refreshed items against carried-forward ones?
- **Evaluation.** Add a golden-set case in which a new filing restates an earlier figure. The expected behavior still needs to be decided by the answers above.

**Decision (Nov 30, 2026): deferred.** Scheduled re-checks are not built for the capstone; the final report states this as a limitation. What the build does instead:
- **Every run is a fresh, full check.** Claims, XBRL figures and filing passages are fetched again for the latest periods. Nothing verified in an earlier run is reused as evidence; saved facts only tell the Financial Data Analyst which metrics exist.
- **XBRL values are used as originally filed** (the earliest filing for each period). A later restatement of a past period is not picked up.

The open questions above still stand.

---

## 8. Reliability of the evaluation itself, and correcting stored information found to be wrong

**Source:** feedback on Checkpoint 6.1 (recorded Nov 29, 2026): "As a further consideration, think about how you will establish the reliability of your evaluation process itself. For example, how will you handle cases where two experienced analysts arrive at different verdicts based on the same evidence? You could also explore how previously stored information should be reviewed when a later verification identifies an error. Addressing these situations would further strengthen the dependability of your agent over repeated use."

### 8a. Reliability of the evaluation process

**What the design says now:**
- The golden set is scored against *my* reference readings, claim sets and verdicts (Checkpoints 4.1 and 6.1; #5).
- The groundedness judge is trusted only after it agrees with *my* labels (Checkpoint 6.1).
- Module 6 measures a judge by its agreement with experts (agreement rate and Cohen's κ) and re-checks it on every change.

**The gap.** Every reference label comes from one person. If two experienced analysts can reach different verdicts from the same evidence, a single reference verdict partly measures my opinion, and the "verdict agreement" metric can't tell a system error from honest disagreement.

**Why it matters.** The verdict rubric (#1) is meant to make the verdict follow from the claim scores, so analysts who disagree are really disagreeing about the claim scores or the evidence. Disagreement then points to a rule that is under-specified. Module 6 lists under-specified policies as a common failure: two checks disagree on the same answer.

**Open questions to resolve when revisiting:**
- **Who labels.** Do I label the golden set alone, or does a second analyst label some or all of it?
- **Measuring agreement.** Which measure decides whether the labels are reliable enough to evaluate against? Module 6 uses agreement rate and Cohen's κ.
- **When analysts disagree:**
  - Is the case settled by discussion, kept with both labels, or left out of the verdict metric?
  - Does each disagreement lead to a sharper claim-level rule in #1?
- **Confidence.** Should a case on which experts disagree ever be allowed to receive High confidence (#1)?
- **Over time.** When the rubric, prompts or judge change, are the reference labels re-checked, as Module 6 does for judge drift?

### 8b. Reviewing stored information when a later check finds an error

**What the design says now:**
- Learned facts are saved only after the Fact-Checker verifies them, and only by code at the end of a run, never by an agent mid-loop (#3, Checkpoint 5.1).
- Episodic memory keeps past checks: claim results, verdicts, confidence and the investor's decisions (Checkpoint 2.1).
- Each run is logged under one trace ID (Checkpoint 6.1).
- #7 covers refreshing information when a new filing arrives.

**The gap.** Verification at save time can still be wrong. The design doesn't say what happens when a later check shows that a saved fact, or a past result built on it, was wrong. A wrong fact is reused on every later check (#3), and past verdicts that used it stay in the investor's history.

**Open questions to resolve when revisiting:**
- **Correct or supersede.** Is the wrong fact edited in place, or marked superseded with the reason, so the history stays auditable?
- **Finding what it touched.** How are the past runs and verdicts that used the fact found? Through their trace IDs?
- **Past verdicts.** Are affected verdicts re-run, or flagged? Is the investor told when a past verdict would change?
- **Who may correct memory.** Is it code only, after the Fact-Checker confirms the correction, in line with the #3 rule?
- **Learning from it.** Does each such error become a golden-set test, as in the 6.1 closed loop?

### Status after Checkpoint 7.1

- **8a.** Still one labeller: the reference outcomes for the ten scripted cases (#9) are mine, and in the scripted cases they follow directly from the synthetic data and the rules. The evaluation harness can repeat a case (`--repeat`) to check that two runs agree, but that measures the system's consistency, not how reliable the labels are. A second labeller, an agreement measure and a rule for disagreements are still open.
- **8b.** Partly addressed: a saved fact is never edited in place. A new value supersedes it and keeps the trace ID of the run that verified it. Finding and flagging past verdicts that used a wrong fact is not built.

---

## 9. Final evaluation on dummy data instead of a live run

**Decision (Dec 4, 2026).** The capstone's final evaluation uses scripted, dummy data instead of a live run with Claude on real filing text:
- **Scripted model:** every agent's answer comes from `code/demo/scripted.py`, deterministically.
- **Synthetic passages:** the filing passages (management's outlook for two quarters, and a planted injection) are synthetic and labelled as such.
- **Real figures:** NVIDIA's XBRL figures are real, from the committed SEC cache.
- **Real code:** the workflow, tool functions, guardrails, Fact-Checker, scoring, report and human checkpoints all run unchanged.

**Why.** It is deterministic, free and needs no API key, so it runs in CI on every push and anyone can reproduce it. It can also do something a live run can't do on demand: feed in known-bad inputs to test that the checks catch them.

**What was built.**
- **Cases:** ten in `code/evals/scripted_cases.json`. Six are core cases (Priya, a high growth bar, the older-filing trap, injection in the thesis, no thesis, price-only). Four are fault-injection cases: planted instructions in a passage, a misread quote, last year's outlook returned by search, and an invented number in the debate.
- **Checks per case:** the reference outcome and confidence, claim statuses, the Fact-Checker failures that must appear in the trace, and text the report must include or exclude.
- **Runner and gate:** `run_evals.py --mode scripted --repeat 2 --gate` runs each case twice and fails if any score drops below the baseline. The same cases also run as pytest tests.
- **Result:** 10 of 10 outcomes, 32 of 32 checks, 4 of 4 faults caught, 10 of 10 reproducible.

**What it does not measure.** How well Claude reads filings, chooses claims or argues. Groundedness and the two baselines need a live model. The live harness (`code/evals/cases.json`, `--judge`, `--baselines`, record/replay) is built and is the first next step.

---

## 10. Verdict when the outcome claim has no verified value

**Source:** the scripted evaluation (#9), Dec 4, 2026.

**What happens now.** Under the #1 rule, a claim without verified evidence is left out, and the remaining claims decide the verdict. If the left-out claim is the *outcome* claim, the one that states the thesis itself, the verdict rests on the driver claims alone. Example (`python -m demo.offline_demo --scenario misread-outcome`): "Management expects gross margin above 75% next quarter" with a misread outlook returns "Intact, Needs review" from two driver claims (margin above 70%, growth above 20%). The confidence flag sends the investor to review, but the label suggests the thesis holds when its central claim was never tested.

**Proposed rule (not built).** If the outcome claim has no verified value, return "Insufficient evidence" for the thesis, whatever the driver claims show.

**Open questions:**
- Does this apply when a set has two outcome claims and only one lacks evidence?
- Should the report still show the driver results, labelled as not deciding the verdict?

