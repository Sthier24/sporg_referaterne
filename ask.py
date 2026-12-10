"""
ask.py  =  STEP 3: search the referater and answer with sources
==============================================================
  1. SEARCH   find the most relevant chunks (keyword + meaning, combined)
  2. PROMPT   give the local model ONLY those chunks, numbered [1], [2] …
  3. ANSWER   the model must cite them; we check every citation afterwards

The model runs on your own computer with Ollama, so the referater are never
sent to an AI company (the kommuner's robots.txt makes clear they don't want
AI crawlers; this respects the spirit of that).

Sections (same names in README.md):
  ASK 1  SEARCH    keyword (FTS5, all words first) + meaning (vectors) + rank fusion   (search)
  ASK 1b DECISION  always add each item's FINAL decision              (add_final_decisions)
  ASK 2  PROMPT    instructions + numbered sources                    (build_prompt)
  ASK 3  MODEL     talk to Ollama                                     (ollama_chat, local_models)
  ASK 4  CHECK     which [n] were cited, and do they exist?           (check_citations)
  ASK 5  OVERVIEW  what does an udvalg actually deal with?            (udvalg_list, items_overview, recurring_topics)
"""
from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass, field

import requests

from build_index import EMBED_MODEL, OLLAMA_URL, connect, embed_texts, from_blob
from collect import display_name

# ---------------------------------------------------------------------------
# ASK 1. SEARCH
# ---------------------------------------------------------------------------
STOPWORDS = set("""og i at det en den til er som på de med af for ikke der var har om vi
hvad hvem hvor hvordan hvornår hvilke hvilken har have blev bliver kan skal vil sig
noget nogen om fra ved efter over under alle eller men også så sin sine sit deres the står stod
dem denne dette disse jeg du man mig ind ud op ned nu når mere mest meget været være blevet hvorfor hvis
nogle nye nyt ny seneste sidste""".split())
# Words people use in a QUESTION that a referat rarely uses the same way: requiring
# them ("besluttet") would miss "Indstillingen godkendes". The filters (kilde,
# udvalg) already cover "udvalget" and "byrådet".
QUESTION_WORDS = set("""besluttet beslutning beslutninger beslutte besluttede vedtaget vedtog vedtage sagt sagde
forhold sag sagen sager emne emnet vedrørende angående udvalg udvalget udvalgets byrådet byråd
regionsrådet kommunen regionen punkt punktet møde mødet""".split())
DECISION_BOOST = 1.3   # decisions answer "what was decided?" best


@dataclass
class Hit:
    id: int
    kommune: str
    udvalg: str
    date: str
    item_no: int
    item_title: str
    section: str
    is_decision: bool
    page: int
    url: str
    text: str
    score: float = 0.0
    meeting_id_key: str = ""   # meeting id (for ASK 1b)
    final: bool = False    # the decision of the meeting this referat is from (see ASK 1b)

    def label(self) -> str:
        """How a source is shown to a person: kommune, udvalg, date, item, section."""
        d = f"{self.date[8:10]}.{self.date[5:7]}.{self.date[:4]}"
        mark = " (ENDELIG BESLUTNING)" if self.final else ""
        return f"{display_name(self.kommune)} · {self.udvalg} · {d} · punkt {self.item_no}: {self.item_title} · {self.section}{mark}"


ENDINGS = ("erne", "ernes", "enes", "ene", "ens", "ers", "er", "en", "es", "e", "s")   # not "et": aktivitet, budget


def stem(word: str) -> str:
    """Cut a common Danish ending, so the prefix search (*) finds the other forms:
    'økonomien' -> 'økonomi', 'skolelukninger' -> 'skolelukning',
    'kontrolstatistikken' -> 'kontrolstatistik'. Short words are left alone."""
    for e in ENDINGS:
        if word.endswith(e) and len(word) - len(e) >= 4:
            word = word[: -len(e)]
            break
    if len(word) >= 5 and word[-1] == word[-2] and word[-1] not in "aeiouyæøå":
        word = word[:-1]   # 'statistikk' (from 'statistikken') -> 'statistik'
    return word


def query_words(question: str) -> list[str]:
    """The words worth searching for, stemmed, in order, no duplicates."""
    words = []
    for w in re.findall(r"[a-zæøå0-9]{3,}", question.lower()):
        if w in STOPWORDS or w in QUESTION_WORDS:
            continue
        w = stem(w)
        if w not in words:
            words.append(w)
    return words


