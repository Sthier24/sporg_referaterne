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
  COLLECTPAGE 3  LISTS      three ways to get meeting lists (import, bookmarklet, checklist) + status
  COLLECTPAGE 4  ACTIONS    find meetings, download, index
  COLLECTPAGE 5  DAILY      fetch new meetings automatically every day
"""
import os
from datetime import date
from pathlib import Path

import streamlit as st

import build_index
import collect
import daily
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
# COLLECTPAGE 3. GET THE MEETING LISTS: three ways, pick the one you like
#   A  save pages in the browser (any name) -> import from Overførsler or drag in
#   B  bookmarklet: one click on the list copies its links -> paste here
#   C  the checklist with exact file names (the original way)
#   The checklist status below counts all three.
# ---------------------------------------------------------------------------
st.subheader("2. Hent mødelisterne fra browseren")
st.caption("Listerne bag menuerne må programmer ikke hente (/api), så du klikker dem frem i browseren. "
           "Vælg den måde, du synes er lettest:")


def store(text: str, label: str) -> None:
    """Import one page/list, add its meetings, report."""
    try:
        k, path, found = sources.import_page(text)
    except ValueError as e:
        st.warning(f"{label}: {e}")
        return
    changed = collect.merge(meetings, found)
    collect.save_meetings(meetings)
    years_found = sorted({m.date[:4] for m in found})
    st.success(f"{label}: {sources.display_name(k)} · {len(found)} møder ({', '.join(years_found)}), {changed} nye → {path.name}")


tab_a, tab_b, tab_c = st.tabs(["A. Gem og importér", "B. Bogmærke (ét klik)", "C. Tjekliste med filnavne"])

with tab_a:
    st.markdown("1. Vælg udvalg og år på kommunens side, og tryk Søg.\n"
                "2. Tryk **Cmd + S** og gem i **Overførsler** (Chrome: 'Webside, komplet'). Navnet er ligegyldigt.\n"
                "3. Gentag for de udvalg og år, du vil have, og tryk så på knappen herunder.")
    downloads = Path.home() / "Downloads"
    if st.button("Importér fra Overførsler", use_container_width=True):
        try:
            pages = sources.find_saved_pages(downloads)
        except PermissionError:
            st.error("Appen må ikke læse Overførsler. Tillad det i Systemindstillinger → Anonymitet og sikkerhed "
                     "→ Filer og mapper → Terminal, eller brug feltet herunder.")
            pages = []
        if not pages:
            st.info("Ingen gemte FirstAgenda-sider i Overførsler.")
        for f in pages:
            store(f.read_text("utf-8", errors="replace"), f.name)
        if pages:
            st.caption("Siderne er kopieret ind i projektet. Du kan slette dem fra Overførsler.")
    uploads = st.file_uploader("… eller træk gemte sider herind", type=["html", "htm"], accept_multiple_files=True)
    if uploads and st.button(f"Importér {len(uploads)} filer", use_container_width=True):
        for u in uploads:
            store(u.getvalue().decode("utf-8", errors="replace"), u.name)

with tab_b:
    st.markdown("**Opsæt én gang:** lav et nyt bogmærke i browseren, kald det *Kopiér møder*, og indsæt "
                "teksten herunder som adresse (URL).")
    st.code(sources.BOOKMARKLET, language=None)
    st.markdown("**Brug:** vælg udvalg og år på kommunens side, tryk Søg, klik på bogmærket, og indsæt her (Cmd + V).")
    st.caption("Bogmærket læser kun de links, der allerede står på din skærm. Det sender intet til kommunen. "
               "Virker det ikke i din browser, så brug A.")
    pasted = st.text_area("Indsæt mødelisten", height=120, placeholder="Spørg referaterne: mødeliste fra …")
    if st.button("Gem mødelisten", use_container_width=True, disabled=not pasted.strip()):
        store(pasted, "Indsat liste")

with tab_c:
    st.markdown("Gem hver side med præcis det filnavn, tjeklisten viser, i projektets mappe:")
    tasks_c = sources.checklist(key, chosen, years) if chosen else []
    if tasks_c:
        st.code(sources.instructions(base, tasks_c), language=None)
        st.caption(f"Mappen åbnes i Finder med `open \"{sources.SAVED_DIR / key}\"` i Terminal.")
    else:
        st.caption("Vælg udvalg ovenfor for at få en tjekliste.")

st.markdown("**Status for de valgte udvalg og år** (tæller alle tre måder):")
tasks = sources.checklist(key, chosen, years) if chosen else []
if tasks:
    done = sum(t.done for t in tasks)
    st.progress(done / len(tasks), text=f"{done} af {len(tasks)} lister hentet")
    st.dataframe([{"Udvalg": t.udvalg, "År": t.year, "Side": t.path.name if t.meetings >= 0 else "",
                   "Status": f"✅ {t.meetings} møder" if t.done else ("⚠️ 0 møder: hent igen" if t.meetings == 0 else "⬜ mangler")}
                  for t in tasks], hide_index=True, use_container_width=True)
else:
    st.caption("Vælg mindst ét udvalg for at se status.")

# ---------------------------------------------------------------------------
# COLLECTPAGE 4. ACTIONS
# ---------------------------------------------------------------------------
st.subheader("3. Hent referaterne og gør dem søgbare")
a1, a2, a3 = st.columns(3)

if a1.button("Find møder i gemte sider", use_container_width=True):
    found = 0
    for f in sorted((sources.SAVED_DIR / key).glob("*.html")):
        new = collect.find_meetings(f.read_text("utf-8", errors="replace"), key)
        found += collect.merge(meetings, new)
    collect.save_meetings(meetings)
    st.success(f"{found} nye møder fundet. Der mangler nu {len(collect.missing_pdfs({i: m for i, m in meetings.items() if m.kommune == key}))} referater.")

missing_all = {m.id for m in collect.missing_pdfs(mine)}
wanted = {m.id for m in collect.missing_pdfs(mine) if int(m.date[:4]) in years}
with a2:
    get_years = st.button(f"Hent referater fra de valgte år ({len(wanted)})", use_container_width=True,
                          disabled=not wanted, help="3 sekunders pause mellem hvert referat")
    get_all = st.button(f"Hent alle manglende ({len(missing_all)})", use_container_width=True,
                        disabled=not missing_all, help="Alle kendte møder for kilden, uanset år")
if get_years or get_all:
    ids = missing_all if get_all else wanted
    write = log_box()
    with st.spinner(f"Henter {len(ids)} referater (cirka {len(ids) * 3 // 60 + 1} min) …"):
        n = collect.download_pdfs(client(), meetings, only=ids, on_progress=write)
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

# ---------------------------------------------------------------------------
# COLLECTPAGE 5. DAILY: new meetings by themselves, from the front pages
# ---------------------------------------------------------------------------
st.subheader("4. Automatisk hver dag")
st.caption("Forsiderne viser altid årets byrådsmøder og de seneste udvalgsmøder. Læser programmet dem hver dag, "
           "kommer alle nye møder med af sig selv. Ældre møder kræver stadig punkt 2.")
current_auto = {s_["key"] for s_ in daily.auto_kilder(all_sources)}
auto = st.multiselect("Kilder, der hentes automatisk", usable, default=[s_ for s_ in usable if s_["key"] in current_auto],
                      format_func=lambda s_: s_["navn"])
if {s_["key"] for s_ in auto} != current_auto and st.button("Gem valget"):
    daily.set_auto({s_["key"] for s_ in auto})
    st.success("Gemt i kilder.json.")
    st.rerun()

d1, d2 = st.columns(2)
if d1.button("Kør nu (test)", use_container_width=True, disabled=not current_auto):
    write = log_box()
    with st.spinner("Kører den daglige hentning …"):
        result = daily.run(client(), daily.auto_kilder(), log=lambda m: (write(m), daily.file_logger()(m)))
    st.success(f"{result['new_meetings']} nye møder, {result['downloaded']} referater hentet, "
               f"{result['chunks']} tekststykker i indekset.")
with d2.popover("Sæt det til at køre hver dag", use_container_width=True):
    st.markdown("Åbn **Terminal**, skriv `crontab -e`, tryk **i**, indsæt linjen, tryk **Esc**, skriv `:wq` og **Enter**. "
                "Den kører kl. 7.13 hver morgen, når Mac'en er tændt.")
    st.code(daily.cron_line(contact or "din@mail.dk"), language=None)
    st.caption("Fjern det igen med `crontab -e` og slet linjen. macOS spørger måske første gang, om Terminal "
               "må køre programmer i baggrunden.")
log_lines = daily.last_log()
if log_lines:
    with st.expander("Seneste automatiske kørsler"):
        st.code("\n".join(log_lines), language=None)
