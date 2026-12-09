#!/usr/bin/env python3
"""
build_index.py  =  STEP 2: turn the PDFs into a searchable database
=================================================================
Reads every PDF listed in data/meetings.json (made by collect.py), cuts it into
items and sections (read_pdf.py), cuts long sections into chunks, and stores it
all in data/index.db (SQLite, built into Python).

Search is "hybrid":
  * keyword search with SQLite FTS5 (always). Words are prefix-matched, so
    "skole" also finds "skolelukning" and "skoler": cheap Danish stemming.
  * meaning search with embeddings from a local Ollama model (optional, if
    Ollama runs and EMBED_MODEL is pulled). Finds "lukning af skoler" when the
    referat says "ændret skolestruktur".

Sections (same names in README.md):
  INDEX 1  TABLES    the database layout                      (SCHEMA)
  INDEX 2  CHUNKS    sections -> pieces of ~1200 characters   (make_chunks)
  INDEX 3  ADD       one PDF -> rows in the database          (add_pdf)
  INDEX 4  VECTORS   embeddings via Ollama (optional)         (embed_texts, add_vectors)

Usage:
  python build_index.py              # add new PDFs (fast; already indexed PDFs are skipped)
  python build_index.py --rebuild    # start over
  python build_index.py --no-vectors # keyword search only
"""
from __future__ import annotations

import argparse
import hashlib
import sqlite3
from array import array
from pathlib import Path

import requests

import read_pdf
from collect import KOMMUNER, MEETINGS_FILE, ROOT, load_meetings

INDEX_FILE = ROOT / "data" / "index.db"
OLLAMA_URL = "http://localhost:11434"
EMBED_MODEL = "bge-m3"      # multilingual (incl. Danish): `ollama pull bge-m3`
CHUNK_CHARS = 1200

