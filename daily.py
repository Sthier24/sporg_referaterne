#!/usr/bin/env python3
"""
daily.py  =  fetch new meetings automatically, e.g. once a day
===============================================================
For every kilde marked "auto": true in kilder.json (tick them on the
"Hent referater" page), this:
  1. reads the kilde's front page (allowed): this year's byråd meetings and the
     latest meetings of all udvalg,
  2. downloads referater not downloaded yet (same polite client as collect.py),
  3. adds them to the search index,
and writes what happened to data/daily.log.

It never touches /api, so it only picks up meetings shown on the front page.
That is enough going forward when it runs daily; older meetings still come
from pages you save (or the bookmarklet).

Run by hand:     SPOERG_KONTAKT="din@mail.dk" python daily.py
Run every day:   see "Automatisk hver dag" on the "Hent referater" page, which
                 shows the exact line to add with `crontab -e`.

Sections (same names in README.md):
  DAILY 1  WHICH   kilder marked auto                       (auto_kilder, set_auto)
  DAILY 2  RUN     front page -> download -> index -> log   (run)
  DAILY 3  CRON    the line that runs it every day           (cron_line, last_log)
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

import sources

ROOT = Path(__file__).resolve().parent
LOG_FILE = ROOT / "data" / "daily.log"


# ---------------------------------------------------------------------------
# DAILY 1. WHICH kilder
# ---------------------------------------------------------------------------
def auto_kilder(all_sources: list[dict] | None = None) -> list[dict]:
    return [s for s in (all_sources or sources.load_sources()) if sources.usable(s) and s.get("auto")]


def set_auto(keys: set[str], path: Path = sources.SOURCES_FILE) -> None:
    """Mark exactly these kilder as auto in kilder.json."""
    all_sources = sources.load_sources(path)
    for s in all_sources:
        if sources.usable(s):
            s["auto"] = s["key"] in keys
        else:
            s.pop("auto", None)
    sources.save_sources(all_sources, path)


# ---------------------------------------------------------------------------
# DAILY 2. RUN
# ---------------------------------------------------------------------------
def run(client, kilder: list[dict], log=print) -> dict:
    """Returns {"new_meetings": n, "downloaded": n, "chunks": n}."""
    import build_index
    import collect

    meetings = collect.load_meetings()
    new = 0
    for s in kilder:
        r = client.get(s["url"].rstrip("/") + "/")
        if r is None or not r.ok:
            log(f"{s['key']}: forsiden kunne ikke hentes")
            continue
        found = collect.find_meetings(r.text, s["key"])
        added = collect.merge(meetings, found)
        new += added
        log(f"{s['key']}: forsiden viser {len(found)} møder, {added} nye")
    collect.save_meetings(meetings)

    keys = {s["key"] for s in kilder}
    wanted = {m.id for m in collect.missing_pdfs(meetings) if m.kommune in keys}
    downloaded = collect.download_pdfs(client, meetings, only=wanted, on_progress=log) if wanted else 0
    collect.save_meetings(meetings)

    con = build_index.connect()
    chunks = build_index.index_new_pdfs(con, on_progress=log)
    if chunks:
        try:
            build_index.add_vectors(con)
        except Exception:
            log("betydningssøgning sprunget over (Ollama/bge-m3 ikke tilgængelig)")
    return {"new_meetings": new, "downloaded": downloaded, "chunks": chunks}


def file_logger(path: Path = LOG_FILE):
    path.parent.mkdir(parents=True, exist_ok=True)

    def log(msg: str):
        line = f"{datetime.now():%Y-%m-%d %H:%M} {msg}"
        print(line)
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    return log


# ---------------------------------------------------------------------------
# DAILY 3. CRON
# ---------------------------------------------------------------------------
def cron_line(contact: str, hour: int = 7, minute: int = 13) -> str:
    """One line for `crontab -e`: run daily.py every day with this project's own Python."""
    python = ROOT / ".venv" / "bin" / "python"
    return (f'{minute} {hour} * * * cd "{ROOT}" && SPOERG_KONTAKT="{contact}" "{python}" daily.py '
            f'>> "{ROOT / "data" / "daily-cron.log"}" 2>&1')


def last_log(lines: int = 15, path: Path = LOG_FILE) -> list[str]:
    if not path.exists():
        return []
    return path.read_text("utf-8").splitlines()[-lines:]


def main() -> None:
    import collect
    kilder = auto_kilder()
    log = file_logger()
    if not kilder:
        log("ingen kilder er sat til automatisk hentning (vælg dem på siden 'Hent referater')")
        return
    contact = os.environ.get("SPOERG_KONTAKT", "").strip()
    if "@" not in contact:
        log("SPOERG_KONTAKT mangler: kører ikke")
        sys.exit(1)
    log(f"start: {', '.join(s['key'] for s in kilder)}")
    result = run(collect.PoliteClient(collect.user_agent(contact)), kilder, log)
    log(f"færdig: {result['new_meetings']} nye møder, {result['downloaded']} referater hentet, {result['chunks']} tekststykker indekseret")


if __name__ == "__main__":
    main()
