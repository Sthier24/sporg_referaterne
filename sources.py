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
    path: Path            # where to save the page
    meetings: int = -1    # meetings found in the saved page; -1 = not saved yet

    @property
    def done(self) -> bool:
        return self.meetings > 0


def checklist(key: str, udvalg: list[str], years: list[int]) -> list[Task]:
    from collect import find_meetings   # local import: collect imports this module
    tasks = []
    for u in udvalg:
        for y in sorted(years, reverse=True):
            path = SAVED_DIR / key / f"{slug(u)}-{y}.html"
            n = -1
            if path.exists():
                found = find_meetings(path.read_text("utf-8", errors="replace"), key)
                n = sum(1 for m in found if m.date.startswith(str(y)))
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
