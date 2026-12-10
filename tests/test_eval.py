"""EVAL 1-4 on the small synthetic index from test_overview.py."""
import json

import eval as ev
from test_overview import BYRAAD_ID, con  # noqa: F401  (con is a pytest fixture)


def test_template_skips_routine_and_leaves_questions_empty(con):
    cases = ev.make_template(con, "viborg", n=10)
    titles = {c["punkt"] for c in cases}
    assert titles == {"Praksisplan for fysioterapi", "Økonomi og aktivitet", "Praksisplan for skoler"}
    assert all(c["spørgsmål"] == "" and c["kommune"] == "viborg" and c["dato"] for c in cases)
    assert len(ev.make_template(con, "viborg", n=2)) == 2
    assert ev.make_template(con, "randers") == []


def test_load_cases_skips_empty_questions(tmp_path):
    f = tmp_path / "eval.json"
    f.write_text(json.dumps([{"spørgsmål": " Hvad med økonomien? ", "kommune": "viborg", "punkt": "Økonomi"},
                             {"spørgsmål": "", "kommune": "viborg", "punkt": "Praksisplan"}]), encoding="utf-8")
    cases, empty = ev.load_cases(f)
    assert empty == 1 and cases == [ev.Case("Hvad med økonomien?", "viborg", "Økonomi")]


def test_score_finds_the_right_item_and_its_rank(con):
    case = ev.Case("Hvordan går det med økonomien?", "viborg", "økonomi og aktivitet", "Byrådet (2026-2029)", "2026-11-11")
    rank, hits = ev.score_case(con, case, use_vectors=False)
    assert rank == 1 and hits[0].url.endswith(BYRAAD_ID + "#page=4")
    wrong_date = ev.Case(case.question, "viborg", "økonomi", dato="2020-01-01")
    assert ev.score_case(con, wrong_date, use_vectors=False)[0] is None


def test_the_udvalg_filter_is_used(con):
    case = ev.Case("praksisplan", "viborg", "Praksisplan for skoler", "Børne- og Ungdomsudvalget (2026-2029)")
    rank, hits = ev.score_case(con, case, use_vectors=False)
    assert rank == 1 and {h.udvalg for h in hits} == {case.udvalg}


def test_item_order_counts_each_item_once(con):
    hits = ev.score_case(con, ev.Case("praksisplan fysioterapi", "viborg", "x"), use_vectors=False)[1]
    items = ev.item_order(hits)
    assert len(items) == len({(h.meeting_id_key, h.item_no) for h in hits}) < len(hits)


def test_summarize():
    assert ev.summarize([1, 2, None, 5, 1]) == {"n": 5, "first": 2, "top3": 3, "found": 4}


def test_start_file_is_valid_bash():
    import subprocess
    from pathlib import Path
    start = Path(__file__).resolve().parent.parent / "Start Spørg referaterne.command"
    assert start.read_text(encoding="utf-8").startswith("#!/bin/bash")
    subprocess.run(["bash", "-n", str(start)], check=True)
