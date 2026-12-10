"""INDEX 2-3 and ASK 1-4, on a small index built from synthetic referater."""
import pytest

import ask
import build_index as b
import read_pdf as r

PAGES = [
    "REFERAT Byrådet (2026-2029) d. 11-11-2026\nIndholdsfortegnelse\nØstlig omfartsvej ved Viborg ......... 2\n"
    "Forlænget udeservering ......... 3",
    "Punkt 1: Østlig omfartsvej ved Viborg\n25/34335\nRESUME\nAnlægsbevilling til omfartsvejen.\n"
    "BESLUTNING I BYRÅDET (2026-2029) DEN 11-11-2026\nIndstillingen godkendes. Der gives en bevilling på 12 mio. kr.",
    "Punkt 2: Forlænget udeservering\n26/13193\nRESUME\nRestauranter må servere ude til kl. 24.\n"
    "BESLUTNING I BYRÅDET (2026-2029) DEN 11-11-2026\nGodkendt.",
]


@pytest.fixture
def con(tmp_path, monkeypatch):
    monkeypatch.setattr(r, "page_texts", lambda path: PAGES)
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF fake")
    con = b.connect(tmp_path / "index.db")
    assert b.add_pdf(con, pdf, "viborg", "3ca21836-6706-4774-a3af-dbae3521c34d") > 0
    assert b.add_pdf(con, pdf, "viborg", "3ca21836-6706-4774-a3af-dbae3521c34d") == 0   # same PDF twice: skipped
    return con


def test_chunks_keep_paragraphs_and_size():
    chunks = b.make_chunks("a" * 500 + "\n" + "b" * 500 + "\n" + "c" * 500, size=1200)
    assert chunks == ["a" * 500 + "\n" + "b" * 500, "c" * 500]


def test_fts_query_drops_stopwords_and_prefix_matches():
    assert ask.fts_query("Hvad er besluttet om skolelukninger i økonomien?") == '"skolelukning"* OR "økonomi"*'
    assert ask.fts_query("skolelukninger økonomien", all_words=True) == '"skolelukning"* AND "økonomi"*'


@pytest.mark.parametrize("word, stem", [
    ("økonomien", "økonomi"), ("skolelukninger", "skolelukning"), ("kontrolstatistikken", "kontrolstatistik"),
    ("aktiviteter", "aktivitet"), ("aktivitet", "aktivitet"), ("budget", "budget"), ("regionens", "region"),
    ("praksisplan", "praksisplan"),
    ("skoler", "skol"), ("vej", "vej"), ("fysioterapi", "fysioterapi"),
])
def test_stem_cuts_common_endings(word, stem):
    assert ask.stem(word) == stem


def test_all_words_first_then_any(con):
    hits = ask.search(con, "omfartsvej udeservering", k=10, use_vectors=False)
    assert {h.item_title for h in hits} == {"Østlig omfartsvej ved Viborg", "Forlænget udeservering"}   # OR fallback
    hits = ask.search(con, "bevilling til omfartsvejen", k=10, use_vectors=False)
    assert hits[0].item_title == "Østlig omfartsvej ved Viborg" and hits[0].is_decision


def test_search_finds_the_decision_first_with_a_page_link(con):
    hits = ask.search(con, "omfartsvej bevilling", k=3, use_vectors=False)
    assert hits[0].item_title == "Østlig omfartsvej ved Viborg" and hits[0].is_decision
    assert hits[0].url.endswith("/pdf/GetDagsorden/3ca21836-6706-4774-a3af-dbae3521c34d#page=2")
    assert "punkt 1: Østlig omfartsvej" in hits[0].label()


def test_filters_kommune_and_date(con):
    assert ask.search(con, "omfartsvej", kommuner=["randers"], use_vectors=False) == []
    assert ask.search(con, "omfartsvej", since="2027-01-01", use_vectors=False) == []


def test_prompt_numbers_the_sources(con):
    hits = ask.search(con, "udeservering", k=2, use_vectors=False)
    user = ask.build_prompt("Hvad med udeservering?", hits)[1]["content"]
    assert user.startswith("Kilder:\n\n[1] Viborg · Byrådet") and "[2]" in user


@pytest.mark.parametrize("text, cited, invalid", [
    ("Byrådet godkendte [1][2].", [1, 2], []),
    ("Det blev besluttet [7].", [], [7]),
    ("Ingen kilder her.", [], []),
])
def test_check_citations(text, cited, invalid):
    assert ask.check_citations(text, n_sources=3) == (cited, invalid)


def test_answer_with_a_fake_model(con, monkeypatch):
    monkeypatch.setattr(ask, "ollama_chat", lambda messages, model: "Byrådet gav 12 mio. kr. den 11.11.2026 [1].")
    a = ask.answer(con, "Hvad koster omfartsvejen?", "fake", use_vectors=False)
    assert a.cited == [1] and a.warning == ""
    monkeypatch.setattr(ask, "ollama_chat", lambda messages, model: "Den koster 12 mio. kr.")
    assert "ingen kildehenvisninger" in ask.answer(con, "omfartsvej", "fake", use_vectors=False).warning


