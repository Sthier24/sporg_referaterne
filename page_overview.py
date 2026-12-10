"""
page_overview.py  =  the "Overblik" page: what does an udvalg actually deal with?
(Opened from app.py.)

You can only ask good questions if you know what is on the agenda. This page
shows it, read from the index you already have (nothing is fetched):

Sections (same names in README.md):
  OVERVIEWPAGE 1  CHOOSE   kilde and udvalg, with counts
  OVERVIEWPAGE 2  TOPICS   words that come back in the item titles (click one to filter)
  OVERVIEWPAGE 3  ITEMS    meetings, newest first, with their items; "Spørg om dette"
"""
import streamlit as st

import ask
from build_index import INDEX_FILE, connect
from collect import display_name

st.title("Overblik")
st.caption("Se, hvad et udvalg faktisk behandler, før du spørger. Alt læses fra de referater, du har hentet.")

if not INDEX_FILE.exists():
    st.info("Der er ingen referater endnu. Gå til siden **Hent referater**.")
    st.stop()

con = connect()
groups = ask.udvalg_list(con)
if not groups:
    st.info("Søgeindekset er tomt. Tryk **Opdater søgeindeks** på siden **Hent referater**.")
    st.stop()

# ---------------------------------------------------------------------------
# OVERVIEWPAGE 1. CHOOSE
# ---------------------------------------------------------------------------
kommuner = sorted({g["kommune"] for g in groups})
c1, c2 = st.columns(2)
kommune = c1.selectbox("Kommune eller region", kommuner, format_func=display_name, key="ov_kommune")
mine = {g["udvalg"]: g for g in groups if g["kommune"] == kommune}
udvalg = c2.selectbox("Udvalg", list(mine), key=f"ov_udvalg_{kommune}",
                      format_func=lambda u: f"{u}  ({mine[u]['meetings']} møder)")
group = mine[udvalg]


def dk(d: str) -> str:
    return f"{d[8:10]}.{d[5:7]}.{d[:4]}"


m1, m2, m3 = st.columns(3)
m1.metric("Møder", group["meetings"])
m2.metric("Punkter", group["items"])
m3.metric("Periode", f"{group['first'][:4]}–{group['last'][:4]}")

# ---------------------------------------------------------------------------
# OVERVIEWPAGE 2. TOPICS
# ---------------------------------------------------------------------------
all_meetings = ask.items_overview(con, kommune, udvalg, hide_routine=False)
titles = [i.title for m in all_meetings for i in m.items]
topics = ask.recurring_topics(titles, udvalg)

st.subheader("Emner der går igen")
chosen = None
if topics:
    labels = {f"{w} ({n})": w for w, n in topics}
    picked = st.pills("Klik på et emne for kun at se de punkter", list(labels), key=f"ov_topic_{kommune}_{udvalg}")
    chosen = labels.get(picked) if picked else None
else:
    st.caption("Der er for få punkter til at se, hvad der går igen. Hent flere referater.")

# ---------------------------------------------------------------------------
# OVERVIEWPAGE 3. ITEMS
# ---------------------------------------------------------------------------
st.subheader("Møder og punkter")
f1, f2 = st.columns([3, 2])
text = f1.text_input("Søg i punkternes titler", value=chosen or "", key=f"ov_text_{chosen}",
                     placeholder="fx praksisplan, træning, økonomi")
hide = f2.toggle("Skjul faste punkter", value=True,
                 help="Mødedeltagere, gensidig orientering, evt., mødedatoer og lignende.")

meetings = ask.items_overview(con, kommune, udvalg, contains=text, hide_routine=hide)
n_items = sum(len(m.items) for m in meetings)
if text:
    st.caption(f"{n_items} punkter på {len(meetings)} møder har „{text}“ i titlen.")
st.caption("✅ = punktet har en beslutningstekst (også når det blot er „taget til efterretning“) · 🔒 = lukket punkt")

if not meetings:
    st.write("Ingen punkter matcher.")


def ask_about(question: str) -> None:
    """Fill in the Spørg page (question, kilde, udvalg) and go there. page_ask.py reads 'prefill'."""
    st.session_state["prefill"] = {"question": question, "kommuner": [kommune], "udvalg": [udvalg]}
    st.switch_page("page_ask.py")


if st.button(f"Spørg om hele {udvalg}", icon="💬"):
    ask_about("")

for n, m in enumerate(meetings):
    with st.expander(f"{dk(m.date)} · {len(m.items)} punkter", expanded=bool(text) or n < 2):
        for it in m.items:
            marks = (" ✅" if it.has_decision else "") + (" 🔒" if it.closed else "")
            a, b, c = st.columns([6, 1, 1])
            a.markdown(f"**{it.number}.** {it.title}{marks}")
            if it.url:
                b.link_button("Åbn", it.url, help="Åbn referatet på kommunens/regionens side, på punktets side")
            if c.button("Spørg", key=f"ask_{m.meeting_id}_{it.number}", help="Spørg om dette punkt"):
                ask_about(ask.question_for(it.title))

st.divider()
st.caption("Titlerne kommer fra referaterne. Brug knappen „Spørg“ for at få et svar med kilder, "
           "eller „Åbn“ for at læse punktet selv.")
