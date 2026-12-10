#!/usr/bin/env python3
"""
eval.py  =  STEP 4 (optional): how often does search find the right item?
=========================================================================
You write a few questions you know the answer to, and which item (punkt) holds
the answer. This script asks the search each question and counts how often the
right item comes first, in the top 3 and in the top 8 (what the model gets).
Run it before and after a change, and you have a number instead of a feeling.

Sections (same names in README.md):
  EVAL 1  CASES     the questions: data/eval.json                    (load_cases)
  EVAL 2  TEMPLATE  pick items from the index, you write questions   (make_template)
  EVAL 3  SCORE     search each question, where is the right item?   (item_order, score_case)
  EVAL 4  REPORT    print, and add one line to data/eval-log.txt     (summarize, main)

Usage:
  python eval.py --skabelon region-midtjylland     # 15 items to write questions for
  (open data/eval.json, write a question in your own words for each "spørgsmål")
  python eval.py                                   # search only: fast, no Ollama needed
  python eval.py --model gemma3:4b                 # also: does the answer cite the right item?

data/ is not in git: the file names real items, and your questions are yours.
"""
from __future__ import annotations

import argparse
import json
import random
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import ask
from build_index import ROOT, connect

EVAL_FILE = ROOT / "data" / "eval.json"
LOG_FILE = ROOT / "data" / "eval-log.txt"


# ---------------------------------------------------------------------------
# EVAL 1. CASES
#   {"spørgsmål": "Hvilke kriterier bruges til nye ydernumre?",
#    "kommune": "region-midtjylland", "udvalg": "SU for fysioterapi",
#    "punkt": "Kriterier til bedømmelse af ansøgere", "dato": "2025-09-30"}
#   "punkt" is (part of) the right item's title; "udvalg" and "dato" may be left out.
# ---------------------------------------------------------------------------
@dataclass
class Case:
    question: str
    kommune: str
    punkt: str
    udvalg: str = ""
    dato: str = ""


