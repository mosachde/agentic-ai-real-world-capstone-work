"""Claude access for every agent: structured outputs, tool loops, record/replay.

- structured(): one call that returns a validated Pydantic object (messages.parse).
- tool_loop(): a manual ReAct loop over our MCP tools; the agent finishes by calling
  a `submit` tool whose input is the agent's structured answer. A manual loop (not the
  SDK tool runner) lets us cap steps per claim, scan every tool result for injected
  instructions, and log every call to the run trace.
- Record/replay: every response is stored under a hash of its request, so a run can
  be reproduced exactly with no API key (THESIS_CHECK_LLM_MODE=replay). Claude Opus
  5.5 does not accept temperature, so reproducibility comes from replay plus the
  fixed rules in code (scoring.py), not from sampling settings.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional, Tuple, Type, TypeVar

from pydantic import BaseModel

from .config import BUDGETS, LLM_MODE, REPLAY_DIR
from .tracing import Trace

T = TypeVar("T", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Server-side refusal fallback is available for Opus and Sonnet, not Haiku.
_FALLBACK_MODELS = ("claude-opus-", "claude-sonnet-", "claude-fable-")


class ReplayMiss(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


class LLMRefusal(RuntimeError):
    pass


def _key(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


class ReplayStore:
    """Append-only JSONL file of recorded responses, keyed by request hash."""

    def __init__(self, cassette: str):
        REPLAY_DIR.mkdir(parents=True, exist_ok=True)
        self.path = REPLAY_DIR / f"{cassette}.jsonl"
        self.records = {}
        self._lock = threading.Lock()
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self.records[rec["key"]] = rec

    def get(self, key: str) -> Optional[dict]:
        return self.records.get(key)

    def put(self, rec: dict) -> None:
        with self._lock:
            self.records[rec["key"]] = rec
            with self.path.open("a") as f:
                f.write(json.dumps(rec, sort_keys=True) + "\n")


class LLM:
    def __init__(self, trace: Trace, cassette: str = "default", mode: Optional[str] = None):
        self.trace = trace
        self.mode = mode or LLM_MODE
        self.store = ReplayStore(cassette)
        self._client = None

    # ------------------------------------------------------------------ plumbing
    @property
    def client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic(max_retries=3)
        return self._client

    def _check_budget(self) -> None:
        if self.trace.cost_usd > BUDGETS.run_cost_usd:
            raise BudgetExceeded(f"Run cost ${self.trace.cost_usd:.2f} exceeded the ${BUDGETS.run_cost_usd:.2f} cap")

    def _lookup(self, key: str) -> Optional[dict]:
        if self.mode in ("replay", "auto"):
            rec = self.store.get(key)
            if rec is not None:
                return rec
            if self.mode == "replay":
                raise ReplayMiss(
                    "No recorded response for this request. Run with an API key "
                    "(THESIS_CHECK_LLM_MODE=auto or live) to record it."
                )
        return None

    @staticmethod
    def _extra(model: str) -> dict:
        if model.startswith(_FALLBACK_MODELS):
            return {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        return {}

    # ------------------------------------------------------------------ structured
    def structured(self, *, agent: str, model: str, system: str, user: str, schema: Type[T],
                   effort: str = "medium", max_tokens: int = 16000) -> T:
        payload = {"kind": "structured", "model": model, "system": system, "user": user,
                   "schema": schema.model_json_schema(), "effort": effort}
        key = _key(payload)
        rec = self._lookup(key)
        if rec is not None:
            self.trace.llm(agent=agent, model=model, usage=rec.get("usage", {}), latency_s=0.0, replayed=True,
                           key=key, stop_reason=rec.get("stop_reason", ""))
            return schema.model_validate_json(rec["text"])
        self._check_budget()
        t0 = time.time()
        resp = self.client.beta.messages.parse(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=schema,
            output_config={"effort": effort},
            cache_control={"type": "ephemeral"},
            **self._extra(model),
        )
        if resp.stop_reason == "refusal":
            raise LLMRefusal(f"{agent}: model declined ({getattr(resp, 'stop_details', None)})")
        text = next((b.text for b in resp.content if b.type == "text"), "")
        parsed = resp.parsed_output if resp.parsed_output is not None else schema.model_validate_json(text)
        usage = resp.usage.to_dict() if hasattr(resp.usage, "to_dict") else dict(resp.usage)
        self.store.put({"key": key, "agent": agent, "model": model, "text": parsed.model_dump_json(),
                        "usage": _slim_usage(usage), "stop_reason": resp.stop_reason})
        self.trace.llm(agent=agent, model=model, usage=_slim_usage(usage), latency_s=time.time() - t0,
                       replayed=False, key=key, stop_reason=resp.stop_reason)
        return parsed

    # ------------------------------------------------------------------ tool loop
    def tool_loop(self, *, agent: str, model: str, system: str, user: str, tools: List[dict],
                  submit_schema: Type[T], execute: Callable[[str, dict], Tuple[str, bool]],
                  max_turns: int, effort: str = "medium") -> Tuple[Optional[T], List[dict]]:
        """Run a ReAct loop. Returns (submitted answer or None, transcript)."""
        submit_tool = {
            "name": "submit",
            "description": "Submit your final answer for this claim. Call this exactly once, when done.",
            "input_schema": _strict_schema(submit_schema),
            "strict": True,
        }
        all_tools = tools + [submit_tool]
        messages: List[dict] = [{"role": "user", "content": user}]
        transcript: List[dict] = []
        nudged = False
        for turn in range(max_turns + 1):
            final_turn = turn == max_turns
            if final_turn:
                messages.append({"role": "user", "content": "Step limit reached. Call `submit` now with what you have; set found=false if the evidence is not there."})
            payload = {"kind": "tool_loop", "model": model, "system": system, "messages": messages,
                       "tools": all_tools, "effort": effort}
            key = _key(payload)
            rec = self._lookup(key)
            if rec is None:
                self._check_budget()
                t0 = time.time()
                resp = self.client.beta.messages.create(
                    model=model, max_tokens=16000, system=system, messages=messages, tools=all_tools,
                    output_config={"effort": effort}, cache_control={"type": "ephemeral"}, **self._extra(model),
                )
                data = resp.to_dict()
                rec = {"key": key, "agent": agent, "model": model, "content": data["content"],
                       "stop_reason": data.get("stop_reason"), "usage": _slim_usage(data.get("usage", {}))}
                self.store.put(rec)
                self.trace.llm(agent=agent, model=model, usage=rec["usage"], latency_s=time.time() - t0,
                               replayed=False, key=key, stop_reason=rec["stop_reason"] or "")
            else:
                self.trace.llm(agent=agent, model=model, usage=rec.get("usage", {}), latency_s=0.0, replayed=True,
                               key=key, stop_reason=rec.get("stop_reason") or "")
            content = rec["content"]
            if rec.get("stop_reason") == "refusal":
                raise LLMRefusal(f"{agent}: model declined")
            messages.append({"role": "assistant", "content": content})
            uses = [b for b in content if b.get("type") == "tool_use"]
            if not uses:
                if nudged or final_turn:
                    return None, transcript
                nudged = True
                messages.append({"role": "user", "content": "Use the tools if you need more evidence, then call `submit`."})
                continue
            results = []
            answer = None
            for u in uses:
                if u["name"] == "submit":
                    try:
                        answer = submit_schema.model_validate(u["input"])
                        results.append({"type": "tool_result", "tool_use_id": u["id"], "content": "Received."})
                    except Exception as e:  # invalid answer: tell the model, let it retry
                        results.append({"type": "tool_result", "tool_use_id": u["id"],
                                        "content": f"Invalid submission: {e}", "is_error": True})
                    continue
                t0 = time.time()
                out, is_error = execute(u["name"], u["input"])
                self.trace.tool(agent=agent, name=u["name"], args=u["input"], result_summary=out,
                                latency_s=time.time() - t0)
                transcript.append({"tool": u["name"], "args": u["input"], "result": out, "is_error": is_error})
                results.append({"type": "tool_result", "tool_use_id": u["id"], "content": out, "is_error": is_error})
            if answer is not None:
                return answer, transcript
            messages.append({"role": "user", "content": results})
        return None, transcript


def _slim_usage(u: dict) -> dict:
    keys = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return {k: (u.get(k) or 0) for k in keys}


def _strict_schema(model: Type[BaseModel]) -> dict:
    """JSON schema for a strict tool: inline refs, all properties required, no extras."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def fix(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return fix(defs[node["$ref"].split("/")[-1]])
            node = {k: fix(v) for k, v in node.items() if k not in ("title", "default")}
            if node.get("type") == "object" and "properties" in node:
                node["required"] = list(node["properties"])
                node["additionalProperties"] = False
            return node
        if isinstance(node, list):
            return [fix(x) for x in node]
        return node

    return fix(schema)
