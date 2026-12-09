"""
sources.py  =  which kommuner and regioner we know, and what to save for them
============================================================================
All kilder (kommuner and regioner) live in kilder.json: name, address, which
system they use, and whether they work with this tool. Only FirstAgenda sites
with an address can be collected; collect.py reads its KOMMUNER from here.

Sections (same names in README.md):
  SOURCES 1  REGISTRY   load/save kilder.json                         (load_sources, save_sources, urls)
  SOURCES 2  PROBE      is this kommune on FirstAgenda? (your program) (probe)
  SOURCES 3  UDVALG     committee names from a saved/front page        (find_udvalg)
  SOURCES 4  CHECKLIST  which pages to save in the browser             (checklist, instructions)
  SOURCES 5  IMPORT     saved pages / pasted lists -> the right kilde   (detect_kilde, import_page, find_saved_pages)
  SOURCES 6  BOOKMARK   one-click "copy meeting list" for the browser   (BOOKMARKLET)
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCES_FILE = ROOT / "kilder.json"
SAVED_DIR = ROOT / "gemt"           # pages you saved in the browser: gemt/<kilde>/<udvalg>-<år>.html


# ---------------------------------------------------------------------------
# SOURCES 1. REGISTRY
# ---------------------------------------------------------------------------
def load_sources(path: Path = SOURCES_FILE) -> list[dict]:
    return json.loads(path.read_text("utf-8"))


def save_sources(sources: list[dict], path: Path = SOURCES_FILE) -> None:
    path.write_text("[\n" + ",\n".join(" " + json.dumps(s, ensure_ascii=False) for s in sources) + "\n]\n", "utf-8")


def usable(s: dict) -> bool:
    """Can be collected: FirstAgenda with a known address."""
    return s.get("system") == "FirstAgenda" and bool(s.get("url"))


def urls(sources: list[dict] | None = None) -> dict[str, str]:
    """{"viborg": "https://dagsordener.viborg.dk", …} for every usable kilde."""
    return {s["key"]: s["url"].rstrip("/") for s in (sources or load_sources()) if usable(s)}


def display_name(key: str) -> str:
    """"region-midtjylland" -> "Region Midtjylland", "viborg" -> "Viborg"."""
    return " ".join(w.capitalize() for w in key.split("-"))


# ---------------------------------------------------------------------------
# SOURCES 2. PROBE: try the usual FirstAgenda addresses for a kommune.
#   Runs from YOUR program (PoliteClient: robots.txt, pause, your contact).
# ---------------------------------------------------------------------------
def candidate_urls(s: dict) -> list[str]:
    domain = s.get("domaene") or f"{s['key']}.dk"
    return [f"https://dagsordener.{domain}", f"https://dagsorden.{domain}", f"https://dagsordener-referater.{domain}"]


def probe(client, s: dict) -> dict:
    """Returns an updated copy of the kilde: status, system, url, sidst_tjekket."""
    s = dict(s, sidst_tjekket=date.today().isoformat())
    refused = False
    for url in candidate_urls(s):
        try:
            if not client.allowed(url + "/"):
                refused = True
                continue
            r = client.get(url + "/")
        except Exception:          # no such host, timeout …
            continue
        if r is not None and r.ok and "firstagenda" in r.text.lower():
            return dict(s, system="FirstAgenda", url=url, status="FirstAgenda fundet")
    if refused:
        return dict(s, status="robots.txt tillader ikke programmer")
    return dict(s, status="ikke fundet: tjek kommunens hjemmeside selv")


# ---------------------------------------------------------------------------
# SOURCES 3. UDVALG: the committee menu on any FirstAgenda page, e.g.
#   <a role="menuitem" href="#" data-value="92d0…" aria-label="Byrådet (2022-2025)under …">Byrådet (2022-2025)</a>
# ---------------------------------------------------------------------------
UDVALG_ITEM = re.compile(r'<a[^>]*role="menuitem"[^>]*data-value="[0-9a-f-]{36}"[^>]*>([^<]+)</a>')


def find_udvalg(page_html: str) -> list[str]:
    seen, names = set(), []
    for name in UDVALG_ITEM.findall(page_html):
        name = " ".join(unescape(name).split())
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def udvalg_from_saved(key: str) -> list[str]:
    """Committee names from any page saved for this kilde (all saved pages carry the full menu)."""
    names: list[str] = []
    for f in sorted((SAVED_DIR / key).glob("*.html")):
        for n in find_udvalg(f.read_text("utf-8", errors="replace")):
            if n not in names:
                names.append(n)
    return names


# ---------------------------------------------------------------------------
# SOURCES 4. CHECKLIST: one saved page per udvalg and year
# ---------------------------------------------------------------------------
def slug(text: str) -> str:
    """'Børne- og Ungdomsudvalget (2026-2029)' -> 'boerne-og-ungdomsudvalget-2026-2029'."""
    t = text.lower().replace("æ", "ae").replace("ø", "oe").replace("å", "aa")
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


@dataclass
class Task:
    kilde: str
    udvalg: str
    year: int
    path: Path            # the saved page that covers it, or the suggested name if none does
    meetings: int = -1    # meetings found for this udvalg and year; -1 = no page yet

    @property
    def done(self) -> bool:
        return self.meetings > 0


def same_udvalg(menu_name: str, link_slug: str) -> bool:
    """'SU for fysioterapi' (menu) = 'SU-for-fysioterapi' (link); 'Byrådet' = 'Byraadet-(2026-2029)'.
    Letters only, so the election period in brackets doesn't matter (the year does that job)."""
    letters = lambda t: re.sub(r"[^a-z]", "", slug(t))
    return letters(menu_name) == letters(link_slug)