def test_removed_kommune_is_skipped_by_build_index(tmp_path, monkeypatch):
    """A kommune deleted from KOMMUNER must not crash build_index.py."""
    import collect as c
    meetings = {"x": c.MeetingRef("ikkemere", "x", "Referat", "Byraadet", "2026-01-01", pdf="data/pdf/ikkemere/x.pdf")}
    monkeypatch.setattr(b, "load_meetings", lambda: meetings)
    monkeypatch.setattr(b, "INDEX_FILE", tmp_path / "index.db")
    monkeypatch.setattr(b, "MEETINGS_FILE", tmp_path / "meetings.json")
    (tmp_path / "meetings.json").write_text("[]")
    called = []
    monkeypatch.setattr(b, "add_pdf", lambda *a: called.append(a) or 0)
    monkeypatch.setattr("sys.argv", ["build_index.py", "--no-vectors"])
    b.main()
    assert called == []


# --- Fixes after the first real test (2026-12-08) --------------------------------
# A small model said "Teknisk Udvalg besluttede" when Teknisk Udvalg only recommended
# and the BYRÅD decided; it wrote "[1, 4]"; and it ended a good answer with "Det fremgår ikke…".

CHAIN = [
    "REFERAT Byrådet (2026-2029) d. 11-11-2026\nIndholdsfortegnelse\nAnlægsbevilling Åpromenadens legeplads ...... 2",
    "Punkt 1: Anlægsbevilling Åpromenadens legeplads\n26/1698\nRESUME\nElværksforeningen støtter legepladsen i Bjerringbro.\n"
    "BESLUTNING I TEKNISK UDVALG (2026-2029) DEN 21-10-2026\nTeknisk Udvalg indstiller til byrådet, at bevillingen forhøjes.\n"
    "BESLUTNING I ØKONOMI- OG ERHVERVSUDVALGET (2026-2029) DEN 04-11-2026\nØkonomi- og Erhvervsudvalget anbefaler indstillingen.\n"
    "BESLUTNING I BYRÅDET (2026-2029) DEN 11-11-2026\nIndstillingen fra Teknisk Udvalg godkendes.",
]


@pytest.fixture
def chain_con(tmp_path, monkeypatch):
    monkeypatch.setattr(r, "page_texts", lambda path: CHAIN)
    pdf = tmp_path / "y.pdf"
    pdf.write_bytes(b"%PDF chain")
    con = b.connect(tmp_path / "chain.db")
    b.add_pdf(con, pdf, "viborg", "3ca21836-6706-4774-a3af-dbae3521c34d")
    return con


def test_final_decision_is_recognised_by_the_meeting_date():
    assert ask.is_final_decision("BESLUTNING I BYRÅDET (2026-2029) DEN 11-11-2026", "2026-11-11")
    assert not ask.is_final_decision("BESLUTNING I TEKNISK UDVALG (2026-2029) DEN 21-10-2026", "2026-11-11")
    assert not ask.is_final_decision("Beskrivelse", "2026-11-11")


def test_final_decision_is_added_first_and_marked_even_if_search_missed_it(chain_con):
    hits = ask.search(chain_con, "elværksforeningen legepladsen", k=1, use_vectors=False)
    assert hits[0].final and hits[0].section.startswith("BESLUTNING I BYRÅDET")
    assert "(ENDELIG BESLUTNING)" in hits[0].label()
    assert sum(h.final for h in hits) == 1          # Teknisk Udvalg's step is NOT marked final


def test_prompt_explains_the_final_decision(chain_con):
    hits = ask.search(chain_con, "legepladsen", k=3, use_vectors=False)
    system, user = (m["content"] for m in ask.build_prompt("Hvem besluttede?", hits))
    assert "ENDELIG BESLUTNING" in system and "(ENDELIG BESLUTNING)" in user


@pytest.mark.parametrize("text, cited, invalid", [
    ("[1, 4]", [1, 4], []),
    ("[1,4]", [1, 4], []),
    ("[2-3]", [2, 3], []),
    ("[2 – 4]", [2, 3, 4], []),
    ("i [2026] skete det [1]", [1], []),          # a year in brackets is not a source
    ("[1, 9]", [1], [9]),
])
def test_citation_formats(text, cited, invalid):
    assert ask.check_citations(text, n_sources=5) == (cited, invalid)


def test_not_found_sentence_is_dropped_from_a_real_answer():
    nf = ask.NOT_FOUND
    assert ask.tidy_answer(f"Byrådet godkendte [1].\n\n{nf}", has_citations=True) == "Byrådet godkendte [1]."
    assert ask.tidy_answer(nf, has_citations=False) == nf          # a genuine "not found" stays


def test_context_grows_with_the_prompt():
    small = [{"content": "x" * 3000}]
    big = [{"content": "x" * 30000}]
    assert ask.context_size(small) == 8192
    assert ask.context_size(big) > 8192 and ask.context_size(big) % 4096 == 0


def test_bare_beslutning_counts_as_final():
    assert ask.is_final_decision("BESLUTNING", "2026-10-08")