def fts_query(question: str, all_words: bool = False) -> str:
    """'Hvad er besluttet om skolelukninger i økonomien?' ->
    '"skolelukning"* OR "økonomi"*'  (or with AND when all_words=True).
    Prefix match (*) catches endings and compounds."""
    return (" AND " if all_words else " OR ").join(f'"{w}"*' for w in query_words(question))


def _filters(kommuner: list[str] | None, since: str | None, udvalg: list[str] | None = None) -> tuple[str, list]:
    sql, args = "", []
    if kommuner:
        sql += f" AND c.kommune IN ({','.join('?' * len(kommuner))})"
        args += kommuner
    if udvalg:
        sql += f" AND c.udvalg IN ({','.join('?' * len(udvalg))})"
        args += udvalg
    if since:
        sql += " AND c.date >= ?"
        args.append(since)
    return sql, args


def keyword_search(con: sqlite3.Connection, question: str, limit: int, kommuner=None, since=None,
                   udvalg=None) -> list[Hit]:
    """Two keyword searches, combined: chunks with ALL the words (precise) and chunks
    with ANY of them (nothing lost). A chunk's score = Σ 1/(60 + rank) over both
    lists, so chunks with all the words rise to the top, but a strong match on one
    rare word still gets a place. Short words (under 4 letters) are left out of the
    ALL search: 'ske' would require 'sker', 'skete', 'skema' …"""
    where, args = _filters(kommuner, since, udvalg)
    words = query_words(question)
    strict = [w for w in words if len(w) >= 4 or w.isdigit()]
    queries = [" OR ".join(f'"{w}"*' for w in words)]
    if len(strict) >= 2:
        queries.append(" AND ".join(f'"{w}"*' for w in strict))
    rows_by_id: dict[int, sqlite3.Row] = {}
    scores: dict[int, float] = {}
    for q in queries:
        if not q:
            continue
        rows = con.execute(
            "SELECT c.*, bm25(chunks_fts, 3.0, 1.0, 1.0) AS rank FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid"
            f" WHERE chunks_fts MATCH ? {where} ORDER BY rank LIMIT ?", [q, *args, limit]).fetchall()
        for rank, r in enumerate(rows):
            rows_by_id.setdefault(r["id"], r)
            scores[r["id"]] = scores.get(r["id"], 0.0) + 1 / (60 + rank)
    best = sorted(scores, key=scores.get, reverse=True)[:limit]
    return [_hit(rows_by_id[i], scores[i]) for i in best]


def vector_search(con: sqlite3.Connection, question: str, limit: int, kommuner=None, since=None,
                  udvalg=None) -> list[Hit]:
    """Cosine similarity against every stored vector (fine for tens of thousands of chunks)."""
    where, args = _filters(kommuner, since, udvalg)
    rows = con.execute(f"SELECT c.* FROM chunks c WHERE c.vector IS NOT NULL {where}", args).fetchall()
    if not rows:
        return []
    q = embed_texts([question])[0]
    qn = math.sqrt(sum(x * x for x in q)) or 1.0
    scored = []
    for r in rows:
        v = from_blob(r["vector"])
        dot = sum(a * b for a, b in zip(q, v))
        vn = math.sqrt(sum(x * x for x in v)) or 1.0
        scored.append((dot / (qn * vn), r))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [_hit(r, s) for s, r in scored[:limit]]


def _hit(r: sqlite3.Row, score: float) -> Hit:
    return Hit(r["id"], r["kommune"], r["udvalg"], r["date"], r["item_no"], r["item_title"], r["section"],
               bool(r["is_decision"]), r["page"], r["url"], r["text"], score, meeting_id_key=r["meeting_id"])