def checklist(key: str, udvalg: list[str], years: list[int]) -> list[Task]:
    """One task per udvalg and year. A task is done when ANY saved page in gemt/<key>/
    holds meetings of that udvalg in that year, whatever the file is called."""
    from collect import find_meetings   # local import: collect imports this module
    folder = SAVED_DIR / key
    pages = [(f, find_meetings(f.read_text("utf-8", errors="replace"), key)) for f in sorted(folder.glob("*.html"))]
    tasks = []
    for u in udvalg:
        for y in sorted(years, reverse=True):
            path, n = folder / f"{slug(u)}-{y}.html", -1
            for f, found in pages:
                hits = sum(1 for m in found if m.date.startswith(str(y)) and same_udvalg(u, m.udvalg_slug))
                if hits > max(n, 0):
                    path, n = f, hits
                elif n < 0 and f == path:
                    n = 0          # the suggested file exists but holds nothing for this year
            tasks.append(Task(key, u, y, path, n))
    return tasks


def instructions(base_url: str, tasks: list[Task]) -> str:
    """Step-by-step text for the pages still to save (copy it, or follow it on screen)."""
    todo = [t for t in tasks if not t.done]
    if not todo:
        return "Alle valgte sider er gemt. Tryk på knapperne nedenfor for at hente referaterne."
    lines = [f"Åbn {base_url} i Chrome. For hver linje: vælg udvalg og år, tryk Søg, vent på listen,",
             "tryk Cmd + S, vælg 'Webside, komplet', og gem med præcis dette navn i mappen:", ""]
    folder = todo[0].path.parent
    lines.append(f"Mappe: {folder}")
    lines.append("")
    for i, t in enumerate(todo, 1):
        note = " (gemt, men ingen møder for året: gem igen)" if t.meetings == 0 else ""
        lines.append(f"{i:>2}. Udvalg: {t.udvalg} · År: {t.year} → {t.path.name}{note}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# SOURCES 5. IMPORT: a saved page or a pasted list -> which kilde, which file
#   The meeting links themselves say where they come from:
#   https://dagsordener.viborg.dk/vis?Referat-…&id=… -> viborg
# ---------------------------------------------------------------------------
HOST = re.compile(r"https?://([a-z0-9.-]+)/vis\?(?:Referat|Dagsorden)-", re.IGNORECASE)


def host_to_key(sources: list[dict] | None = None) -> dict[str, str]:
    return {u.split("//", 1)[1].split("/")[0].lower(): k for k, u in urls(sources).items()}


def detect_kilde(text: str, sources: list[dict] | None = None) -> str | None:
    """The kilde whose address appears most often in the page's meeting links (None if unknown)."""
    known = host_to_key(sources)
    counts: dict[str, int] = {}
    for host in HOST.findall(unescape(text)):
        key = known.get(host.lower())
        if key:
            counts[key] = counts.get(key, 0) + 1
    return max(counts, key=counts.get) if counts else None


def suggested_name(meetings: list) -> str:
    """'su-for-fysioterapi-2023.html'; a page with several udvalg (e.g. a front page) -> 'blandet-<år>.html'."""
    udvalg = {re.sub(r"-\(\d{4}-\d{4}\)$", "", m.udvalg_slug) for m in meetings}
    years = sorted({m.date[:4] for m in meetings})
    span = years[0] if len(years) == 1 else f"{years[0]}-{years[-1]}"
    return f"{slug(udvalg.pop()) if len(udvalg) == 1 else 'blandet'}-{span}.html"


def as_html(text: str) -> str:
    """A pasted list of links becomes a tiny HTML page, so it is read like any saved page."""
    if "<html" in text.lower() or "<a " in text.lower():
        return text
    links = re.findall(r"https?://\S+/vis\?\S+", text)
    return "<html><body>\n" + "\n".join(f'<a href="{u}">{u}</a>' for u in links) + "\n</body></html>\n"


def import_page(text: str, sources: list[dict] | None = None) -> tuple[str, Path, list]:
    """Store a saved page (or a pasted list) in gemt/<kilde>/ under a clear name.
    Returns (kilde, path, meetings). Raises ValueError if no meetings or unknown kilde."""
    from collect import find_meetings
    key = detect_kilde(text, sources)
    if key is None:
        raise ValueError("Siden har ingen mødelinks fra en kendt kilde (FirstAgenda). Er den med under 'Kilder'?")
    meetings = find_meetings(unescape(text), key)
    if not meetings:
        raise ValueError("Ingen møder på siden. Vælg udvalg og år, tryk Søg, og gem først, når listen vises.")
    folder = SAVED_DIR / key
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / suggested_name(meetings)
    html = as_html(text)
    i = 2
    while path.exists() and path.read_text("utf-8", errors="replace") != html:
        path = folder / suggested_name(meetings).replace(".html", f"-{i}.html")   # different content, same name
        i += 1
    path.write_text(html, "utf-8")
    return key, path, meetings


def find_saved_pages(folder: Path) -> list[Path]:
    """FirstAgenda pages saved in e.g. Overførsler (newest first); pages without meeting links are skipped."""
    pages = []
    for f in folder.glob("*.htm*"):
        try:
            head = f.read_text("utf-8", errors="replace")
        except OSError:
            continue
        if HOST.search(unescape(head)):
            pages.append(f)
    return sorted(pages, key=lambda p: p.stat().st_mtime, reverse=True)


# ---------------------------------------------------------------------------
# SOURCES 6. BOOKMARK: a bookmarklet you click on a FirstAgenda meeting list.
#   It only reads the links already on your screen (no extra requests to the
#   kommune) and copies them; you paste them on the "Hent referater" page.
# ---------------------------------------------------------------------------
BOOKMARKLET = (
    "javascript:(()=>{const re=/vis\\?(Referat|Dagsorden)-[^&]+&id=[0-9a-f-]{36}/;const s=new Set();"
    "document.querySelectorAll('a[href]').forEach(a=>{if(re.test(a.href))s.add(a.href)});"
    "if(!s.size){alert('Ingen møder på siden. Vælg udvalg og år, tryk Søg, og prøv igen.');return}"
    "const t='Spørg referaterne: mødeliste fra '+location.host+'\\n'+[...s].join('\\n');"
    "const ok=()=>alert(s.size+' møder kopieret. Indsæt dem i appen under Hent referater.');"
    "const manual=()=>prompt('Kopiér teksten (Cmd+C):',t);"
    "if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(t).then(ok,manual)}else{manual()}})();"
)
