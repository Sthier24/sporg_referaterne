"""SOURCES 1-4: the kilde registry, probing, committee menu, checklist."""
import collect
import sources as s

MENU = ('<li><a role="menuitem" href="#" data-value="92d0ca37-8277-45e8-9a1e-db2694908e93" aria-label="x">Byrådet (2022-2025)</a></li>'
        '<li><a role="menuitem" href="#" data-value="f7196c2b-8610-43fe-853d-f546bf7a7a90">Børne- og Ungdomsudvalget</a></li>'
        '<li><a role="menuitem" href="#" aria-haspopup="menu">Byråd og udvalg (2022-2025)</a></li>')   # group header: no id


SAMPLE = [
    {"key": "viborg", "system": "FirstAgenda", "url": "https://dagsordener.viborg.dk"},
    {"key": "region-midtjylland", "system": "FirstAgenda", "url": "https://dagsorden.rm.dk/"},
    {"key": "region-hovedstaden", "system": "eget system", "url": ""},          # not FirstAgenda
    {"key": "skive", "system": "ukendt", "url": ""},                            # unknown until probed
]


def test_only_firstagenda_kilder_with_an_address_are_used():
    assert s.urls(SAMPLE) == {"viborg": "https://dagsordener.viborg.dk",
                              "region-midtjylland": "https://dagsorden.rm.dk"}   # trailing / removed


def test_the_real_kilder_json_is_valid_and_feeds_collect():
    """kilder.json changes as you add and check kilder (e.g. Aarhus found 2026-12-09),
    so only its shape is tested here, not which kilder it contains."""
    sources = s.load_sources()
    keys = [k["key"] for k in sources]
    assert len(keys) == len(set(keys)), "every key once"
    assert all(k == s.slug(k) for k in keys), "keys: lowercase letters, digits and hyphens"
    assert all(u.startswith("https://") for u in s.urls(sources).values())
    assert collect.KOMMUNER == s.urls(sources)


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


def test_checklist_recognises_pages_by_content_not_file_name(tmp_path, monkeypatch):
    """Pages saved with the browser's own name ("Forside - dagsordener og referater 2023.html") count too."""
    monkeypatch.setattr(s, "SAVED_DIR", tmp_path)
    (tmp_path / "region-midtjylland").mkdir()
    links = "".join(f'href="vis?Referat-SU-for-fysioterapi-d.{d}-kl.12.00&id=0000000{i}-1111-4222-8333-944455556666"'
                     for i, d in enumerate(["15-03-2023", "27-06-2023", "13-12-2023"]))
    (tmp_path / "region-midtjylland" / "Forside - dagsordener og referater 2023.html").write_text(links)
    tasks = s.checklist("region-midtjylland", ["SU for fysioterapi"], [2023, 2024])
    assert [(t.year, t.meetings, t.path.name) for t in tasks] == [
        (2024, -1, "su-for-fysioterapi-2024.html"),                       # not saved: suggested name
        (2023, 3, "Forside - dagsordener og referater 2023.html")]        # found under the browser's name


def test_same_udvalg_ignores_period_and_spelling():
    assert s.same_udvalg("SU for fysioterapi", "SU-for-fysioterapi")
    assert s.same_udvalg("Byrådet", "Byraadet-(2026-2029)")
    assert s.same_udvalg("Byrådet (2022-2025)", "Byraadet-(2022-2025)")
    assert not s.same_udvalg("Byrådet", "Boerne--og-Ungdomsudvalget-(2026-2029)")
