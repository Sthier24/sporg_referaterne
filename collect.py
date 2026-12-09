#!/usr/bin/env python3
"""
collect.py  =  STEP 1: find referater and download their PDFs
==============================================================
The three kommuner publish on FirstAgenda sites (dagsordener.<kommune>.dk).
Their robots.txt bans AI crawlers completely and bans /api for everyone, but
allows ordinary programs to read the pages. So this program:

  * identifies itself honestly (USER_AGENT, with your contact address),
  * checks robots.txt before EVERY request and skips anything not allowed,
  * never touches /api (the meeting lists behind the menus live there),
  * waits PAUSE_SECONDS between requests and never downloads a PDF twice.

Where meetings come from:
  * the front page of each site (allowed): this year's Byråd meetings + the
    latest meetings of all udvalg. Run collect.py e.g. daily to pick up new ones.
  * HTML pages YOU saved in your browser (--from-html): older meeting lists.
  * PDFs YOU downloaded (--import-pdf).

Sections (same names in README.md):
  COLLECT 1  SITES     the kommuner and their addresses          (KOMMUNER)
  COLLECT 2  POLITE    robots.txt, user agent, pauses            (PoliteClient)
  COLLECT 3  MEETINGS  find meeting links in HTML                (find_meetings)
  COLLECT 4  DOWNLOAD  fetch PDFs into data/pdf/<kommune>/       (download_pdfs)
  COLLECT 5  IMPORT    add PDFs you downloaded yourself           (import_pdf)

Usage:
  export SPOERG_KONTAKT="din@mail.dk"        # shown to the kommune in every request
  python collect.py                          # front pages of all three kommuner
  python collect.py --kommune viborg
  python collect.py --from-html "gemt/*.html" --kommune viborg
  python collect.py --import-pdf "Byrådet_(2026-2029)-Referat.pdf" --kommune viborg
"""
from __future__ import annotations

import argparse
import glob
import html
import json
import os
import re
import shutil
import sys
import time
import urllib.robotparser
from dataclasses import asdict, dataclass
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PDF_DIR = DATA / "pdf"
MEETINGS_FILE = DATA / "meetings.json"   # every meeting we know of; read by build_index.py

# ---------------------------------------------------------------------------
# COLLECT 1. SITES
# ---------------------------------------------------------------------------
# Kommuner AND regioner come from kilder.json (see sources.py): every kilde on
# FirstAgenda with a known address. Add or change kilder there, or on the app's
# "Kilder" page. Keys: lowercase, letters and hyphens (folder names, --kommune).
from sources import display_name, urls  # noqa: E402  (display_name re-exported for app/ask)

KOMMUNER = urls()


def pdf_url(kommune: str, meeting_id: str) -> str:
    return f"{KOMMUNER[kommune]}/pdf/GetDagsorden/{meeting_id}"


def meeting_url(kommune: str, meeting_id: str) -> str:
    return f"{KOMMUNER[kommune]}/vis?id={meeting_id}"


# ---------------------------------------------------------------------------
# COLLECT 2. POLITE CLIENT
# ---------------------------------------------------------------------------
PAUSE_SECONDS = 3.0


def user_agent(contact: str | None = None) -> str:
    contact = (contact or os.environ.get("SPOERG_KONTAKT", "")).strip()
    if not contact:
        sys.exit('Set your contact address first, e.g.  export SPOERG_KONTAKT="din@mail.dk"\n'
                 "It is sent with every request, so the kommune can reach you.")
    return f"SpoergReferaterne/0.1 (privat laeringsprojekt; kontakt: {contact})"


