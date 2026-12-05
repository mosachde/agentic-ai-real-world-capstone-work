"""Run trace: one trace ID per run, one JSON line per event (Checkpoint 6.1).

Every step, LLM call, tool call, guardrail decision and human decision is logged,
so any run can be replayed end to end for debugging or an audit. Cost and latency
roll up to the run. Nothing here stores API keys or contact details.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from .config import PRICES, RUNS_DIR


class Trace:
    def __init__(self, run_id: Optional[str] = None, out_dir: Optional[Path] = None):
        self.trace_id = run_id or time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        self.dir = (out_dir or RUNS_DIR) / self.trace_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "trace.jsonl"
        self.started = time.time()
        self.cost_usd = 0.0
        self.llm_calls = 0
        self.tool_calls = 0
        self.tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
        self._lock = threading.Lock()

    def log(self, event: str, **fields: Any) -> None:
        rec = {"trace_id": self.trace_id, "t": round(time.time() - self.started, 3), "event": event, **fields}
        line = json.dumps(rec, default=str, sort_keys=True)
        with self._lock:
            with self.path.open("a") as f:
                f.write(line + "\n")

    def llm(self, *, agent: str, model: str, usage: dict, latency_s: float, replayed: bool, key: str,
            stop_reason: str = "") -> None:
        pin, pout = PRICES.get(model, (0.0, 0.0))
        inp, out = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        cr, cw = usage.get("cache_read_input_tokens", 0) or 0, usage.get("cache_creation_input_tokens", 0) or 0
        cost = (inp * pin + out * pout + cr * pin * 0.1 + cw * pin * 1.25) / 1e6
        with self._lock:
            self.llm_calls += 1
            self.cost_usd += cost
            self.tokens["input"] += inp
            self.tokens["output"] += out
            self.tokens["cache_read"] += cr
            self.tokens["cache_write"] += cw
        self.log("llm_call", agent=agent, model=model, usage=usage, cost_usd=round(cost, 5),
                 latency_s=round(latency_s, 2), replayed=replayed, request_key=key[:16], stop_reason=stop_reason)

    def tool(self, *, agent: str, name: str, args: dict, result_summary: str, latency_s: float) -> None:
        with self._lock:
            self.tool_calls += 1
        self.log("tool_call", agent=agent, tool=name, args=args, result=result_summary[:300],
                 latency_s=round(latency_s, 3))

    def summary(self) -> dict:
        return {"trace_id": self.trace_id, "seconds": round(time.time() - self.started, 1),
                "llm_calls": self.llm_calls, "tool_calls": self.tool_calls,
                "cost_usd": round(self.cost_usd, 4), "tokens": dict(self.tokens)}
