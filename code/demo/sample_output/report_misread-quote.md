# Thesis Check: NVDA

**Investor:** Priya (sample profile)  
**Thesis:** AI demand will keep NVIDIA's gross margins above 60%.  
**Verdict:** Intact  
**Confidence:** Needs review  
**Data:** XBRL through Q2 FY2027; filing text through Q3 FY2027  
**Trace ID:** `20261204-221236-4cb70d`

## Summary

On the latest filings your thesis is Intact, confidence Needs review. C1 is Met [C1-F1]: 75.0% is at least 60%. C2 is Met [C2-F1]: 105.9% is at least 20%. C3 is Insufficient evidence [no evidence]: No verified value for the claim's period. [removed: Thesis Check does not give buy or sell advice]

## Claims

| Claim | Test | Latest value | Period | Status | Evidence |
|---|---|---|---|---|---|
| C1: Quarterly gross margin stays at or above 60%. | >= 60% | 75.0% | Q2 FY2027 | Met | C1-F1 |
| C2: Revenue keeps growing at least 20% year over year. | >= 20% | 105.9% | Q2 FY2027 | Met | C2-F1 |
| C3: Management guides next-quarter gross margin at or above 60%. | >= 60% | - | - | Insufficient evidence | - |

### Notes by claim

- C1: 75.0% is at least 60%. [C1-F1]
- C2: 105.9% is at least 20%. [C2-F1]
- C3: No verified value for the claim's period. [no evidence]

## Why this verdict

- Every claim with evidence is Met.
- Left out for missing evidence: C3.
- Rework budget used up: C3.

## Evidence

- **[C1-F1]** XBRL gross_margin_pct: Q1 FY2026 60.5%, Q2 FY2026 72.4%, Q3 FY2026 73.4%, Q4 FY2026 75.0% (derived), Q1 FY2027 74.9%, Q2 FY2027 75.0%. Accessions: 0001045810-25-000116, 0001045810-25-000209, 0001045810-25-000230, 0001045810-26-000021, 0001045810-26-000052, 0001045810-26-000075.
- **[C2-F1]** XBRL revenue_growth_yoy_pct: Q1 FY2026 69.2%, Q2 FY2026 55.6%, Q3 FY2026 62.5%, Q4 FY2026 73.2% (derived), Q1 FY2027 85.2%, Q2 FY2027 105.9%. Accessions: 0001045810-24-000124, 0001045810-24-000264, 0001045810-24-000316, 0001045810-25-000023, 0001045810-25-000116, 0001045810-25-000209, 0001045810-25-000230, 0001045810-26-000021, 0001045810-26-000052, 0001045810-26-000075.
- **[C3-P1]** 8-K Q3 FY2027, Outlook (SYNTHETIC DEMO PASSAGE) (filed synthetic): "GAAP and non-GAAP gross margins are expected to be 74.8% and 75.0%, respectively, plus or minus 50 basis points" [source](https://example.invalid/synthetic-demo-passage)

## What to watch

- C1: re-test against the next 10-Q figures.
- C2: re-test against the next 10-Q figures.
- C3: re-test against the next earnings release outlook.

## Bull and Bear

- **C1 Bull** (rebuttal): The claim tests the latest figure, and Q2 FY2027 gross margin at 75.0% [C1-F1] clears the bar.
- **C1 Bear** (rebuttal, concedes): Conceded: Q2 FY2027 gross margin at 75.0% [C1-F1] clears the bar by a wide margin.
- **C2 Bull** (rebuttal): The claim tests the latest figure, and Q2 FY2027 revenue growth (YoY) at 105.9% [C2-F1] clears the bar.
- **C2 Bear** (rebuttal, concedes): Conceded: Q2 FY2027 revenue growth (YoY) at 105.9% [C2-F1] clears the bar by a wide margin.

*Removed by the Fact-Checker (a number or citation not in the evidence, or a citation of rejected evidence):* C3-bull-r1 (cites rejected evidence C3-P1); C3-bear-r1 (cites rejected evidence C3-P1); C3-bull-r2 (cites rejected evidence C3-P1); C3-bear-r2 (cites rejected evidence C3-P1)

---
Run: 53 LLM calls, 32 tool calls, $0.00, 0.1s.

*Thesis Check is an educational decision-support tool. It does not provide financial advice or buy/sell recommendations.*