def search(con: sqlite3.Connection, question: str, k: int = 8, kommuner=None, since=None,
           use_vectors: bool = True, udvalg=None) -> list[Hit]:
    """Reciprocal rank fusion: a chunk's score = Σ 1/(60 + its rank) over both lists.
    Simple, robust, and needs no tuning between the two very different scores.
    udvalg: only search these udvalg (exact names as stored, e.g. 'SU for fysioterapi')."""
    lists = [keyword_search(con, question, 30, kommuner, since, udvalg)]
    if use_vectors:
        try:
            lists.append(vector_search(con, question, 30, kommuner, since, udvalg))
        except requests.RequestException:
            pass  # Ollama not running: keyword search alone still works
    hits_by_id: dict[int, Hit] = {}
    scores: dict[int, float] = {}
    for hits in lists:
        for rank, h in enumerate(hits):
            hits_by_id.setdefault(h.id, h)
            boost = DECISION_BOOST if h.is_decision else 1.0
            scores[h.id] = scores.get(h.id, 0.0) + boost / (60 + rank)
    for hid, s in scores.items():
        hits_by_id[hid].score = s
    top = sorted(hits_by_id.values(), key=lambda h: h.score, reverse=True)[:k]
    return add_final_decisions(con, top)


# ---------------------------------------------------------------------------
# ASK 1b. FINAL DECISION
#   A byråd referat also contains the EARLIER steps of a case: "BESLUTNING I
#   TEKNISK UDVALG … DEN 21-10-2026" is really a recommendation (indstilling) to
#   the byråd. What was actually decided is the decision dated the day of THIS
#   meeting. Search can miss that short chunk, and a small model then mistakes the
#   committee's recommendation for the decision. So for every item found, the
#   final decision is always added and marked.
# ---------------------------------------------------------------------------
def is_final_decision(section: str, meeting_date: str) -> bool:
    """'BESLUTNING I BYRÅDET (2026-2029) DEN 11-11-2026' on a 2026-11-11 referat -> True.
    A bare 'BESLUTNING' (Region Midtjylland) can only be this meeting's own decision -> True."""
    heading = section.strip().upper()
    if heading == "BESLUTNING":
        return True
    dd_mm_yyyy = f"{meeting_date[8:10]}-{meeting_date[5:7]}-{meeting_date[:4]}"
    return heading.startswith("BESLUTNING") and heading.endswith(dd_mm_yyyy)


def add_final_decisions(con: sqlite3.Connection, hits: list[Hit], max_items: int = 4) -> list[Hit]:
    """Mark final decisions among the hits, and insert any missing one right before
    the first hit of its item (so it gets a low source number)."""
    for h in hits:
        h.final = is_final_decision(h.section, h.date)
    result, seen_items = [], set()
    for h in hits:
        key = (h.meeting_id_key, h.item_no)
        if key not in seen_items and len(seen_items) < max_items:
            seen_items.add(key)
            if not any(x.final and (x.meeting_id_key, x.item_no) == key for x in hits):
                for r in con.execute("SELECT * FROM chunks WHERE meeting_id=? AND item_no=? AND is_decision=1",
                                     key).fetchall():
                    if is_final_decision(r["section"], r["date"]):
                        extra = _hit(r, h.score)
                        extra.final = True
                        result.append(extra)
        result.append(h)
    return result


# ---------------------------------------------------------------------------
# ASK 2. PROMPT
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """Du er en hjælpsom assistent, der besvarer spørgsmål om beslutninger i danske byråd og udvalg.
Regler:
1. Brug KUN de nummererede kilder nedenfor. Brug ikke din egen viden.
2. Henvis til kilderne med deres nummer i firkantede parenteser, fx [1] eller [2][3], efter hver oplysning.
3. Skriv hvem der besluttede (byråd eller udvalg, kommune) og hvornår.
4. Skeln mellem en indstilling (et forslag) og en beslutning (det, der blev vedtaget).
   Kilder markeret (ENDELIG BESLUTNING) viser, hvad der faktisk blev besluttet, og af hvem.
   Et udvalgs tidligere "BESLUTNING" i samme sag er som regel kun en indstilling eller anbefaling.
5. Kun hvis INGEN del af svaret findes i kilderne, skriv: "Det fremgår ikke af de referater, jeg har adgang til."
   Findes en del af svaret, så svar med den del og sig kort, hvad kilderne ikke oplyser.
6. Svar kort og klart på dansk."""


def build_prompt(question: str, hits: list[Hit]) -> list[dict]:
    sources = "\n\n".join(f"[{i}] {h.label()}\n{h.text}" for i, h in enumerate(hits, start=1))
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Kilder:\n\n{sources}\n\nSpørgsmål: {question}"}]


