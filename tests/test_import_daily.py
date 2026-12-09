"""SOURCES 5-6 (import, bookmarklet) and DAILY 1-3, with synthetic pages only."""
import pytest

import collect
import daily
import sources as s

VIB = "https://dagsordener.viborg.dk/vis?Referat-{u}-d.{d}-kl.17.00&id={i}-1111-4222-8333-944455556666"
RM = "https://dagsorden.rm.dk/vis?Referat-SU-for-fysioterapi-d.{d}-kl.12.00&id={i}-1111-4222-8333-944455556666"


def page(*urls):
    return "<html>" + "".join(f'<a href="{u}">x</a>' for u in urls) + "</html>"


# --- SOURCES 5. IMPORT ----------------------------------------------------------
def test_detect_kilde_from_the_links():
    assert s.detect_kilde(page(RM.format(d="15-03-2023", i="11111111"))) == "region-midtjylland"
    assert s.detect_kilde(page(VIB.format(u="Byraadet", d="11-11-2026", i="22222222"))) == "viborg"
    assert s.detect_kilde(page("https://example.dk/vis?Referat-X-d.01-01-2026&id=33333333-1111-4222-8333-944455556666")) is None


def test_suggested_names():
    one = collect.find_meetings(page(RM.format(d="15-03-2023", i="11111111")), "region-midtjylland")
    two_years = collect.find_meetings(page(RM.format(d="15-03-2023", i="11111111"), RM.format(d="10-12-2024", i="22222222")), "region-midtjylland")
    mixed = collect.find_meetings(page(VIB.format(u="Byraadet-(2026-2029)", d="11-11-2026", i="33333333"),
                                       VIB.format(u="Teknisk-Udvalg-(2026-2029)", d="25-11-2026", i="44444444")), "viborg")
    assert s.suggested_name(one) == "su-for-fysioterapi-2023.html"
    assert s.suggested_name(two_years) == "su-for-fysioterapi-2023-2024.html"
    assert s.suggested_name(mixed) == "blandet-2026.html"


def test_import_saved_page_and_pasted_list(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "SAVED_DIR", tmp_path)
    saved = page(RM.format(d="15-03-2023", i="11111111"), RM.format(d="27-06-2023", i="22222222"))
    key, path, found = s.import_page(saved)
    assert (key, path.name, len(found)) == ("region-midtjylland", "su-for-fysioterapi-2023.html", 2)
    assert s.import_page(saved)[1] == path                               # same page again: same file
    other = page(RM.format(d="13-12-2023", i="33333333"))
    assert s.import_page(other)[1].name == "su-for-fysioterapi-2023-2.html"   # same name, other content
    pasted = "Spørg referaterne: mødeliste fra dagsorden.rm.dk\n" + RM.format(d="10-12-2024", i="44444444")
    key, path, found = s.import_page(pasted)
    assert path.name == "su-for-fysioterapi-2024.html" and found[0].date == "2024-12-10"
    assert collect.find_meetings(path.read_text(), key)                  # stored as HTML the checklist can read


def test_import_refuses_empty_or_unknown(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "SAVED_DIR", tmp_path)
    with pytest.raises(ValueError, match="kendt kilde"):
        s.import_page("<html>ingen møder</html>")


def test_find_saved_pages_skips_unrelated_files(tmp_path):
    (tmp_path / "Forside - dagsordener og referater.html").write_text(page(RM.format(d="15-03-2023", i="11111111")))
    (tmp_path / "opskrift.html").write_text("<html>lagkage</html>")
    assert [p.name for p in s.find_saved_pages(tmp_path)] == ["Forside - dagsordener og referater.html"]


# --- SOURCES 6. BOOKMARK --------------------------------------------------------
def test_bookmarklet_is_a_single_line_javascript_url():
    assert s.BOOKMARKLET.startswith("javascript:") and "\n" not in s.BOOKMARKLET
    assert "vis\\?(Referat|Dagsorden)" in s.BOOKMARKLET and "clipboard" in s.BOOKMARKLET and "prompt(" in s.BOOKMARKLET


# --- DAILY ----------------------------------------------------------------------
def test_set_auto_marks_only_usable_kilder(tmp_path):
    p = tmp_path / "k.json"
    s.save_sources([{"key": "viborg", "system": "FirstAgenda", "url": "https://dagsordener.viborg.dk"},
                    {"key": "aarhus", "system": "ukendt", "url": ""}], p)
    daily.set_auto({"viborg", "aarhus"}, p)
    assert [k["key"] for k in daily.auto_kilder(s.load_sources(p))] == ["viborg"]


class FakeResponse:
    def __init__(self, text="", content=b"", ok=True):
        self.text, self.content, self.ok, self.status_code = text, content, ok, 200


class FakeClient:
    def __init__(self, front):
        self.front, self.requested = front, []

    def get(self, url):
        self.requested.append(url)
        return FakeResponse(content=b"%PDF-1.4 fake") if "/pdf/" in url else FakeResponse(text=self.front)


def test_daily_run_reads_front_page_downloads_new_and_indexes(tmp_path, monkeypatch):
    import build_index
    monkeypatch.setattr(collect, "ROOT", tmp_path)
    monkeypatch.setattr(collect, "DATA", tmp_path / "data")
    monkeypatch.setattr(collect, "PDF_DIR", tmp_path / "data" / "pdf")
    monkeypatch.setattr(collect, "MEETINGS_FILE", tmp_path / "data" / "meetings.json")
    monkeypatch.setattr(build_index, "connect", lambda: None)
    monkeypatch.setattr(build_index, "index_new_pdfs", lambda con, on_progress=print: 7)
    monkeypatch.setattr(build_index, "add_vectors", lambda con: 0)
    front = page(VIB.format(u="Byraadet-(2026-2029)", d="16-12-2026", i="55555555"))
    client = FakeClient(front)
    kilde = [{"key": "viborg", "url": "https://dagsordener.viborg.dk", "system": "FirstAgenda"}]
    lines = []
    result = daily.run(client, kilde, log=lines.append)
    assert result == {"new_meetings": 1, "downloaded": 1, "chunks": 7}
    assert not any("/api" in u for u in client.requested)
    assert len(list((tmp_path / "data" / "pdf" / "viborg").glob("2026-12-16_*.pdf"))) == 1
    again = daily.run(FakeClient(front), kilde, log=lines.append)          # second run: nothing new
    assert again["new_meetings"] == 0 and again["downloaded"] == 0


def test_cron_line_uses_project_python_and_contact():
    line = daily.cron_line("a@b.dk")
    assert line.startswith("13 7 * * * cd ") and 'SPOERG_KONTAKT="a@b.dk"' in line
    assert ".venv/bin/python" in line and "daily.py" in line
