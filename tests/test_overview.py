"""ASK 5 OVERVIEW and the udvalg filter in ASK 1, on a small synthetic index."""
import pytest

import ask
import build_index as b
import read_pdf as r

BYRAAD = [
    "REFERAT Byrådet (2026-2029) d. 11-11-2026\nIndholdsfortegnelse\nMødedeltagere ......... 2\n"
    "Praksisplan for fysioterapi ......... 3\nØkonomi og aktivitet ......... 4",
    "Punkt 1: Mødedeltagere\n26/10001\nBESLUTNING I BYRÅDET (2026-2029) DEN 11-11-2026\nAlle var mødt.",
    "Punkt 2: Praksisplan for fysioterapi\n26/10002\nRESUME\nNy praksisplan med flere ydernumre.\n"
    "BESLUTNING I BYRÅDET (2026-2029) DEN 11-11-2026\nPraksisplanen godkendes.",
    "Punkt 3: Økonomi og aktivitet\n26/10003\nRESUME\nStatus på økonomi.\n"
    "BESLUTNING I BYRÅDET (2026-2029) DEN 11-11-2026\nTaget til efterretning.",
]
UDVALG = [
    "REFERAT Børne- og Ungdomsudvalget (2026-2029) d. 01-12-2026\nIndholdsfortegnelse\n"
    "Praksisplan for skoler ......... 2",
    "Punkt 1: Praksisplan for skoler\n26/10009\nRESUME\nPraksisplan for skolerne.\n"
    "BESLUTNING I BØRNE- OG UNGDOMSUDVALGET (2026-2029) DEN 01-12-2026\nGodkendt.",
]
BYRAAD_ID = "3ca21836-6706-4774-a3af-dbae3521c34d"
UDVALG_ID = "9f0e1d2c-3b4a-5968-7a6b-5c4d3e2f1a0b"


@pytest.fixture
def con(tmp_path, monkeypatch):
    pages = {"byraad.pdf": BYRAAD, "udvalg.pdf": UDVALG}
    monkeypatch.setattr(r, "page_texts", lambda path: pages[path.name])
    con = b.connect(tmp_path / "index.db")
    for name, mid in [("byraad.pdf", BYRAAD_ID), ("udvalg.pdf", UDVALG_ID)]:
        pdf = tmp_path / name
        pdf.write_bytes(name.encode())
        assert b.add_pdf(con, pdf, "viborg", mid) > 0
    return con


def test_udvalg_list_counts_meetings_and_items(con):
    rows = {g["udvalg"]: g for g in ask.udvalg_list(con)}
    assert set(rows) == {"Byrådet (2026-2029)", "Børne- og Ungdomsudvalget (2026-2029)"}
    g = rows["Byrådet (2026-2029)"]
    assert (g["meetings"], g["items"], g["first"], g["last"]) == (1, 3, "2026-11-11", "2026-11-11")


@pytest.mark.parametrize("title, routine", [
    ("Mødedeltagere", True), ("Gensidig orientering", True), ("Evt.", True), ("Mødedatoer 2026", True), ("Mødeplan 2025", True),
    ("Praksisplan for fysioterapi", False), ("Orientering om kontrolstatistik", False),
])
def test_routine_items(title, routine):
    assert ask.is_routine(title) is routine


def test_items_overview_hides_routine_and_links_to_the_item_page(con):
    [m] = ask.items_overview(con, "viborg", "Byrådet (2026-2029)")
    assert m.date == "2026-11-11" and [i.number for i in m.items] == [2, 3]
    assert m.items[0].title == "Praksisplan for fysioterapi" and m.items[0].has_decision
    assert m.items[0].url.endswith(f"/pdf/GetDagsorden/{BYRAAD_ID}#page=3")
    [m] = ask.items_overview(con, "viborg", "Byrådet (2026-2029)", hide_routine=False)
    assert [i.number for i in m.items] == [1, 2, 3]


def test_items_overview_filters_titles(con):
    [m] = ask.items_overview(con, "viborg", "Byrådet (2026-2029)", contains="ØKONOMI")
    assert [i.title for i in m.items] == ["Økonomi og aktivitet"]
    assert ask.items_overview(con, "viborg", "Byrådet (2026-2029)", contains="cykelsti") == []


def test_recurring_topics_skip_routine_stopwords_and_the_udvalgs_own_name():
    titles = ["Mødedeltagere", "Mødedeltagere", "Orientering om praksisplan", "Status på praksisplan",
              "Praksisplan for fysioterapi", "Fysioterapeuterne orienterer", "Fysioterapi og økonomi",
              "Økonomi og aktivitet", "Kapacitet"]
    assert ask.recurring_topics(titles, "SU for fysioterapi") == [("praksisplan", 3), ("økonomi", 2)]
    assert ask.recurring_topics(titles, "SU for fysioterapi", top=1) == [("praksisplan", 3)]


def test_search_can_be_limited_to_one_udvalg(con):
    both = {h.udvalg for h in ask.search(con, "praksisplan", k=6, use_vectors=False)}
    assert both == {"Byrådet (2026-2029)", "Børne- og Ungdomsudvalget (2026-2029)"}
    only = ask.search(con, "praksisplan", k=6, use_vectors=False, udvalg=["Børne- og Ungdomsudvalget (2026-2029)"])
    assert only and {h.udvalg for h in only} == {"Børne- og Ungdomsudvalget (2026-2029)"}


def test_question_for_names_the_item():
    assert "„Praksisplan for fysioterapi“" in ask.question_for("Praksisplan for fysioterapi")
