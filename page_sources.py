"""
page_sources.py  =  the "Kilder" page: which kommuner and regioner use FirstAgenda
=================================================================================
An overview of kilder.json with numbers from your own data, a button to check
unknown kommuner (your program tries the usual FirstAgenda addresses, respecting
robots.txt), and a form to add a kilde by hand.

Sections (same names in README.md):
  SOURCESPAGE 1  OVERVIEW  table of all kilder with status and numbers
  SOURCESPAGE 2  PROBE     check unknown kilder
  SOURCESPAGE 3  ADD       add or edit a kilde
"""
import os
import sqlite3

import streamlit as st

import collect
import sources
from build_index import INDEX_FILE

st.title("Kilder")
st.caption("Kommuner og regioner, og om de bruger FirstAgenda, som værktøjet kan hente fra.")

all_sources = sources.load_sources()
meetings = collect.load_meetings().values()
indexed = {}
if INDEX_FILE.exists():
    with sqlite3.connect(INDEX_FILE) as con:
        indexed = dict(con.execute("SELECT kommune, count(DISTINCT meeting_id) FROM chunks GROUP BY kommune").fetchall())

# ---------------------------------------------------------------------------
# SOURCESPAGE 1. OVERVIEW
# ---------------------------------------------------------------------------
STATUS_ICON = {"i brug": "🟢", "FirstAgenda fundet": "🟢", "FirstAgenda set i søgeresultater": "🟡",
               "ukendt": "⚪", "ikke understøttet": "🔴"}
rows = []
for s in all_sources:
    mine = [m for m in meetings if m.kommune == s["key"]]
    rows.append({
        "": STATUS_ICON.get(s["status"], "🟠"),
        "Navn": s["navn"], "Type": s["type"], "Område": s.get("omraade", ""),
        "System": s["system"], "Status": s["status"], "Adresse": s["url"],
        "Møder kendt": len(mine), "Hentet": sum(1 for m in mine if m.pdf), "I søgningen": indexed.get(s["key"], 0),
        "Tjekket": s.get("sidst_tjekket", ""), "Noter": s.get("noter", ""),
    })
only = st.segmented_control("Vis", ["Alle", "Kan bruges", "Ukendte"], default="Alle")
if only == "Kan bruges":
    rows = [r for r, s in zip(rows, all_sources) if sources.usable(s)]
elif only == "Ukendte":
    rows = [r for r, s in zip(rows, all_sources) if s["status"] == "ukendt" or s["status"].startswith("ikke fundet")]
st.dataframe(rows, hide_index=True, use_container_width=True,
             column_config={"Adresse": st.column_config.LinkColumn("Adresse")})
st.caption("🟢 bekræftet · 🟡 set i søgeresultater, ikke tjekket af dig · ⚪ ukendt · 🔴 ikke understøttet · 🟠 se status")

# ---------------------------------------------------------------------------
# SOURCESPAGE 2. PROBE
# ---------------------------------------------------------------------------
st.subheader("Tjek ukendte kilder")
st.caption("Dit program prøver de almindelige FirstAgenda-adresser (dagsordener.<domæne>, dagsorden.<domæne> …). "
           "Det læser robots.txt først og venter 3 sekunder mellem forespørgslerne.")
unknown = [s for s in all_sources if not sources.usable(s) and s["status"] != "ikke understøttet"]
pick = st.multiselect("Kilder at tjekke", unknown, default=[], format_func=lambda s: s["navn"])
contact = st.text_input("Din kontaktadresse", value=os.environ.get("SPOERG_KONTAKT", ""))
if st.button(f"Tjek {len(pick)} kilder", disabled=not pick):
    if "@" not in contact:
        st.error("Skriv din kontaktadresse (e-mail) først.")
        st.stop()
    client = collect.PoliteClient(collect.user_agent(contact))
    by_key = {s["key"]: s for s in all_sources}
    with st.status("Tjekker …", expanded=True) as box:
        for s in pick:
            result = sources.probe(client, s)
            by_key[s["key"]] = result
            st.write(f"{result['navn']}: {result['status']}" + (f" ({result['url']})" if result["url"] else ""))
        box.update(label="Færdig", state="complete")
    sources.save_sources(list(by_key.values()))
    st.info("Gemt i kilder.json. Genstart appen (eller tryk R), så nye kilder kan vælges under 'Hent referater'.")

# ---------------------------------------------------------------------------
# SOURCESPAGE 3. ADD
# ---------------------------------------------------------------------------
with st.expander("Tilføj eller ret en kilde i hånden"):
    st.caption("Fx hvis en kommune bruger FirstAgenda på en anden adresse. Tjek robots.txt i browseren først.")
    with st.form("add"):
        navn = st.text_input("Navn", placeholder="Skive Kommune")
        url = st.text_input("Adresse", placeholder="https://dagsordener.skive.dk")
        typ = st.selectbox("Type", ["kommune", "region"])
        omraade = st.text_input("Område", value="Midtjylland")
        noter = st.text_input("Noter")
        if st.form_submit_button("Gem kilde") and navn and url.startswith("https://"):
            key = sources.slug(navn.replace(" Kommune", "").replace("Region ", "region "))
            by_key = {s["key"]: s for s in all_sources}
            by_key[key] = dict(by_key.get(key, {}), key=key, navn=navn, type=typ, omraade=omraade, system="FirstAgenda",
                               url=url.rstrip("/"), status="tilføjet i hånden", sidst_tjekket="", noter=noter)
            sources.save_sources(list(by_key.values()))
            st.success(f"Gemt som '{key}'. Genstart appen for at bruge den.")
