"""SEC EDGAR client with an on-disk cache.

- data.sec.gov JSON APIs (XBRL company facts, filing lists) work with a generic agent.
- www.sec.gov filing documents need SEC_USER_AGENT (name + contact), set by the user.

Everything fetched is cached under data/sec_cache/<TICKER>/ so runs, tests and the
demo work offline from the committed snapshot. Downloading and caching is plain code,
not an agent (Checkpoint 5.1).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

import requests

from .config import SEC_CACHE_DIR, sec_user_agent

# CIKs for the tickers used in the demo and evaluation; others are looked up online.
KNOWN_CIKS = {
    "NVDA": 1045810,
    "INTC": 50863,
    "AMD": 2488,
    "MSFT": 789019,
    "AAPL": 320193,
}

# XBRL concepts kept in the cache (the metric catalog in financials.py uses these).
KEPT_CONCEPTS = [
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
    "GrossProfit",
    "CostOfRevenue",
    "CostOfGoodsAndServicesSold",
    "OperatingIncomeLoss",
    "NetIncomeLoss",
    "ResearchAndDevelopmentExpense",
]

_last_request = 0.0


def _get(url: str, *, contact_required: bool) -> requests.Response:
    """GET with SEC's fair-access pacing (well under 10 requests per second)."""
    global _last_request
    wait = 0.15 - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    headers = {"User-Agent": sec_user_agent(required=contact_required), "Accept-Encoding": "gzip, deflate"}
    resp = requests.get(url, headers=headers, timeout=30)
    _last_request = time.time()
    resp.raise_for_status()
    return resp


def ticker_dir(ticker: str) -> Path:
    d = SEC_CACHE_DIR / ticker.upper()
    d.mkdir(parents=True, exist_ok=True)
    return d


def cik_for(ticker: str) -> int:
    t = ticker.upper()
    if t in KNOWN_CIKS:
        return KNOWN_CIKS[t]
    resp = _get("https://www.sec.gov/files/company_tickers.json", contact_required=True)
    for row in resp.json().values():
        if row["ticker"].upper() == t:
            return int(row["cik_str"])
    raise KeyError(f"Unknown ticker {ticker}")


def company_facts(ticker: str, refresh: bool = False) -> dict:
    """XBRL company facts, trimmed to the concepts the metric catalog uses."""
    path = ticker_dir(ticker) / "companyfacts.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text())
    cik = cik_for(ticker)
    raw = _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", contact_required=False).json()
    gaap = raw.get("facts", {}).get("us-gaap", {})
    trimmed = {
        "cik": cik,
        "entityName": raw.get("entityName", ""),
        "fetched": time.strftime("%Y-%m-%d"),
        "facts": {c: {"units": {"USD": gaap[c]["units"].get("USD", [])}} for c in KEPT_CONCEPTS if c in gaap},
    }
    path.write_text(json.dumps(trimmed, indent=1, sort_keys=True))
    return trimmed


def submissions(ticker: str, refresh: bool = False) -> dict:
    """Recent filings list (10-K, 10-Q, 8-K) with dates and 8-K item numbers."""
    path = ticker_dir(ticker) / "submissions.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text())
    cik = cik_for(ticker)
    raw = _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", contact_required=False).json()
    r = raw["filings"]["recent"]
    rows = []
    for i, form in enumerate(r["form"]):
        if form not in ("10-K", "10-Q", "8-K"):
            continue
        rows.append({
            "form": form,
            "filingDate": r["filingDate"][i],
            "reportDate": r["reportDate"][i],
            "accessionNumber": r["accessionNumber"][i],
            "primaryDocument": r["primaryDocument"][i],
            "items": r.get("items", [""] * len(r["form"]))[i],
        })
    trimmed = {"cik": cik, "name": raw.get("name", ""), "fetched": time.strftime("%Y-%m-%d"), "filings": rows}
    path.write_text(json.dumps(trimmed, indent=1, sort_keys=True))
    return trimmed


def archive_url(cik: int, accession: str, document: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{document}"


def fetch_archive(cik: int, accession: str, document: str) -> str:
    """Download a filing document (needs SEC_USER_AGENT)."""
    return _get(archive_url(cik, accession, document), contact_required=True).text


def exhibit_991(cik: int, accession: str) -> Optional[str]:
    """Find the EX-99.1 document (earnings press release) in an 8-K filing index."""
    from bs4 import BeautifulSoup

    idx = archive_url(cik, accession, f"{accession}-index.htm")
    html = _get(idx, contact_required=True).text
    soup = BeautifulSoup(html, "lxml")
    for row in soup.select("table.tableFile tr"):
        cells = [c.get_text(strip=True) for c in row.find_all("td")]
        link = row.find("a")
        if len(cells) >= 4 and cells[3].upper().startswith("EX-99.1") and link is not None:
            return link.get("href", "").split("/")[-1]
    return None
