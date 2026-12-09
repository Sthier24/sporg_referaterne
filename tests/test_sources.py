"""SOURCES 1-4: the kilde registry, probing, committee menu, checklist."""
import collect
import sources as s

MENU = ('<li><a role="menuitem" href="#" data-value="92d0ca37-8277-45e8-9a1e-db2694908e93" aria-label="x">Byrådet (2022-2025)</a></li>'
        '<li><a role="menuitem" href="#" data-value="f7196c2b-8610-43fe-853d-f546bf7a7a90">Børne- og Ungdomsudvalget</a></li>'
        '<li><a role="menuitem" href="#" aria-haspopup="menu">Byråd og udvalg (2022-2025)</a></li>')   # group header: no id


def test_registry_has_the_known_kilder_and_feeds_collect():
    urls = s.urls()
    assert urls["viborg"] == "https://dagsordener.viborg.dk"
    assert urls["region-midtjylland"] == "https://dagsorden.rm.dk"
    assert "region-hovedstaden" not in urls          # own system, not FirstAgenda
    assert "aarhus" not in urls                      # unknown until probed
    assert collect.KOMMUNER == urls


def test_registry_roundtrip(tmp_path):
    p = tmp_path / "k.json"
    s.save_sources([{"key": "x", "navn": "X", "system": "FirstAgenda", "url": "https://d.x.dk/"}], p)
    assert s.urls(s.load_sources(p)) == {"x": "https://d.x.dk"}


def test_names_and_slugs():
    assert s.display_name("region-midtjylland") == "Region Midtjylland"
    assert s.slug("Børne- og Ungdomsudvalget (2026-2029)") == "boerne-og-ungdomsudvalget-2026-2029"


def test_find_udvalg_reads_committees_not_group_headers():
    assert s.find_udvalg(MENU) == ["Byrådet (2022-2025)", "Børne- og Ungdomsudvalget"]


def test_checklist_status(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "SAVED_DIR", tmp_path)
    (tmp_path / "viborg").mkdir()
    link = 'href="vis?Referat-Byraadet-d.11-11-2026-kl.17.00&id=3ca21836-6706-4774-a3af-dbae3521c34d"'
    (tmp_path / "viborg" / "byraadet-2026.html").write_text(link)
    (tmp_path / "viborg" / "byraadet-2025.html").write_text("<html>tom liste</html>")
    tasks = s.checklist("viborg", ["Byrådet"], [2024, 2025, 2026])
    assert [(t.year, t.meetings, t.done) for t in tasks] == [(2026, 1, True), (2025, 0, False), (2024, -1, False)]
    text = s.instructions("https://dagsordener.viborg.dk", tasks)
    assert "byraadet-2024.html" in text and "byraadet-2025.html" in text and "gem igen" in text
    assert "byraadet-2026.html" not in text


class FakeResponse:
    def __init__(self, text, ok=True):
        self.text, self.ok = text, ok


class FakeClient:
    def __init__(self, allowed, pages):
        self._allowed, self.pages = allowed, pages

    def allowed(self, url):
        return self._allowed.get(url.rstrip("/"), True)

    def get(self, url):
        if url.rstrip("/") not in self.pages:
            raise ConnectionError("no such host")
        return FakeResponse(self.pages[url.rstrip("/")])


def test_probe_finds_firstagenda_on_the_second_address():
    kilde = {"key": "skive", "navn": "Skive Kommune", "domaene": "skive.dk", "system": "ukendt", "url": "", "status": "ukendt"}
    client = FakeClient({}, {"https://dagsorden.skive.dk": "<footer>FirstAgenda</footer>"})
    result = s.probe(client, kilde)
    assert (result["system"], result["url"], result["status"]) == ("FirstAgenda", "https://dagsorden.skive.dk", "FirstAgenda fundet")
    assert kilde["status"] == "ukendt"                # the original is not changed


def test_probe_reports_robots_refusal_and_not_found():
    kilde = {"key": "x", "navn": "X", "domaene": "x.dk", "system": "ukendt", "url": "", "status": "ukendt"}
    refuse_all = {u: False for u in s.candidate_urls(kilde)}
    assert s.probe(FakeClient(refuse_all, {}), kilde)["status"] == "robots.txt tillader ikke programmer"
    assert s.probe(FakeClient({}, {}), kilde)["status"].startswith("ikke fundet")