# ---------------------------------------------------------------------------
# ASK 3. MODEL (Ollama on your own computer)
# ---------------------------------------------------------------------------
def local_models() -> list[str]:
    """Chat models installed in Ollama (embedding models left out)."""
    r = requests.get(f"{OLLAMA_URL}/api/tags", timeout=5)
    r.raise_for_status()
    names = [m["name"] for m in r.json().get("models", [])]
    return [n for n in names if not n.startswith((EMBED_MODEL, "nomic-embed", "mxbai-embed", "all-minilm"))]


def context_size(messages: list[dict]) -> int:
    """Ollama's default context is small and SILENTLY cuts long prompts. Danish text is
    roughly 3 characters per token; add room for the answer; round up to 4096s."""
    tokens = sum(len(m["content"]) for m in messages) // 3 + 1500
    return min(max(8192, -(-tokens // 4096) * 4096), 32768)


def ollama_chat(messages: list[dict], model: str) -> str:
    r = requests.post(f"{OLLAMA_URL}/api/chat", timeout=600, json={
        "model": model, "messages": messages, "stream": False,
        # temperature 0.1: stick to the sources.
        "options": {"temperature": 0.1, "num_ctx": context_size(messages)}})
    r.raise_for_status()
    return r.json()["message"]["content"]


# ---------------------------------------------------------------------------
# ASK 4. CHECK the citations
# ---------------------------------------------------------------------------
@dataclass
class Answer:
    text: str
    sources: list[Hit]
    cited: list[int] = field(default_factory=list)      # source numbers the answer uses
    invalid: list[int] = field(default_factory=list)    # numbers that don't exist (model made them up)

    @property
    def warning(self) -> str:
        if self.invalid:
            return f"Svaret henviser til kilder, der ikke findes: {self.invalid}. Læs kilderne selv."
        if not self.cited and "fremgår ikke" not in self.text:
            return "Svaret har ingen kildehenvisninger. Stol ikke på det uden at læse kilderne."
        return ""


CITATION = re.compile(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\]")   # [1]  [1, 4]  [1,4]  [2-3]


def check_citations(text: str, n_sources: int) -> tuple[list[int], list[int]]:
    numbers = set()
    for group in CITATION.findall(text):
        if any(int(n) > 99 for n in re.findall(r"\d+", group)):
            continue  # "[2026]" is a year in brackets, not a source number
        for part in re.split(r"\s*,\s*", group):
            ends = [int(n) for n in re.findall(r"\d+", part)]       # "3" -> [3], "2-4" -> [2, 4]
            lo, hi = ends[0], ends[-1]
            numbers.update(range(lo, min(hi, lo + 20) + 1))   # cap: "[1-999]" is nonsense, not 999 sources
    numbers = sorted(numbers)
    return [n for n in numbers if 1 <= n <= n_sources], [n for n in numbers if not 1 <= n <= n_sources]


NOT_FOUND = "Det fremgår ikke af de referater, jeg har adgang til."


def tidy_answer(text: str, has_citations: bool) -> str:
    """Small models sometimes answer AND end with the not-found sentence. Drop it then."""
    if has_citations and NOT_FOUND in text and text.strip() != NOT_FOUND:
        text = text.replace(NOT_FOUND, "").rstrip()
    return text


def answer(con: sqlite3.Connection, question: str, model: str, k: int = 8, kommuner=None, since=None,
           use_vectors: bool = True, udvalg=None) -> Answer:
    hits = search(con, question, k, kommuner, since, use_vectors, udvalg)
    if not hits:
        return Answer(NOT_FOUND, [])
    text = ollama_chat(build_prompt(question, hits), model)
    cited, invalid = check_citations(text, len(hits))
    return Answer(tidy_answer(text, bool(cited)), hits, cited, invalid)


# ---------------------------------------------------------------------------
# ASK 5. OVERVIEW: what does an udvalg actually deal with?
#   You can only ask good questions if you know what is on the agenda. Everything
#   here is read from the index (item titles), nothing is fetched.
# ---------------------------------------------------------------------------
# Items on almost every agenda that say nothing about the subject
ROUTINE_ITEM = re.compile(
    r"^(mødedeltagere|deltagere|gensidig orientering|generel orientering|meddelelser|evt\.?|eventuelt"
    r"|godkendelse af dagsorden(en)?|mødedatoer.*|mødeplan.*|orientering fra formand(en)?|kommende møder)$", re.I)
# Words that are in many titles but are not a subject
TOPIC_STOPWORDS = set("""orientering orienterer orienteringer status drøftelse godkendelse godkendt forslag
vedrørende vedr punkt sager sagen opfølgning behandling beslutning indstilling møde mødet mødedatoer
mødedeltagere mødeplan gensidig generel eventuelt høring samt mellem inden udvalget udvalg""".split())


@dataclass
class ItemInfo:
    number: int
    title: str
    has_decision: bool   # a BESLUTNING text exists (also "taget til efterretning")
    closed: bool         # lukket punkt: the text is not public
    url: str             # the PDF at the item's first page


@dataclass
class MeetingInfo:
    date: str
    meeting_id: str
    items: list[ItemInfo] = field(default_factory=list)


def udvalg_list(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """Every (kommune, udvalg) in the index with meetings, items and period."""
    return con.execute(
        "SELECT kommune, udvalg, count(DISTINCT meeting_id) AS meetings,"
        " count(DISTINCT meeting_id || '#' || item_no) AS items, min(date) AS first, max(date) AS last"
        " FROM chunks GROUP BY kommune, udvalg ORDER BY kommune, udvalg").fetchall()


def is_routine(title: str) -> bool:
    return bool(ROUTINE_ITEM.match(title.strip().rstrip(".")))


def items_overview(con: sqlite3.Connection, kommune: str, udvalg: str, contains: str = "",
                   hide_routine: bool = True) -> list[MeetingInfo]:
    """Meetings of one udvalg, newest first, each with its items.
    contains: only items whose title contains this text (case does not matter)."""
    rows = con.execute(
        "SELECT date, meeting_id, item_no, item_title, max(is_decision) AS decided, max(closed) AS closed,"
        " (SELECT url FROM chunks c2 WHERE c2.meeting_id = c.meeting_id AND c2.item_no = c.item_no"
        "  ORDER BY page LIMIT 1) AS url"
        " FROM chunks c WHERE kommune = ? AND udvalg = ?"
        " GROUP BY meeting_id, item_no ORDER BY date DESC, meeting_id, item_no", (kommune, udvalg)).fetchall()
    needle = contains.strip().lower()
    meetings: dict[str, MeetingInfo] = {}
    for r in rows:
        title = r["item_title"] or ""
        if hide_routine and is_routine(title):
            continue
        if needle and needle not in title.lower():
            continue
        m = meetings.setdefault(r["meeting_id"], MeetingInfo(r["date"], r["meeting_id"]))
        m.items.append(ItemInfo(r["item_no"], title, bool(r["decided"]), bool(r["closed"]), r["url"] or ""))
    return list(meetings.values())


def recurring_topics(titles: list[str], udvalg: str = "", top: int = 15) -> list[tuple[str, int]]:
    """The words that come back in item titles: [('praksisplan', 5), ...].
    Each title counts once per word; only words in at least 2 titles. Words from
    the udvalg's own name ('fysioterapi' in 'SU for fysioterapi') say nothing, so
    they are skipped (also with another ending: 'fysioterapeuterne')."""
    own = [w[:7] for w in re.findall(r"[a-zæøå]{4,}", udvalg.lower())]
    counts: dict[str, int] = {}
    for t in titles:
        if is_routine(t):
            continue
        for w in set(re.findall(r"[a-zæøå]{4,}", t.lower())):
            if w in STOPWORDS or w in TOPIC_STOPWORDS or any(w[:7] == o for o in own):
                continue
            counts[w] = counts.get(w, 0) + 1
    ranked = sorted((c for c in counts.items() if c[1] >= 2), key=lambda c: (-c[1], c[0]))
    return ranked[:top]


def question_for(title: str) -> str:
    """A ready-made question about one item, for the 'Spørg om dette' button."""
    return f"Hvad står der om „{title}“, og hvad blev besluttet?"


if __name__ == "__main__":  # quick test from the terminal: python ask.py "spørgsmål" [model]
    import sys
    con = connect()
    q = sys.argv[1] if len(sys.argv) > 1 else "Hvad er besluttet om den østlige omfartsvej?"
    model = sys.argv[2] if len(sys.argv) > 2 else (local_models() or ["gemma3:4b"])[0]
    a = answer(con, q, model)
    print(a.text, "\n")
    for i, h in enumerate(a.sources, 1):
        print(f"[{i}] {h.label()}  {h.url}")
    if a.warning:
        print("\n⚠", a.warning)
