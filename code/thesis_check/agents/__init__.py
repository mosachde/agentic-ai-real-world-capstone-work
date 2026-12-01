"""The eight Thesis Check agents (Checkpoint 5.1).

Supervisor (graph.py), Thesis Analyst, Filing Researcher, Financial Data Analyst,
Bull Advocate, Bear Advocate, Fact-Checker and Report Writer. Two steps are
deliberately not agents: the verdict (scoring.py) and the investor (human checkpoints).
"""

from dataclasses import dataclass
from typing import Optional

from ..llm import LLM
from ..memory import Memory
from ..tools import ToolClient
from ..tracing import Trace


@dataclass
class Ctx:
    """What every agent may use. The Supervisor decides which part of state each gets."""

    llm: LLM
    tools: ToolClient
    trace: Trace
    memory: Optional[Memory]
    ticker: str
