"""
app.py  =  Spørg referaterne: the app. Start with:   streamlit run app.py
==========================================================================
Four pages (each its own file):
  page_ask.py       Spørg            ask a question, answer with sources
  page_overview.py  Overblik         what does each udvalg deal with? meetings, items, topics
  page_collect.py   Hent referater   choose kilde, udvalg and years; checklist; download; index
  page_sources.py   Kilder           which kommuner/regioner use FirstAgenda; check new ones
"""
import streamlit as st

st.set_page_config(page_title="Spørg referaterne", page_icon="🏛️", layout="wide")
st.navigation([
    st.Page("page_ask.py", title="Spørg", icon="💬", default=True),
    st.Page("page_overview.py", title="Overblik", icon="📚"),
    st.Page("page_collect.py", title="Hent referater", icon="📥"),
    st.Page("page_sources.py", title="Kilder", icon="🗺️"),
]).run()
