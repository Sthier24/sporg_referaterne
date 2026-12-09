"""READ 1-6. Synthetic page texts in the FirstAgenda layout (no real referater in the tests)."""
import pytest

import read_pdf as r

PAGES = [
    "REFERAT Børne- og Ungdomsudvalget (2026-2029) d.\n01-12-2026\nMødedato Tirsdag\nIndholdsfortegnelse\n"
    "Skolevægring ........................ 2\n"
    "Et meget langt punkt om distriktsgrænsen mellem to skoler i den nordlige del af Viborg Kom 3\n"
    "Underskriftsark ........ 5",
    "Skolevægring\nRESUME\nUdvalget drøfter indsatsen.\nINDSTILLING\nDirektøren indstiller, at sagen drøftes.\n"
    "BESLUTNING I BØRNE- OG UNGDOMSUDVALGET (2026-2029) DEN 01-12-2026\nDrøftet.\nBeskrivelse\nTekst.",
    "Punkt 2: Et meget langt punkt om distriktsgrænsen mellem to skoler i den nordlige del af\nViborg Kommune\n26/1234",
    "RESUME\nHøringssvar.\nBESLUTNING I BØRNE- OG UNGDOMSUDVALGET (2026-2029) DEN 01-12-2026\nGodkendt.",
    "Underskrifter",
]


def test_faux_bold_is_collapsed():
    assert r.clean_page("Punkt 1: XYZPunkt 1: XYZPunkt 1: XYZPunkt 1: XYZ") == "Punkt 1: XYZ"
    assert r.clean_page("....... 12") == "....... 12"   # normal dots stay


def test_header_even_when_the_date_wraps():
    m = r.parse_header(PAGES[0])
    assert (m.kind, m.udvalg, m.date) == ("Referat", "Børne- og Ungdomsudvalget (2026-2029)", "2026-12-01")


def test_contents_with_and_without_dots():
    titles = r.parse_contents(PAGES)
    assert [p for _, p in titles] == [2, 3, 5]
    assert titles[1][0].startswith("Et meget langt punkt")


def test_items_skip_signature_page_and_use_punkt_number_and_full_title():
    items = r.split_items(PAGES)
    assert [(i.number, i.first_page, i.last_page) for i in items] == [(1, 2, 2), (2, 3, 4)]
    assert items[1].title.endswith("nordlige del af Viborg Kommune")   # wrapped title joined
    assert items[1].sagsnr == "26/1234"


def test_sections_keep_their_page():
    item = r.split_items(PAGES)[1]
    secs = {s.heading: s for s in r.split_sections(item)}
    decision = next(s for h, s in secs.items() if r.is_decision(h))
    assert decision.text == "Godkendt." and decision.page == 4


def test_closed_item_detected():
    pages = ["REFERAT Byrådet (2026-2029) d. 11-11-2026\nIndholdsfortegnelse\nSalg af grund (sagen blev på mødet "
             "behandlet som en lukket sag) 2", "Punkt 1: Salg af grund (sagen blev på mødet behandlet som\nen lukket sag)\n26/1"]
    assert r.split_items(pages)[0].closed


@pytest.mark.parametrize("text, expected", [
    ("CPR 010190-1234 her", "CPR [cpr] her"),
    ("skriv til a.b@viborg.dk", "skriv til [e-mail]"),
    ("ring 12 34 56 78", "ring [telefon]"),
    ("tlf. 12345678", "[telefon]"),
    ("Budget 2026 2027 2028 2029", "Budget 2026 2027 2028 2029"),   # year columns are NOT phone numbers
    ("Beløb 1.234.567 kr.", "Beløb 1.234.567 kr."),
])
def test_redact(text, expected):
    assert r.redact(text) == expected


def test_region_style_bare_beslutning_heading():
    """Region Midtjylland writes just 'BESLUTNING' (no udvalg, no date)."""
    pages = ["REFERAT SU for fysioterapi d. 08-10-2026\nIndholdsfortegnelse\nGensidig orientering ........ 2",
             "Gensidig orientering\nINDSTILLING\nADMINISTRATIONEN INDSTILLER,\nat orienteringen tages til orientering.\n"
             "Sagsfremstilling\nEn klinik er overtaget.\nBESLUTNING\nVedtaget som indstillet."]
    secs = r.split_sections(r.split_items(pages)[0])
    decision = [s for s in secs if r.is_decision(s.heading)]
    assert [s.text for s in decision] == ["Vedtaget som indstillet."]
