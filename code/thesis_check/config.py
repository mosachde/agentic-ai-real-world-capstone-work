"""Settings for Thesis Check, read from the environment (and a git-ignored .env file).

Nothing secret is hard-coded. The SEC contact string and the Anthropic API key are
read from the environment only; see README "Setup".
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - python-dotenv is a declared dependency
    load_dotenv = None

CODE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = CODE_DIR.parent

if load_dotenv is not None:
    # Repo-root .env first, then code/.env; existing environment variables win.
    load_dotenv(REPO_DIR / ".env", override=False)
    load_dotenv(CODE_DIR / ".env", override=False)

DATA_DIR = CODE_DIR / "data"
SEC_CACHE_DIR = DATA_DIR / "sec_cache"
INDEX_DIR = DATA_DIR / "index"          # Chroma index (rebuilt locally, git-ignored)
REPLAY_DIR = DATA_DIR / "replay"        # recorded LLM responses (committed)
RUNS_DIR = CODE_DIR / "runs"            # run outputs: report, trace, state
MEMORY_DB = DATA_DIR / "memory.sqlite"  # long-term memory (git-ignored)

# Model choice: one strong model for reasoning, one small model for checks.
MAIN_MODEL = os.getenv("THESIS_CHECK_MODEL", "claude-opus-5-5")
FAST_MODEL = os.getenv("THESIS_CHECK_FAST_MODEL", "claude-haiku-5-5")

# USD per million tokens (input, output) for cost reporting. Cache reads are billed
# at 0.1x input and cache writes at 1.25x input.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
}

# LLM modes: "live" calls the API and records; "replay" serves recorded responses
# only (no key needed); "auto" replays when a recording exists, else calls live.
LLM_MODE = os.getenv("THESIS_CHECK_LLM_MODE", "auto")


@dataclass(frozen=True)
class Budgets:
    """Hard limits from Checkpoints 2.1, 3.1, 4.1 and 5.1."""

    tot_llm_calls: int = 14          # Tree-of-Thought claim search (4.1)
    tot_tool_probes: int = 20        # testability probes (4.1)
    searches_per_claim: int = 3      # Filing Researcher (3.1)
    passages_per_claim: int = 5      # Filing Researcher (3.1)
    react_turns: int = 6             # step limit per evidence agent per claim (2.1)
    rework_per_claim: int = 2        # fact-check rework + evidence requests (5.1)
    run_cost_usd: float = float(os.getenv("THESIS_CHECK_RUN_CAP_USD", "5"))  # per-run cost cap (Module 6: max_cost_usd)
    clarifying_questions: int = 2    # Thesis Analyst (2.1: 2-3)


BUDGETS = Budgets()


@dataclass(frozen=True)
class ToTSettings:
    """Provisional Tree-of-Thought values (Checkpoint 4.1, Design Considerations #5)."""

    beam_width: int = 2
    children: int = 3
    tie_margin: float = 0.25
    claim_set_cutoff: float = 3.5
    faithful_floor: int = 3
    weights: dict = field(default_factory=lambda: {
        "faithful": 0.30, "covers_chain": 0.25, "could_fail": 0.25,
        "distinct": 0.10, "clear": 0.10,
    })
    reading_weights: dict = field(default_factory=lambda: {
        "faithful": 0.60, "covers_chain": 0.40,
    })


TOT = ToTSettings()


@dataclass(frozen=True)
class ScoringSettings:
    """Claim-level scoring (Design Considerations #1, decided Nov 30, 2026)."""

    pct_margin_points: float = 2.0    # Weakening if within 2 points of a % threshold
    amount_margin_rel: float = 0.05   # Weakening if within 5% of an amount threshold
    trend_quarters: int = 2           # Weakening if moving toward the threshold 2 quarters running
    min_claims_with_evidence: int = 2 # fewer -> no verdict ("Insufficient evidence")


SCORING = ScoringSettings()


def sec_user_agent(required: bool) -> str:
    """User-Agent for SEC requests.

    SEC asks automated clients to identify themselves with a name and contact.
    The data.sec.gov JSON APIs answer a generic agent; www.sec.gov filing documents
    need the real contact, which the user sets as SEC_USER_AGENT in .env.
    """
    ua = os.getenv("SEC_USER_AGENT", "").strip()
    if ua:
        return ua
    if required:
        raise RuntimeError(
            "SEC_USER_AGENT is not set. SEC requires a name and contact email to download "
            "filing documents. Add a line like SEC_USER_AGENT=\"Your Name you@example.com\" "
            "to the repo's .env file (git-ignored), or use the cached filings in data/sec_cache."
        )
    return "ThesisCheck/1.0 (CMU capstone research project)"
