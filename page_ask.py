"""
page_ask.py  =  the "Spørg" page: ask a question, get an answer with sources.
(Opened from app.py.)

Sections (same names in README.md):
  ASKPAGE 1  SETUP     open the index, find local models
  ASKPAGE 2  SIDEBAR   model, kilder, udvalg, period, number of sources
                       (the Overblik page can fill in question, kilde and udvalg: 'prefill')
  ASKPAGE 3  ASK       question -> answer (or search only) -> sources
"""
from datetime import date

import requests
import streamlit as st

import ask
from build_index import INDEX_FILE, connect
from collect import display_name

# ---------------------------------------------------------------------------
# ASKPAGE 1. SETUP
# ---------------------------------------------------------------------------
if not INDEX_FILE.exists():
    st.title("Spørg referaterne")
    st.info("Der er ingen referater endnu. Gå til siden **Hent referater**.")
    st.stop()

con = connect()
stats = con.execute("SELECT count(DISTINCT meeting_id) AS meetings, count(DISTINCT kommune || item_no || meeting_id) AS items,"
                    " min(date) AS first, max(date) AS last FROM chunks").fetchone()
kommuner_in_index = [r[0] for r in con.execute("SELECT DISTINCT kommune FROM chunks ORDER BY kommune")]
udvalg_by_kommune: dict[str, list[str]] = {}
for g in ask.udvalg_list(con):
    udvalg_by_kommune.setdefault(g["kommune"], []).append(g["udvalg"])

# Coming from "Spørg" on the Overblik page: fill in the widgets before they are drawn
if "prefill" in st.session_state:
    p = st.session_state.pop("prefill")
    st.session_state["ask_kommuner"] = p["kommuner"]
    st.session_state["ask_udvalg"] = p["udvalg"]
    st.session_state["ask_question"] = p["question"]
st.session_state.setdefault("ask_kommuner", kommuner_in_index)
st.session_state.setdefault("ask_udvalg", [])
st.session_state["ask_kommuner"] = [k_ for k_ in st.session_state["ask_kommuner"] if k_ in kommuner_in_index]

try:
    models = ask.local_models()
except requests.RequestException:
    models = []

# ---------------------------------------------------------------------------
# ASKPAGE 2. SIDEBAR
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Indstillinger")
    if models:
        model = st.selectbox("Sprogmodel (lokal, Ollama)", models)
    else:
        model = None
        st.warning("Ollama kører ikke, eller der er ingen model. Appen kan kun søge.\n\n"
                   "Start Ollama og hent en model, fx `ollama pull gemma3:4b`.")
    kommuner = st.multiselect("Kommuner og regioner", kommuner_in_index, key="ask_kommuner",
                              format_func=display_name)
    udvalg_options = [u for k_ in (kommuner or kommuner_in_index) for u in udvalg_by_kommune.get(k_, [])]
    st.session_state["ask_udvalg"] = [u for u in st.session_state["ask_udvalg"] if u in udvalg_options]
    udvalg = st.multiselect("Udvalg", udvalg_options, key="ask_udvalg", placeholder="Alle udvalg",
                            help="Tomt = alle udvalg. Se på siden **Overblik**, hvad hvert udvalg behandler.")
    since = st.date_input("Fra dato", value=date.fromisoformat(stats["first"]) if stats["first"] else None)
    k = st.slider("Antal kilder til modellen", 3, 12, 8,
                  help="Flere kilder giver bredere svar, men et langsommere svar og mere at læse.")
    st.caption(f"Indekset: {stats['meetings']} møder, {stats['items']} punkter, "
               f"{stats['first']} – {stats['last']}.")

# ---------------------------------------------------------------------------
# ASKPAGE 3. ASK
# ---------------------------------------------------------------------------
st.title("Spørg referaterne")
st.caption("Svar fra referater fra byråd, regionsråd og udvalg i " + ", ".join(display_name(k_) for k_ in kommuner_in_index)
           + ". Hvert svar henviser til det referat og punkt, det bygger på.")

question = st.text_input("Dit spørgsmål", key="ask_question",
                         placeholder="Hvad har byrådet besluttet om den østlige omfartsvej?")
if udvalg:
    st.caption("Søger kun i: " + ", ".join(udvalg))
search_only = st.toggle("Kun søgning (uden sprogmodel)", value=model is None, disabled=model is None)

if question:
    since_iso = since.isoformat() if since else None
    if search_only or model is None:
        hits = ask.search(con, question, k, kommuner or None, since_iso, udvalg=udvalg or None)
        result = ask.Answer("", hits)
    else:
        with st.spinner(f"{model} læser {k} kilder og skriver et svar … (det kan tage et minut)"):
            try:
                result = ask.answer(con, question, model, k, kommuner or None, since_iso, udvalg=udvalg or None)
            except requests.RequestException as e:
                st.error(f"Kunne ikke tale med Ollama: {e}")
                st.stop()
        st.subheader("Svar")
        st.markdown(result.text)
        if result.warning:
            st.warning(result.warning)

    st.subheader("Kilder")
    if not result.sources:
        st.write("Ingen referater matcher spørgsmålet.")
    for i, h in enumerate(result.sources, start=1):
        used = "✅ brugt i svaret · " if i in result.cited else ""
        with st.expander(f"[{i}] {used}{h.label()}", expanded=(i in result.cited)):
            if h.url:
                st.link_button("Åbn referatet på siden", h.url)
            st.text(h.text)

st.divider()
st.caption("Kun offentlige referater. Alt kører på din egen computer; intet sendes til et AI-firma. "
           "Tjek altid svaret i kilden, før du bruger det.")
