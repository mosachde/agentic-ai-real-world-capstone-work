"""Data models shared by the agents.

LLM-facing models (suffix "Out") are passed to Claude as structured-output schemas,
so every LLM step returns validated JSON in a fixed format (Checkpoint 5.1:
"agents write their results, in a fixed format, into one shared run state").
"""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

Comparator = Literal[">=", ">", "<=", "<"]
Unit = Literal["%", "USD"]
Period = Literal["latest_quarter", "next_quarter_guidance", "latest_fiscal_year"]
Source = Literal["xbrl", "filing_text"]
Role = Literal["driver", "link", "outcome"]
ClaimStatus = Literal["Met", "Weakening", "Broken", "Insufficient evidence"]
VerdictLabel = Literal[
    "Intact", "Weakening", "Broken", "Insufficient evidence",
    "Untestable as stated", "No thesis", "Stopped for review",
]
Confidence = Literal["Confident", "Needs review"]


# ---------------------------------------------------------------- inputs

class InvestorProfile(BaseModel):
    name: str
    description: str
    holding_note: str = ""


class ThesisInput(BaseModel):
    ticker: str
    thesis: str
    investor: InvestorProfile


# ---------------------------------------------------------------- claims

class ClaimDraft(BaseModel):
    """One testable claim: metric, threshold, period and source (Checkpoint 4.1 gate)."""

    text: str = Field(description="The claim in one plain sentence.")
    metric: str = Field(description="Catalog metric name for xbrl claims; a short snake_case name for filing_text claims.")
    comparator: Comparator
    threshold: float
    unit: Unit
    period: Period
    source: Source
    role: Role = Field(description="driver, link, or outcome (the end result the investor cares about).")
    search_hint: str = Field(description="For filing_text claims: what to search for in filings. Empty for xbrl claims.")


class Claim(ClaimDraft):
    id: str


class Reading(BaseModel):
    """Depth 1 of the claim search: the thesis as a cause-and-effect chain."""

    chain: List[str] = Field(description="Ordered links from driver to outcome.")
    summary: str
    price_based: bool = Field(description="True if this reading depends on the stock price or valuation.")


class ReadingsOut(BaseModel):
    readings: List[Reading]


class ClaimSetDraft(BaseModel):
    claims: List[ClaimDraft]
    rationale: str


class ClaimSetsOut(BaseModel):
    claim_sets: List[ClaimSetDraft]


class ReadingScoreOut(BaseModel):
    faithful: int = Field(description="1-5: tests the belief as stated, with the investor's metric and time frame.")
    covers_chain: int = Field(description="1-5: every link from driver to outcome is represented.")
    notes: str


class ClaimSetScoreOut(BaseModel):
    faithful: int
    covers_chain: int
    could_fail: int = Field(description="1-5: at least one claim could fail on the next filing.")
    distinct: int = Field(description="1-5: no two claims measure the same thing.")
    clear: int = Field(description="1-5: the investor can confirm it in one read.")
    notes: str


class IntakeOut(BaseModel):
    has_thesis: bool = Field(description="False if the investor gives no reason for owning the stock (gift, tip, no reason).")
    price_only: bool = Field(description="True if the only reason is about the stock price or valuation.")
    stated_numbers: List[float] = Field(description="Numbers the investor stated as thresholds, e.g. 60 for 'above 60%'.")
    note: str


# ---------------------------------------------------------------- evidence

class Passage(BaseModel):
    chunk_id: str
    text: str
    ticker: str
    form: str
    fiscal_label: str
    period_end: str
    filed: str
    section: str
    accession: str
    url: str
    score: float = 0.0


class Figure(BaseModel):
    metric: str
    fiscal_label: str
    period_end: str
    value: float
    unit: Unit
    inputs: dict = Field(default_factory=dict)
    accessions: List[str] = Field(default_factory=list)
    derived: bool = False


class TextFindingOut(BaseModel):
    """Filing Researcher's final answer for one claim."""

    found: bool
    value: Optional[float] = Field(description="The number the passage states for the claim's metric, or null.")
    unit: Unit
    quote: str = Field(description="Exact sentence copied from the passage that states the value.")
    chunk_id: str = Field(description="chunk_id of the passage the quote comes from.")
    explanation: str


class EvidenceItem(BaseModel):
    id: str
    claim_id: str
    kind: Literal["figure", "series", "passage"]
    agent: Literal["financial_data_analyst", "filing_researcher"]
    value: Optional[float] = None
    unit: Optional[Unit] = None
    fiscal_label: str = ""
    quote: str = ""
    passage: Optional[Passage] = None
    series: List[Figure] = Field(default_factory=list)
    note: str = ""


# ---------------------------------------------------------------- debate

class ArgumentOut(BaseModel):
    argument: str = Field(description="2-4 sentences, citing evidence ids in [brackets].")
    cited_evidence_ids: List[str]
    numbers_used: List[float] = Field(description="Every number the argument states.")
    concedes: bool = Field(description="True if the evidence clearly favours the other side.")
    request_more_evidence: bool
    request_reason: str


class Argument(ArgumentOut):
    claim_id: str
    side: Literal["bull", "bear"]
    round: int


class SupportJudgmentOut(BaseModel):
    supports: bool = Field(description="True if the passage states the value for the claim's metric and period.")
    reason: str


class FactCheck(BaseModel):
    item_id: str
    claim_id: str
    ok: bool
    reason: str


# ---------------------------------------------------------------- results

class ClaimResult(BaseModel):
    claim: Claim
    status: ClaimStatus
    value: Optional[float] = None
    fiscal_label: str = ""
    trend: List[float] = Field(default_factory=list)
    explanation: str
    evidence_ids: List[str] = Field(default_factory=list)
    contested: bool = False
    rework_spent: bool = False


class Verdict(BaseModel):
    label: VerdictLabel
    confidence: Confidence
    reasons: List[str]


class ReportOut(BaseModel):
    summary: str = Field(description="3-5 sentences for the investor: the verdict, the confidence, and the main reasons.")
    claim_notes: List[str] = Field(description="One sentence per claim, in claim order, citing evidence ids in [brackets].")
    what_to_watch: List[str] = Field(description="2-3 items to watch in the next filing.")
