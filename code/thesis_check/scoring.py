"""Claim scores and the verdict: fixed rules in code, never an LLM (Checkpoint 5.1).

Decided Nov 30, 2026 (Design Considerations #1):

Claim level
- Met:       the latest value meets the threshold.
- Weakening: it meets the threshold but is within 2 points (% metrics) or 5% (amounts)
             of it, or has moved toward it 2 quarters running.
- Broken:    the latest value (or management's guidance) misses the threshold.
- Insufficient evidence: no verified value for the period. Never counted as Broken.

Thesis level (strict)
- Claims with insufficient evidence are left out; fewer than 2 claims with evidence
  gives no verdict ("Insufficient evidence").
- Any Broken claim -> Broken. Every claim Met -> Intact. Otherwise -> Weakening.

Confidence (two levels)
- "Needs review" if any claim lacks evidence, any claim's debate stayed unresolved,
  or any claim used its whole rework budget; otherwise "Confident".
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from .config import SCORING
from .schemas import Claim, ClaimResult, Verdict

_OPS = {">=": lambda v, t: v >= t, ">": lambda v, t: v > t, "<=": lambda v, t: v <= t, "<": lambda v, t: v < t}


def meets(claim: Claim, value: float) -> bool:
    return _OPS[claim.comparator](value, claim.threshold)


def near_threshold(claim: Claim, value: float) -> bool:
    if claim.unit == "%":
        return abs(value - claim.threshold) <= SCORING.pct_margin_points
    return abs(value - claim.threshold) <= abs(claim.threshold) * SCORING.amount_margin_rel


def trending_toward(claim: Claim, series: Sequence[float]) -> bool:
    """True if the value moved toward the threshold in each of the last N quarters."""
    n = SCORING.trend_quarters
    if len(series) < n + 1:
        return False
    tail = list(series[-(n + 1):])
    if claim.comparator in (">=", ">"):
        return all(b < a for a, b in zip(tail, tail[1:]))
    return all(b > a for a, b in zip(tail, tail[1:]))


def score_claim(claim: Claim, value: Optional[float], series: Sequence[float] = ()) -> Tuple[str, str]:
    """(status, explanation) for one claim."""
    if value is None:
        return "Insufficient evidence", "No verified value for the claim's period."
    sign = {">=": "at least", ">": "above", "<=": "at most", "<": "below"}[claim.comparator]
    shown = f"{value:.1f}%" if claim.unit == "%" else f"${value / 1e9:.2f}B" if abs(value) >= 1e8 else f"{value:,.0f}"
    target = f"{claim.threshold:g}%" if claim.unit == "%" else f"${claim.threshold / 1e9:.2f}B" if abs(claim.threshold) >= 1e8 else f"{claim.threshold:,.0f}"
    if not meets(claim, value):
        return "Broken", f"{shown} is not {sign} {target}."
    if near_threshold(claim, value):
        return "Weakening", f"{shown} meets {target} but is within the margin of it."
    if trending_toward(claim, series):
        return "Weakening", f"{shown} meets {target} but has moved toward it {SCORING.trend_quarters} quarters running."
    return "Met", f"{shown} is {sign} {target}."


def thesis_verdict(results: List[ClaimResult]) -> Verdict:
    evaluable = [r for r in results if r.status != "Insufficient evidence"]
    missing = [r for r in results if r.status == "Insufficient evidence"]
    contested = [r for r in results if r.contested]
    spent = [r for r in results if r.rework_spent]
    reasons: List[str] = []
    if len(evaluable) < SCORING.min_claims_with_evidence:
        label = "Insufficient evidence"
        reasons.append(f"Only {len(evaluable)} claim(s) have verified evidence; at least "
                       f"{SCORING.min_claims_with_evidence} are needed for a verdict.")
    elif any(r.status == "Broken" for r in evaluable):
        label = "Broken"
        reasons.append("At least one claim with evidence is Broken: " +
                       "; ".join(r.claim.id for r in evaluable if r.status == "Broken") + ".")
    elif all(r.status == "Met" for r in evaluable):
        label = "Intact"
        reasons.append("Every claim with evidence is Met.")
    else:
        label = "Weakening"
        reasons.append("No claim is Broken, but not every claim is Met: " +
                       "; ".join(r.claim.id for r in evaluable if r.status != "Met") + ".")
    if missing:
        reasons.append("Left out for missing evidence: " + ", ".join(r.claim.id for r in missing) + ".")
    if contested:
        reasons.append("Bull and Bear did not resolve: " + ", ".join(r.claim.id for r in contested) + ".")
    if spent:
        reasons.append("Rework budget used up: " + ", ".join(r.claim.id for r in spent) + ".")
    confidence = "Needs review" if (missing or contested or spent) else "Confident"
    return Verdict(label=label, confidence=confidence, reasons=reasons)