class PoliteClient:
    """requests + robots.txt check before every call + a pause between calls."""

    def __init__(self, agent: str, pause: float = PAUSE_SECONDS):
        self.agent, self.pause = agent, pause
        self.session = requests.Session()
        self.session.headers["User-Agent"] = agent
        self.robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._last = 0.0

    def allowed(self, url: str) -> bool:
        site = "/".join(url.split("/")[:3])
        if site not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            r = self._get(site + "/robots.txt")
            rp.parse(r.text.splitlines() if r.ok else [])
            self.robots[site] = rp
        return self.robots[site].can_fetch(self.agent, url)

    def get(self, url: str) -> requests.Response | None:
        if "/api" in url or not self.allowed(url):
            print(f"  skipped (not allowed by robots.txt): {url}")
            return None
        return self._get(url)

    def _get(self, url: str) -> requests.Response:
        wait = self.pause - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()
        return self.session.get(url, timeout=60)


# ---------------------------------------------------------------------------
# COLLECT 3. MEETINGS: links look like
#   vis?Referat-Byraadet-(2026-2029)-d.11-11-2026-kl.17.00&id=3ca21836-…
# ---------------------------------------------------------------------------
MEETING_LINK = re.compile(r"vis\?((?:Referat|Dagsorden)-[^\"'&<>\s]+)&(?:amp;)?id=([0-9a-f-]{36})")
SLUG = re.compile(r"^(Referat|Dagsorden)-(.+)-d\.(\d{2})-(\d{2})-(\d{4})")


@dataclass
class MeetingRef:
    kommune: str
    id: str
    kind: str        # Referat / Dagsorden
    udvalg_slug: str # "Byraadet-(2026-2029)" (no æøå in links; the PDF has the real name)
    date: str        # ISO date
    pdf: str = ""    # local path once downloaded


def find_meetings(page_html: str, kommune: str) -> list[MeetingRef]:
    found = {}
    for slug, mid in MEETING_LINK.findall(html.unescape(page_html)):
        m = SLUG.match(slug)
        if m:
            kind, udvalg, dd, mm, yyyy = m.groups()
            found[mid] = MeetingRef(kommune, mid, kind, udvalg, f"{yyyy}-{mm}-{dd}")
    return sorted(found.values(), key=lambda r: (r.date, r.udvalg_slug))


def load_meetings() -> dict[str, MeetingRef]:
    if not MEETINGS_FILE.exists():
        return {}
    return {d["id"]: MeetingRef(**d) for d in json.loads(MEETINGS_FILE.read_text("utf-8"))}


def save_meetings(meetings: dict[str, MeetingRef]) -> None:
    DATA.mkdir(exist_ok=True)
    rows = sorted((asdict(m) for m in meetings.values()), key=lambda d: (d["kommune"], d["date"]))
    MEETINGS_FILE.write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")


def merge(meetings: dict[str, MeetingRef], new: list[MeetingRef]) -> int:
    """Add new meetings; a Dagsorden later published as Referat is upgraded. Returns how many changed."""
    changed = 0
    for m in new:
        old = meetings.get(m.id)
        if old is None or (old.kind == "Dagsorden" and m.kind == "Referat"):
            m.pdf = "" if old is None or old.kind != m.kind else old.pdf
            meetings[m.id] = m
            changed += 1
    return changed


# ---------------------------------------------------------------------------
# COLLECT 4. DOWNLOAD (only referater: they contain the decisions)
# ---------------------------------------------------------------------------
def missing_pdfs(meetings: dict[str, MeetingRef], only_referat: bool = True) -> list[MeetingRef]:
    """Meetings whose referat is not downloaded yet."""
    return [m for m in meetings.values()
            if not (m.pdf and (ROOT / m.pdf).exists()) and (m.kind == "Referat" or not only_referat)]


