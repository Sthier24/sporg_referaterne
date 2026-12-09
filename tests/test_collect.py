"""COLLECT 2-3: robots.txt is respected, meeting links are found."""
import collect as c

ROBOTS = "user-agent: ClaudeBot\nuser-agent: GPTBot\ndisallow: /\n\nuser-agent: *\ndisallow: /api\nallow: /\n"
FRONT = ('<a href="https://dagsordener.viborg.dk/vis?Referat-Byraadet-(2026-2029)-d.11-11-2026-kl.17.00&amp;id='
         '3ca21836-6706-4774-a3af-dbae3521c34d">x</a> <a href="https://dagsordener.viborg.dk/vis?Dagsorden-Fritidsraadet-'
         'd.10-12-2026-kl.16.00&id=a46c354e-a952-412a-ab7d-bf0f6f4f353f">y</a>')


class FakeResponse:
    def __init__(self, text="", ok=True):
        self.text, self.ok, self.status_code, self.content = text, ok, 200, text.encode()


class FakeClient(c.PoliteClient):
    """PoliteClient without network: serves the robots.txt above and records requests."""
    def __init__(self, agent):
        super().__init__(agent, pause=0)
        self.requested = []

    def _get(self, url):
        self.requested.append(url)
        return FakeResponse(ROBOTS if url.endswith("robots.txt") else "<html/>")


def test_our_agent_may_read_pages_and_pdfs_but_never_api():
    client = FakeClient("SpoergReferaterne/0.1 (kontakt: x@y.dk)")
    assert client.get("https://dagsordener.viborg.dk/") is not None
    assert client.get("https://dagsordener.viborg.dk/pdf/GetDagsorden/abc") is not None
    assert client.get("https://dagsordener.viborg.dk/api/agenda/udvalg/x") is None
    assert not any("/api" in u for u in client.requested)


def test_ai_crawlers_are_refused():
    assert FakeClient("ClaudeBot").get("https://dagsordener.viborg.dk/") is None


def test_find_meetings_reads_kind_udvalg_and_date():
    found = c.find_meetings(FRONT, "viborg")
    assert [(m.kind, m.udvalg_slug, m.date) for m in found] == [
        ("Referat", "Byraadet-(2026-2029)", "2026-11-11"), ("Dagsorden", "Fritidsraadet", "2026-12-10")]


def test_dagsorden_is_upgraded_when_referat_appears():
    meetings = {}
    c.merge(meetings, [c.MeetingRef("viborg", "id1", "Dagsorden", "Byraadet", "2026-12-16", pdf="data/old.pdf")])
    assert c.merge(meetings, [c.MeetingRef("viborg", "id1", "Referat", "Byraadet", "2026-12-16")]) == 1
    assert meetings["id1"].kind == "Referat" and meetings["id1"].pdf == ""   # will be downloaded again


def test_region_is_listed_and_named_nicely():
    assert c.KOMMUNER["region-midtjylland"] == "https://dagsorden.rm.dk"
    assert c.display_name("region-midtjylland") == "Region Midtjylland"
    assert c.display_name("viborg") == "Viborg"


def test_region_meeting_links_are_found():
    page = ('<a href="https://dagsorden.rm.dk/vis?Referat-SU-for-fysioterapi-d.12-11-2026-kl.19.00&amp;id='
            '0d6c5c2e-1111-4222-8333-944455556666">x</a>')
    m = c.find_meetings(page, "region-midtjylland")[0]
    assert (m.kind, m.udvalg_slug, m.date) == ("Referat", "SU-for-fysioterapi", "2026-11-12")
    assert c.pdf_url(m.kommune, m.id) == "https://dagsorden.rm.dk/pdf/GetDagsorden/0d6c5c2e-1111-4222-8333-944455556666"
