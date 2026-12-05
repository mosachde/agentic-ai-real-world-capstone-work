"""The eight Thesis Check agents (Checkpoint 5.1).

Supervisor (graph.py), Thesis Analyst, Filing Researcher, Financial Data Analyst,
Bull Advocate, Bear Advocate, Fact-Checker and Report Writer. Two steps are
deliberately not agents: the verdict (scoring.py) and the investor (human checkpoints).
"""

import json
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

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

    def call_tool(self, agent: str, name: str, args: Dict[str, Any]) -> dict:
        """A tool call made by code rather than by a model, logged like the agents' own tool calls."""
        t0 = time.time()
        out = self.tools.call(name, args)
        self.trace.tool(agent=agent, name=name, args=args, result_summary=json.dumps(out, default=str),
                        latency_s=time.time() - t0)
        return out
