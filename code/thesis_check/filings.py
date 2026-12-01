"""Filing text: ingest, chunk, index (Chroma) and search (Checkpoint 3.1).

Ingest (plain code, not an agent) downloads two years of 10-K, 10-Q and 8-K earnings
releases (EX-99.1) per ticker, keeps MD&A, risk factors and the press release, splits
them by section into ~500-token chunks with a 50-token overlap, labels each chunk with
company, form, fiscal period and section, and stores them in Chroma.

search_filings filters by ticker and period BEFORE ranking, returns the top passages
with citations, drops weak matches, and never falls back to older filings.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import List, Optional

from .config import INDEX_DIR
from .financials import label_for_date, latest_quarter_end_before
from .schemas import Passage
from .sec_data import archive_url, exhibit_991, fetch_archive, submissions, ticker_dir

CHUNK_CHARS = 2000      # ~500 tokens
OVERLAP_CHARS = 200     # ~50 tokens
MAX_DISTANCE = 1.35     # cosine-ish L2 cutoff for weak matches (MiniLM, normalized)
COLLECTION = "filings"

SECTION_PATTERNS = [
    (re.compile(r"^item\s*1a\.?\s*risk factors", re.I), "Risk Factors"),
    (re.compile(r"^item\s*[27]\.?\s*management.s discussion", re.I), "MD&A"),
    (re.compile(r"^item\s*7a\.?|^item\s*3\.?\s*quantitative", re.I), "Market Risk"),
    (re.compile(r"^item\s*8\.?\s*financial statements|^item\s*4\.?\s*controls", re.I), "Other"),
    (re.compile(r"^item\s*1\.?\s*(business|financial statements)", re.I), "Other"),
    (re.compile(r"^outlook\b", re.I), "Outlook"),
]
KEEP_SECTIONS = {"Risk Factors", "MD&A", "Outlook", "Press release"}


# ------------------------------------------------------------------ ingest

def html_to_text(html: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for tag in soup.find_all(["script", "style"]):
        tag.decompose()
    for tag in soup.find_all(lambda t: t.name and t.name.lower() in ("ix:header",)):
        tag.decompose()
    for tag in soup.find_all(style=re.compile(r"display:\s*none", re.I)):
        tag.decompose()
    text = soup.get_text("\n")
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    out, blank = [], False
    for ln in lines:
        if not ln:
            if not blank:
                out.append("")
            blank = True
            continue
        out.append(ln)
        blank = False
    return "\n".join(out)


def split_sections(text: str, form: str) -> List[tuple[str, str]]:
    """[(section, paragraph)] keeping only the sections retrieval uses."""
    section = "Press release" if form == "8-K" else "Other"
    paras, buf = [], []
    for ln in text.split("\n"):
        stripped = ln.strip()
        for pat, name in SECTION_PATTERNS:
            if len(stripped) < 120 and pat.search(stripped):
                if buf:
                    paras.append((section, " ".join(buf)))
                    buf = []
                section = name if not (form == "8-K" and name == "Other") else section
                break
        if not stripped:
            if buf:
                paras.append((section, " ".join(buf)))
                buf = []
            continue
        buf.append(stripped)
    if buf:
        paras.append((section, " ".join(buf)))
    return [(s, p) for s, p in paras if s in KEEP_SECTIONS and len(p) > 40]


def chunk_paragraphs(paras: List[tuple[str, str]]) -> List[tuple[str, str]]:
    """Group paragraphs into ~500-token chunks within a section, cut at paragraph breaks."""
    chunks, cur, cur_sec = [], "", None
    for sec, p in paras:
        if cur and (sec != cur_sec or len(cur) + len(p) > CHUNK_CHARS):
            chunks.append((cur_sec, cur))
            cur = cur[-OVERLAP_CHARS:] if sec == cur_sec else ""
        cur_sec = sec
        cur = (cur + "\n" + p).strip()
        while len(cur) > CHUNK_CHARS * 1.5:  # a single very long paragraph
            chunks.append((cur_sec, cur[:CHUNK_CHARS]))
            cur = cur[CHUNK_CHARS - OVERLAP_CHARS:]
    if cur:
        chunks.append((cur_sec, cur))
    return chunks


def target_filings(ticker: str, years: int = 2) -> List[dict]:
    """10-K, 10-Q and earnings 8-Ks (item 2.02) from the last `years` years."""
    subs = submissions(ticker)
    cutoff = date.fromordinal(date.today().toordinal() - 365 * years).isoformat()
    rows = []
    for f in subs["filings"]:
        if f["filingDate"] < cutoff:
            continue
        if f["form"] in ("10-K", "10-Q") or (f["form"] == "8-K" and "2.02" in (f.get("items") or "")):
            rows.append(f)
    return rows


def ingest(ticker: str, years: int = 2, log=print) -> dict:
    """Download filing text into the cache (needs SEC_USER_AGENT for new documents)."""
    tdir = ticker_dir(ticker) / "filings"
    tdir.mkdir(parents=True, exist_ok=True)
    manifest_path = ticker_dir(ticker) / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    cik = submissions(ticker)["cik"]
    for f in target_filings(ticker, years):
        acc = f["accessionNumber"]
        if acc in manifest:
            continue
        doc = f["primaryDocument"]
        if f["form"] == "8-K":
            doc = exhibit_991(cik, acc)
            if not doc:
                log(f"  skip {acc}: no EX-99.1")
                continue
        text = html_to_text(fetch_archive(cik, acc, doc))
        if f["form"] == "8-K":
            end, label = latest_quarter_end_before(ticker, f["filingDate"])
        else:
            end = f["reportDate"]
            label = label_for_date(ticker, end) or latest_quarter_end_before(ticker, end)[1]
        (tdir / f"{acc}.txt").write_text(text)
        manifest[acc] = {"form": f["form"], "filed": f["filingDate"], "period_end": end, "fiscal_label": label,
                         "document": doc, "url": archive_url(cik, acc, doc)}
        manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True))
        log(f"  cached {f['form']} {label} filed {f['filingDate']} ({len(text):,} chars)")
    return manifest


def load_manifest(ticker: str) -> dict:
    p = ticker_dir(ticker) / "manifest.json"
    return json.loads(p.read_text()) if p.exists() else {}


# ------------------------------------------------------------------ index

def _collection():
    import chromadb

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(INDEX_DIR))
    return client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "l2"})


def build_index(ticker: str, log=print) -> int:
    """(Re)build the Chroma index for a ticker from cached filing text."""
    col = _collection()
    manifest = load_manifest(ticker)
    if not manifest:
        raise FileNotFoundError(f"No cached filings for {ticker}; run `thesis-check ingest {ticker}` first.")
    existing = col.get(where={"ticker": ticker.upper()}, include=[])
    if existing["ids"]:
        col.delete(ids=existing["ids"])
    n = 0
    for acc, m in manifest.items():
        text = (ticker_dir(ticker) / "filings" / f"{acc}.txt").read_text()
        chunks = chunk_paragraphs(split_sections(text, m["form"]))
        ids, docs, metas = [], [], []
        for i, (sec, body) in enumerate(chunks):
            header = f"{ticker.upper()} | {m['form']} | {m['fiscal_label']} | {sec}"
            ids.append(f"{ticker.upper()}:{acc}:{i}")
            docs.append(f"{header}\n{body}")
            metas.append({"ticker": ticker.upper(), "form": m["form"], "fiscal_label": m["fiscal_label"],
                          "period_end": m["period_end"], "filed": m["filed"], "section": sec,
                          "accession": acc, "url": m["url"]})
        for s in range(0, len(ids), 200):
            col.add(ids=ids[s:s + 200], documents=docs[s:s + 200], metadatas=metas[s:s + 200])
        n += len(ids)
        log(f"  indexed {m['form']} {m['fiscal_label']}: {len(ids)} chunks")
    return n


def indexed_periods(ticker: str, forms: Optional[List[str]] = None) -> List[str]:
    """Fiscal labels with indexed documents, latest first."""
    manifest = load_manifest(ticker)
    rows = sorted(((m["period_end"], m["fiscal_label"]) for m in manifest.values()
                   if not forms or m["form"] in forms), reverse=True)
    seen, out = set(), []
    for _, label in rows:
        if label not in seen:
            seen.add(label)
            out.append(label)
    return out


def search_filings(ticker: str, query: str, period: str = "latest", forms: Optional[List[str]] = None,
                   k: int = 5) -> List[Passage]:
    """Top-k passages for a query within ONE fiscal period (filter first, then rank)."""
    labels = indexed_periods(ticker, forms)
    if not labels:
        return []
    label = labels[0] if period == "latest" else period
    where = [{"ticker": ticker.upper()}, {"fiscal_label": label}]
    if forms:
        where.append({"form": {"$in": forms}})
    col = _collection()
    res = col.query(query_texts=[query], n_results=k, where={"$and": where},
                    include=["documents", "metadatas", "distances"])
    out = []
    for cid, doc, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
        if dist > MAX_DISTANCE:
            continue
        out.append(Passage(chunk_id=cid, text=doc.split("\n", 1)[1] if "\n" in doc else doc,
                           ticker=meta["ticker"], form=meta["form"], fiscal_label=meta["fiscal_label"],
                           period_end=meta["period_end"], filed=meta["filed"], section=meta["section"],
                           accession=meta["accession"], url=meta["url"], score=round(1 - dist / 2, 4)))
    return out


def get_chunk(chunk_id: str) -> Optional[Passage]:
    col = _collection()
    res = col.get(ids=[chunk_id], include=["documents", "metadatas"])
    if not res["ids"]:
        return None
    doc, meta = res["documents"][0], res["metadatas"][0]
    return Passage(chunk_id=chunk_id, text=doc.split("\n", 1)[1] if "\n" in doc else doc, ticker=meta["ticker"],
                   form=meta["form"], fiscal_label=meta["fiscal_label"], period_end=meta["period_end"],
                   filed=meta["filed"], section=meta["section"], accession=meta["accession"], url=meta["url"])


def index_ready(ticker: str) -> bool:
    try:
        return bool(_collection().get(where={"ticker": ticker.upper()}, limit=1, include=[])["ids"])
    except Exception:
        return False