def load_cases(path: Path = EVAL_FILE) -> tuple[list[Case], int]:
    """The cases with a question written, and how many still have none."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases, empty = [], 0
    for r in raw:
        if not r.get("spørgsmål", "").strip():
            empty += 1
            continue
        cases.append(Case(r["spørgsmål"].strip(), r["kommune"], r["punkt"], r.get("udvalg", ""), r.get("dato", "")))
    return cases, empty


# ---------------------------------------------------------------------------
# EVAL 2. TEMPLATE: real items, spread over meetings; you write the questions
#   Write them as a person would ask, in your own words. Copying the title
#   makes the test too easy.
# ---------------------------------------------------------------------------
def make_template(con: sqlite3.Connection, kommune: str, udvalg: str = "", n: int = 15, seed: int = 1) -> list[dict]:
    groups = [g["udvalg"] for g in ask.udvalg_list(con) if g["kommune"] == kommune and (not udvalg or g["udvalg"] == udvalg)]
    items = []
    for u in groups:
        for m in ask.items_overview(con, kommune, u):
            items += [(u, m.date, it.title) for it in m.items if not it.closed]
    random.Random(seed).shuffle(items)
    return [{"spørgsmål": "", "kommune": kommune, "udvalg": u, "punkt": title, "dato": d}
            for u, d, title in sorted(items[:n], key=lambda x: x[1], reverse=True)]


# ---------------------------------------------------------------------------
# EVAL 3. SCORE
# ---------------------------------------------------------------------------
def is_expected(hit: ask.Hit, case: Case) -> bool:
    return (hit.kommune == case.kommune and case.punkt.lower() in hit.item_title.lower()
            and (not case.dato or hit.date == case.dato))


def item_order(hits: list[ask.Hit]) -> list[ask.Hit]:
    """One hit per item, in the order the items first appear (several chunks can be from one item)."""
    seen, order = set(), []
    for h in hits:
        key = (h.meeting_id_key, h.item_no)
        if key not in seen:
            seen.add(key)
            order.append(h)
    return order


def score_case(con: sqlite3.Connection, case: Case, k: int = 8, use_vectors: bool = True,
               use_filters: bool = True) -> tuple[int | None, list[ask.Hit]]:
    """(rank of the right item among the items found, 1 = first; None = not found), and the hits."""
    hits = ask.search(con, case.question, k, [case.kommune] if use_filters else None, None, use_vectors,
                      udvalg=[case.udvalg] if use_filters and case.udvalg else None)
    items = item_order(hits)
    for rank, h in enumerate(items, start=1):
        if is_expected(h, case):
            return rank, hits
    return None, hits


# ---------------------------------------------------------------------------
# EVAL 4. REPORT
# ---------------------------------------------------------------------------
def summarize(ranks: list[int | None]) -> dict:
    n = len(ranks)
    return {"n": n,
            "first": sum(1 for r in ranks if r == 1),
            "top3": sum(1 for r in ranks if r is not None and r <= 3),
            "found": sum(1 for r in ranks if r is not None)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Hvor ofte finder søgningen det rigtige punkt?")
    ap.add_argument("--skabelon", metavar="KILDE", help="lav data/eval.json med punkter fra denne kilde, fx region-midtjylland")
    ap.add_argument("--udvalg", default="", help="med --skabelon: kun dette udvalg")
    ap.add_argument("--antal", type=int, default=15)
    ap.add_argument("--fil", type=Path, default=EVAL_FILE)
    ap.add_argument("--kilder", type=int, default=8, help="antal kilder, som i appen (standard 8)")
    ap.add_argument("--uden-vektorer", action="store_true", help="kun ordsøgning (hurtigere, Ollama ikke nødvendig)")
    ap.add_argument("--uden-filter", action="store_true", help="søg i alle kilder og udvalg, ikke kun det rigtige")
    ap.add_argument("--model", help="lad også modellen svare, og tjek at svaret henviser til det rigtige punkt (langsomt)")
    args = ap.parse_args()
    con = connect()

    if args.skabelon:
        if args.fil.exists():
            raise SystemExit(f"{args.fil} findes allerede. Omdøb eller slet den først.")
        cases = make_template(con, args.skabelon, args.udvalg, args.antal)
        if not cases:
            raise SystemExit("Ingen punkter fundet for den kilde. Tjek navnet (fx region-midtjylland) og søgeindekset.")
        args.fil.write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Skrev {len(cases)} punkter til {args.fil}.\n"
              "Åbn filen, og skriv et spørgsmål med dine egne ord ved hvert \"spørgsmål\".\n"
              "Kør så: python eval.py")
        return

    if not args.fil.exists():
        raise SystemExit(f"{args.fil} findes ikke. Start med: python eval.py --skabelon region-midtjylland")
    cases, empty = load_cases(args.fil)
    if empty:
        print(f"({empty} punkter har endnu intet spørgsmål og springes over.)")
    if not cases:
        raise SystemExit("Der er ingen spørgsmål at prøve. Skriv dem i " + str(args.fil))

    ranks, cited_ok = [], 0
    for i, case in enumerate(cases, start=1):
        rank, hits = score_case(con, case, args.kilder, not args.uden_vektorer, not args.uden_filter)
        ranks.append(rank)
        mark = "✅" if rank == 1 else ("🟡" if rank else "❌")
        print(f"{i:2}. {mark} {rank or '–'}  {case.question}")
        if rank != 1:
            first = item_order(hits)[:1]
            print(f"       ventede: {case.punkt}" + (f"\n       fandt først: {first[0].item_title}" if first else ""))
        if args.model:
            a = ask.answer(con, case.question, args.model, args.kilder, [case.kommune] if not args.uden_filter else None,
                           None, not args.uden_vektorer, udvalg=[case.udvalg] if case.udvalg and not args.uden_filter else None)
            ok = any(is_expected(a.sources[c - 1], case) for c in a.cited)
            cited_ok += ok
            print(f"       svaret henviser til det rigtige punkt: {'ja' if ok else 'nej'}")

    s = summarize(ranks)
    line = (f"Rigtigt punkt først: {s['first']}/{s['n']} · i top 3: {s['top3']}/{s['n']} · "
            f"blandt de {args.kilder} kilder: {s['found']}/{s['n']}")
    if args.model:
        line += f" · svaret henviser rigtigt: {cited_ok}/{s['n']} ({args.model})"
    print("\n" + line)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M}  {args.fil.name}  "
                f"{'kun ord' if args.uden_vektorer else 'ord+vektorer'}  {line}\n")
    print(f"(Gemt i {LOG_FILE.relative_to(ROOT)}, så du kan sammenligne før og efter en ændring.)")


if __name__ == "__main__":
    main()
