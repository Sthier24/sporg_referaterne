"""
page_collect.py  =  the "Hent referater" page: a guided way to collect minutes
=============================================================================
1. choose a kilde (kommune/region on FirstAgenda)
2. choose udvalg and how many years back
3. a checklist tells you which pages to save in the browser (the sites' /api is
   off-limits for programs, so the meeting lists behind the menus are saved by you)
4. buttons: find meetings in the saved pages -> download the referater -> update the index

Every download is done by collect.py's PoliteClient: robots.txt checked before
each request, 3 s pause, your contact address in every request.

Sections (same names in README.md):
  COLLECTPAGE 1  KILDE      choose kilde, contact address, status numbers
  COLLECTPAGE 2  UDVALG     committee list (from saved pages or the front page)
  COLLECTPAGE 3  CHECKLIST  what to save, and what is already saved
  COLLECTPAGE 4  ACTIONS    find meetings, download, index
"""
import os
from datetime import date

import streamlit as st

import build_index
import collect
import sources

st.title("Hent referater")
st.caption("Vælg kilde, udvalg og hvor langt tilbage. Siden fortæller, hvilke sider du skal gemme i browseren, "
           "og henter så referaterne for dig.")

# ---------------------------------------------------------------------------
# COLLECTPAGE 1. KILDE
# ---------------------------------------------------------------------------
all_sources = sources.load_sources()
usable = [s for s in all_sources if sources.usable(s)]
if not usable:
    st.warning("Ingen kilder med FirstAgenda og adresse. Se siden **Kilder**.")
    st.stop()

left, right = st.columns([2, 1])
with left:
    src = st.selectbox("Kilde", usable, format_func=lambda s: f"{s['navn']} · {s['url']}")
with right:
    contact = st.text_input("Din kontaktadresse", value=os.environ.get("SPOERG_KONTAKT", ""),
                            help="Sendes med hver forespørgsel, så kommunen kan se, hvem der henter, og kontakte dig.")
key, base = src["key"], src["url"].rstrip("/")
if src.get("noter"):
    st.caption(f"ℹ️ {src['noter']}")

meetings = collect.load_meetings()
mine = {i: m for i, m in meetings.items() if m.kommune == key}
c1, c2, c3 = st.columns(3)
c1.metric("Møder kendt", len(mine))
c2.metric("Referater hentet", sum(1 for m in mine.values() if m.pdf))
c3.metric("Mangler at blive hentet", len(collect.missing_pdfs(mine)))


def client():
    if "@" not in contact:
        st.error("Skriv din kontaktadresse (e-mail) først.")
        st.stop()
    return collect.PoliteClient(collect.user_agent(contact))


def log_box():
    box = st.empty()
    lines: list[str] = []

    def write(msg: str):
        lines.append(msg)
        box.code("\n".join(lines[-15:]))
    return write


# ---------------------------------------------------------------------------
# COLLECTPAGE 2. UDVALG
# ---------------------------------------------------------------------------
st.subheader("1. Vælg udvalg og år")
names = sources.udvalg_from_saved(key)
if not names:
    st.info("Jeg kender ikke udvalgene endnu. Hent forsiden én gang, så læser jeg menuen derfra "
            "(forsiden er tilladt; listerne bag menuen er ikke).")
if st.button("Hent forsiden (udvalgsliste og nyeste møder)", help=f"Læser {base}/ én gang"):
    r = client().get(base + "/")
    if r is None or not r.ok:
        st.error("Forsiden kunne ikke hentes, eller robots.txt tillader det ikke.")
    else:
        (sources.SAVED_DIR / key).mkdir(parents=True, exist_ok=True)
        (sources.SAVED_DIR / key / "_forside.html").write_text(r.text, "utf-8")
        new = collect.find_meetings(r.text, key)
        changed = collect.merge(meetings, new)
        collect.save_meetings(meetings)
        st.success(f"Forsiden læst: {len(sources.find_udvalg(r.text))} udvalg, {len(new)} møder ({changed} nye).")
        st.rerun()

this_year = date.today().year
col_u, col_y = st.columns([2, 1])
with col_u:
    chosen = st.multiselect("Udvalg", names, placeholder="Vælg et eller flere udvalg",
                            help="Udvalg fra tidligere valgperioder hedder fx 'Byrådet (2022-2025)'.")
with col_y:
    back = st.slider("År tilbage", 0, 8, 0, help="0 = kun i år")
years = list(range(this_year - back, this_year + 1))
st.caption(f"År: {', '.join(map(str, sorted(years, reverse=True)))}")

# ---------------------------------------------------------------------------
# COLLECTPAGE 3. CHECKLIST
# ---------------------------------------------------------------------------
st.subheader("2. Gem siderne i browseren")
tasks = sources.checklist(key, chosen, years) if chosen else []
if tasks:
    done = sum(t.done for t in tasks)
    st.progress(done / len(tasks), text=f"{done} af {len(tasks)} sider gemt")
    st.dataframe([{"Udvalg": t.udvalg, "År": t.year, "Filnavn": t.path.name,
                   "Status": f"✅ {t.meetings} møder" if t.done else ("⚠️ 0 møder: gem igen" if t.meetings == 0 else "⬜ mangler")}
                  for t in tasks], hide_index=True, use_container_width=True)
    st.markdown("**Vejledning** (kan kopieres):")
    st.code(sources.instructions(base, tasks), language=None)
    st.caption(f"Tip: åbn mappen i Finder med `open \"{sources.SAVED_DIR / key}\"` i Terminal. Opdater denne side, når du har gemt.")
else:
    st.caption("Vælg mindst ét udvalg.")

# ---------------------------------------------------------------------------
# COLLECTPAGE 4. ACTIONS
# ---------------------------------------------------------------------------
st.subheader("3. Hent og gør søgbart")
a1, a2, a3 = st.columns(3)

if a1.button("Find møder i gemte sider", use_container_width=True):
    found = 0
    for f in sorted((sources.SAVED_DIR / key).glob("*.html")):
        new = collect.find_meetings(f.read_text("utf-8", errors="replace"), key)
        found += collect.merge(meetings, new)
    collect.save_meetings(meetings)
    st.success(f"{found} nye møder fundet. Der mangler nu {len(collect.missing_pdfs({i: m for i, m in meetings.items() if m.kommune == key}))} referater.")

wanted = {m.id for m in collect.missing_pdfs(mine) if int(m.date[:4]) in years}
if a2.button(f"Hent referater ({len(wanted)} fra de valgte år)", use_container_width=True, disabled=not wanted,
             help="3 sekunders pause mellem hvert referat"):
    write = log_box()
    with st.spinner(f"Henter {len(wanted)} referater …"):
        n = collect.download_pdfs(client(), meetings, only=wanted, on_progress=write)
    collect.save_meetings(meetings)
    st.success(f"{n} referater hentet. Tryk 'Opdater søgeindeks'.")

if a3.button("Opdater søgeindeks", use_container_width=True):
    write = log_box()
    con = build_index.connect()
    with st.spinner("Læser referaterne …"):
        n = build_index.index_new_pdfs(con, on_progress=write)
    st.success(f"{n} nye tekststykker i indekset.")
    try:
        with st.spinner("Laver vektorer til betydningssøgning (kræver bge-m3 i Ollama) …"):
            build_index.add_vectors(con)
    except Exception:
        st.caption("Betydningssøgning er sprunget over (Ollama eller bge-m3 mangler). Nøgleordssøgning virker.")
