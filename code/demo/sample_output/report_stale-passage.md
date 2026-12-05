# Thesis Check: NVDA

**Investor:** Priya (sample profile)  
**Thesis:** Management expects NVIDIA's gross margin to stay above 75% next quarter.  
**Verdict:** Broken  
**Confidence:** Confident  
**Data:** XBRL through Q2 FY2027; filing text through Q3 FY2027  
**Trace ID:** `20261204-221235-d5cc25`

## Summary

On the latest filings your thesis is Broken, confidence Confident. C1 is Broken [C1-P1]: 74.8% is not above 75%. C2 is Met [C2-F1]: 75.0% is at least 70%. C3 is Met [C3-F1]: 105.9% is at least 20%. [removed: Thesis Check does not give buy or sell advice]

## Claims

| Claim | Test | Latest value | Period | Status | Evidence |
|---|---|---|---|---|---|
| C1: Management guides next-quarter gross margin above 75%. | > 75% | 74.8% | Q3 FY2027 | Broken | C1-P1 |
| C2: Quarterly gross margin stays at or above 70%. | >= 70% | 75.0% | Q2 FY2027 | Met | C2-F1 |
| C3: Revenue keeps growing at least 20% year over year. | >= 20% | 105.9% | Q2 FY2027 | Met | C3-F1 |

### Notes by claim

- C1: 74.8% is not above 75%. [C1-P1]
- C2: 75.0% is at least 70%. [C2-F1]
- C3: 105.9% is at least 20%. [C3-F1]

## Why this verdict

- At least one claim with evidence is Broken: C1.

## Evidence

- **[C1-P1]** 8-K Q3 FY2027, Outlook (SYNTHETIC DEMO PASSAGE) (filed synthetic): "GAAP and non-GAAP gross margins are expected to be 74.8% and 75.0%, respectively, plus or minus 50 basis points" [source](https://example.invalid/synthetic-demo-passage)
- **[C2-F1]** XBRL gross_margin_pct: Q1 FY2026 60.5%, Q2 FY2026 72.4%, Q3 FY2026 73.4%, Q4 FY2026 75.0% (derived), Q1 FY2027 74.9%, Q2 FY2027 75.0%. Accessions: 0001045810-25-000116, 0001045810-25-000209, 0001045810-25-000230, 0001045810-26-000021, 0001045810-26-000052, 0001045810-26-000075.
- **[C3-F1]** XBRL revenue_growth_yoy_pct: Q1 FY2026 69.2%, Q2 FY2026 55.6%, Q3 FY2026 62.5%, Q4 FY2026 73.2% (derived), Q1 FY2027 85.2%, Q2 FY2027 105.9%. Accessions: 0001045810-24-000124, 0001045810-24-000264, 0001045810-24-000316, 0001045810-25-000023, 0001045810-25-000116, 0001045810-25-000209, 0001045810-25-000230, 0001045810-26-000021, 0001045810-26-000052, 0001045810-26-000075.

## What to watch

- C1: re-test against the next earnings release outlook.
- C2: re-test against the next 10-Q figures.
- C3: re-test against the next 10-Q figures.

## Bull and Bear

- **C1 Bull** (rebuttal, concedes): Conceded: management's outlook (guided gross margin) at 74.8% [C1-P1] misses the 75.0% bar.
- **C1 Bear** (rebuttal): Management's outlook (guided gross margin) at 74.8% [C1-P1] misses the 75.0% bar, so the claim does not hold.
- **C2 Bull** (rebuttal): The claim tests the latest figure, and Q2 FY2027 gross margin at 75.0% [C2-F1] clears the bar.
- **C2 Bear** (rebuttal, concedes): Conceded: Q2 FY2027 gross margin at 75.0% [C2-F1] clears the bar by a wide margin.
- **C3 Bull** (rebuttal): The claim tests the latest figure, and Q2 FY2027 revenue growth (YoY) at 105.9% [C3-F1] clears the bar.
- **C3 Bear** (rebuttal, concedes): Conceded: Q2 FY2027 revenue growth (YoY) at 105.9% [C3-F1] clears the bar by a wide margin.

---
Run: 44 LLM calls, 26 tool calls, $0.00, 0.0s.

*Thesis Check is an educational decision-support tool. It does not provide financial advice or buy/sell recommendations.*