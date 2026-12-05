"""Long-term memory in SQLite (Checkpoint 2.1).

- Semantic: theses, confirmed claims, and "data facts" (e.g. which XBRL concept a
  company uses), saved only after the Fact-Checker verified them, by code at the end
  of a run, never by an agent mid-loop (Checkpoint 5.1, Design Considerations #3).
- Episodic: past runs, verdicts, confidence, and the investor's decisions. Overrides
  are stored as preferences, never as evidence: nothing here changes how claims are
  scored.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import List, Optional

from .config import MEMORY_DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS theses (id INTEGER PRIMARY KEY, investor TEXT, ticker TEXT, thesis TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS confirmed_claims (thesis_id INTEGER, claims_json TEXT, confirmed_at TEXT);
CREATE TABLE IF NOT EXISTS runs (trace_id TEXT PRIMARY KEY, thesis_id INTEGER, ticker TEXT, verdict TEXT,
                                 confidence TEXT, created TEXT, summary_json TEXT);
CREATE TABLE IF NOT EXISTS decisions (trace_id TEXT, kind TEXT, decision TEXT, note TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS data_facts (ticker TEXT, key TEXT, value TEXT, source_trace TEXT, verified_at TEXT,
                                       superseded INTEGER DEFAULT 0);
"""


class Memory:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path or MEMORY_DB)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.executescript(SCHEMA)

    @staticmethod
    def _now() -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%S")

    def save_thesis(self, investor: str, ticker: str, thesis: str) -> int:
        cur = self.db.execute("INSERT INTO theses (investor, ticker, thesis, created) VALUES (?,?,?,?)",
                              (investor, ticker, thesis, self._now()))
        self.db.commit()
        return int(cur.lastrowid)

    def save_confirmed_claims(self, thesis_id: int, claims: List[dict]) -> None:
        self.db.execute("INSERT INTO confirmed_claims VALUES (?,?,?)", (thesis_id, json.dumps(claims), self._now()))
        self.db.commit()

    def save_run(self, trace_id: str, thesis_id: Optional[int], ticker: str, verdict: str, confidence: str,
                 summary: dict) -> None:
        self.db.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?)",
                        (trace_id, thesis_id, ticker, verdict, confidence, self._now(), json.dumps(summary)))
        self.db.commit()

    def save_decision(self, trace_id: str, kind: str, decision: str, note: str = "") -> None:
        self.db.execute("INSERT INTO decisions VALUES (?,?,?,?,?)", (trace_id, kind, decision, note, self._now()))
        self.db.commit()

    def data_facts(self, ticker: str) -> dict:
        rows = self.db.execute("SELECT key, value FROM data_facts WHERE ticker=? AND superseded=0", (ticker,)).fetchall()
        return {k: json.loads(v) for k, v in rows}

    def save_data_fact(self, ticker: str, key: str, value, trace_id: str) -> None:
        """Save a verified fact; an older value for the same key is marked superseded, never deleted."""
        self.db.execute("UPDATE data_facts SET superseded=1 WHERE ticker=? AND key=? AND superseded=0", (ticker, key))
        self.db.execute("INSERT INTO data_facts (ticker, key, value, source_trace, verified_at) VALUES (?,?,?,?,?)",
                        (ticker, key, json.dumps(value), trace_id, self._now()))
        self.db.commit()

    def past_runs(self, ticker: str, limit: int = 5) -> List[dict]:
        rows = self.db.execute("SELECT trace_id, verdict, confidence, created FROM runs WHERE ticker=? "
                               "ORDER BY created DESC LIMIT ?", (ticker, limit)).fetchall()
        return [{"trace_id": r[0], "verdict": r[1], "confidence": r[2], "created": r[3]} for r in rows]