# ---------------------------------------------------------------------------
# INDEX 1. TABLES
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS pdfs   (sha1 TEXT PRIMARY KEY, path TEXT, meeting_id TEXT);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    kommune TEXT, udvalg TEXT, date TEXT, meeting_id TEXT,
    item_no INTEGER, item_title TEXT, sagsnr TEXT, closed INTEGER,
    section TEXT, is_decision INTEGER, page INTEGER,
    url TEXT,          -- where a person can read it: the PDF at the right page
    text TEXT,
    vector BLOB        -- embedding (float32), NULL if not made
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    item_title, section, text, content='chunks', content_rowid='id',
    tokenize='unicode61 remove_diacritics 0'
);
"""


def connect(path: Path = INDEX_FILE) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


# ---------------------------------------------------------------------------
# INDEX 2. CHUNKS: keep paragraphs together, ~CHUNK_CHARS each
# ---------------------------------------------------------------------------
def make_chunks(text: str, size: int = CHUNK_CHARS) -> list[str]:
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    chunks, current = [], ""
    for p in paragraphs:
        if current and len(current) + len(p) + 1 > size:
            chunks.append(current)
            current = ""
        while len(p) > size:                      # one giant paragraph: hard split
            chunks.append(p[:size])
            p = p[size:]
        current = f"{current}\n{p}" if current else p
    if current:
        chunks.append(current)
    return chunks


# ---------------------------------------------------------------------------
# INDEX 3. ADD one PDF
# ---------------------------------------------------------------------------
def source_url(kommune: str, meeting_id: str, page: int) -> str:
    if meeting_id.startswith("manuel-"):
        return ""  # imported by hand, link unknown
    return f"{KOMMUNER[kommune]}/pdf/GetDagsorden/{meeting_id}#page={page}"


def add_pdf(con: sqlite3.Connection, pdf_path: Path, kommune: str, meeting_id: str) -> int:
    """Index one PDF. Returns number of chunks added (0 if it was already indexed)."""
    sha1 = hashlib.sha1(pdf_path.read_bytes()).hexdigest()
    if con.execute("SELECT 1 FROM pdfs WHERE sha1=?", (sha1,)).fetchone():
        return 0
    parsed = read_pdf.read_referat(pdf_path)
    m = parsed.meeting
    con.execute("DELETE FROM chunks WHERE meeting_id=?", (meeting_id,))  # an updated PDF replaces the old one
    added = 0
    for item in parsed.items:
        for sec in read_pdf.split_sections(item):
            for piece in make_chunks(sec.text):
                cur = con.execute(
                    "INSERT INTO chunks (kommune, udvalg, date, meeting_id, item_no, item_title, sagsnr, closed,"
                    " section, is_decision, page, url, text) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (kommune, m.udvalg, m.date, meeting_id, item.number, item.title, item.sagsnr, int(item.closed),
                     sec.heading, int(read_pdf.is_decision(sec.heading)), sec.page,
                     source_url(kommune, meeting_id, sec.page), piece))
                con.execute("INSERT INTO chunks_fts (rowid, item_title, section, text) VALUES (?,?,?,?)",
                            (cur.lastrowid, item.title, sec.heading, piece))
                added += 1
    con.execute("INSERT INTO pdfs VALUES (?,?,?)", (sha1, str(pdf_path), meeting_id))
    con.commit()
    return added


# ---------------------------------------------------------------------------
# INDEX 4. VECTORS (optional): Ollama embeddings, stored as float32 bytes
# ---------------------------------------------------------------------------
def embed_texts(texts: list[str], model: str = EMBED_MODEL) -> list[list[float]]:
    r = requests.post(f"{OLLAMA_URL}/api/embed", json={"model": model, "input": texts}, timeout=300)
    r.raise_for_status()
    return r.json()["embeddings"]


def to_blob(vec: list[float]) -> bytes:
    return array("f", vec).tobytes()


def from_blob(blob: bytes) -> array:
    a = array("f")
    a.frombytes(blob)
    return a


def add_vectors(con: sqlite3.Connection, batch: int = 16) -> int:
    rows = con.execute("SELECT id, item_title, section, text FROM chunks WHERE vector IS NULL").fetchall()
    for i in range(0, len(rows), batch):
        part = rows[i:i + batch]
        # The title and section go in too, so a chunk "knows" what it is about.
        vecs = embed_texts([f"{r['item_title']}\n{r['section']}\n{r['text']}" for r in part])
        con.executemany("UPDATE chunks SET vector=? WHERE id=?", [(to_blob(v), r["id"]) for v, r in zip(vecs, part)])
        con.commit()
        print(f"  vectors {min(i + batch, len(rows))}/{len(rows)}", end="\r")
    return len(rows)


def index_new_pdfs(con: sqlite3.Connection, on_progress=print) -> int:
    """Index every downloaded PDF not indexed yet. Returns chunks added."""
    total = 0
    for m in load_meetings().values():
        if not m.pdf or m.kommune not in KOMMUNER:
            continue  # not downloaded yet, or a kilde no longer in kilder.json
        try:
            n = add_pdf(con, ROOT / m.pdf, m.kommune, m.id)
        except Exception as e:  # one odd PDF shouldn't stop the rest
            on_progress(f"  ✗ {m.pdf}: {e}")
            continue
        if n:
            on_progress(f"  ✓ {m.kommune} {m.date} {m.udvalg_slug}: {n} chunks")
        total += n
    return total


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rebuild", action="store_true", help="delete the index and build it again")
    ap.add_argument("--no-vectors", action="store_true", help="skip embeddings (keyword search only)")
    args = ap.parse_args()
    if args.rebuild and INDEX_FILE.exists():
        INDEX_FILE.unlink()
    if not MEETINGS_FILE.exists():
        raise SystemExit("No data/meetings.json yet. Run collect.py first.")

    con = connect()
    total = index_new_pdfs(con)
    print(f"added {total} chunks; index has {con.execute('SELECT count(*) FROM chunks').fetchone()[0]}")

    if not args.no_vectors:
        try:
            n = add_vectors(con)
            print(f"\nmade {n} embeddings with {EMBED_MODEL}")
        except requests.RequestException:
            print(f"Ollama not reachable or '{EMBED_MODEL}' not pulled: keyword search only. "
                  f"For meaning search: ollama pull {EMBED_MODEL}")
    print("next: streamlit run app.py")


if __name__ == "__main__":
    main()