def download_pdfs(client: PoliteClient, meetings: dict[str, MeetingRef], only_referat: bool = True,
                  only: set[str] | None = None, on_progress=print) -> int:
    """Download missing referater. only = meeting ids to limit to; on_progress gets one line per meeting."""
    done = 0
    todo = [m for m in missing_pdfs(meetings, only_referat) if only is None or m.id in only]
    for m in todo:
        r = client.get(pdf_url(m.kommune, m.id))
        if r is None:
            on_progress(f"  skipped (robots.txt): {m.kommune} {m.date} {m.udvalg_slug}")
            continue
        if not (r.ok and r.content[:4] == b"%PDF"):
            on_progress(f"  no PDF for {m.kommune} {m.date} {m.udvalg_slug} (HTTP {r.status_code})")
            continue
        target = PDF_DIR / m.kommune / f"{m.date}_{m.id}.pdf"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(r.content)
        m.pdf = str(target.relative_to(ROOT))
        done += 1
        on_progress(f"  ✓ {m.kommune} {m.date} {m.udvalg_slug}")
        save_meetings(meetings)  # save as we go, so an interrupted run loses nothing
    return done


# ---------------------------------------------------------------------------
# COLLECT 5. IMPORT a PDF you downloaded yourself
# ---------------------------------------------------------------------------
def import_pdf(path: Path, kommune: str, meetings: dict[str, MeetingRef]) -> MeetingRef:
    """Read the PDF's header (udvalg + date), match it to a known meeting link if
    possible (so answers can link to the kommune's page), and copy it into data/pdf/."""
    from read_pdf import page_texts, parse_header
    header = parse_header(page_texts(path)[0])
    if header is None:
        raise ValueError(f"{path}: not a FirstAgenda referat/dagsorden")
    slug_of = lambda name: re.sub(r"[^A-Za-z]", "", name.lower().replace("æ", "ae").replace("ø", "oe").replace("å", "aa"))
    match = next((m for m in meetings.values() if m.kommune == kommune and m.date == header.date
                  and slug_of(m.udvalg_slug) == slug_of(header.udvalg)), None)
    if match is None:
        import hashlib
        mid = "manuel-" + hashlib.sha1(path.read_bytes()).hexdigest()[:12]
        match = MeetingRef(kommune, mid, header.kind, header.udvalg, header.date)
        meetings[mid] = match
    target = PDF_DIR / kommune / f"{match.date}_{match.id}.pdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, target)
    match.pdf, match.kind = str(target.relative_to(ROOT)), header.kind
    return match


# ---------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kommune", choices=list(KOMMUNER), action="append",
                    help="one or more kommuner (default: all)")
    ap.add_argument("--from-html", help="saved meeting-list pages, e.g. 'gemt/*.html' (needs one --kommune)")
    ap.add_argument("--import-pdf", nargs="+", help="PDFs you downloaded yourself (needs one --kommune)")
    ap.add_argument("--no-download", action="store_true", help="only find meetings, don't fetch PDFs")
    args = ap.parse_args()
    kommuner = args.kommune or list(KOMMUNER)
    meetings = load_meetings()

    if args.import_pdf:
        if len(kommuner) != 1:
            sys.exit("--import-pdf needs exactly one --kommune")
        for f in args.import_pdf:
            m = import_pdf(Path(f), kommuner[0], meetings)
            print(f"  imported {m.kommune} {m.date} {m.udvalg_slug} -> {m.pdf}")
        save_meetings(meetings)
        return

    if args.from_html:
        if len(kommuner) != 1:
            sys.exit("--from-html needs exactly one --kommune")
        for f in glob.glob(args.from_html):
            new = find_meetings(Path(f).read_text("utf-8", errors="replace"), kommuner[0])
            print(f"{f}: {len(new)} meetings, {merge(meetings, new)} new")
        save_meetings(meetings)

    client = PoliteClient(user_agent())
    if not args.from_html:
        for k in kommuner:
            r = client.get(KOMMUNER[k] + "/")
            if r is not None and r.ok:
                new = find_meetings(r.text, k)
                print(f"{k}: front page lists {len(new)} meetings, {merge(meetings, new)} new")
        save_meetings(meetings)

    if not args.no_download:
        n = download_pdfs(client, {i: m for i, m in meetings.items() if m.kommune in kommuner})
        print(f"downloaded {n} PDFs")
    save_meetings(meetings)
    print("next: python build_index.py")


if __name__ == "__main__":
    main()
