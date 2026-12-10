# Spørg referaterne (Ask the minutes)

<img width="1419" height="807" alt="Skærmbillede 2026-12-10 kl  12 49 58" src="https://github.com/user-attachments/assets/9f98f9f4-d06d-46b0-b151-08694320e595" />

*Dansk: [KOM-I-GANG.md](KOM-I-GANG.md)*

Ask questions about decisions made by Danish city councils, regional councils and their committees, and get answers that cite the exact minutes (referat), meeting and agenda item they come from. It works with any kommune or region publishing on **FirstAgenda**; in use for Viborg Kommune and Region Midtjylland (incl. the regional committee for physiotherapy). Everything runs on your own computer, including the language model.

```
 kilder.json + sources.py      collect.py           read_pdf.py + build_index.py      ask.py
 which kommuner/regioner   →   find meetings,   →   PDF → items → sections →      →   hybrid search, final decision,
 use FirstAgenda               download PDFs        chunks → SQLite FTS5 (+vectors)    local LLM, citation check
                               (robots.txt-aware)
                         app.py: pages Spørg · Overblik · Hent referater · Kilder (Streamlit)
```

## Why it's built this way

| Decision | Reason |
|---|---|
| **Respect robots.txt before every request; never `/api`** | The sites ban AI crawlers entirely and `/api` for everyone. The collector identifies itself honestly with the user's contact address and pauses 3 s between requests. |
| **Meeting lists saved by the user, guided by the app** | The lists behind the committee menus come from `/api`. So the user brings them from the browser, one of three ways the "Hent referater" page supports: save the page and import it (the kilde is detected from the links), a bookmarklet that copies the links on screen, or a checklist with exact file names. After that, new meetings come from the front page automatically. |
| **Local model (Ollama), not a cloud AI** | The kommuner clearly don't want AI companies harvesting their pages, and minutes contain names of citizens. |
| **Final decision always included and marked** | A byråd referat also contains a case's earlier committee steps. A small model mistook a committee's recommendation for the council's decision until this was added. |
| **Citations checked** | Missing or invented citations give a visible warning. |
| **Hybrid search** (FTS5 + embeddings, reciprocal rank fusion) | Keywords nail names and case numbers; embeddings catch paraphrases. |
| **Sources in `kilder.json`** | New kommuner/regioner are added without code changes, also from the app. |

## Run it

```bash
pip install -r requirements.txt
ollama pull gemma3:4b && ollama pull bge-m3     # https://ollama.com
streamlit run app.py                             # pages: Spørg, Overblik, Hent referater, Kilder
python -m pytest                                 # 92 tests
python eval.py --skabelon region-midtjylland     # then write questions in data/eval.json
python eval.py --uden-vektorer                   # how often does search find the right item?
```

On a Mac you can also double-click **`Start Spørg referaterne.command`** (first time: right-click → Open; after a download from GitHub run `chmod +x "Start Spørg referaterne.command"` once). It starts Ollama if needed and then the app.

## Why it asks for your e-mail address

Every request the tool sends carries a short identification, the *User-Agent*:

`SpoergReferaterne/0.1 (privat laeringsprojekt; kontakt: you@example.com)`

- **Transparency.** The kommuner and regioner block anonymous AI crawlers. A program that says who runs it and why is easy to tell apart in their server logs.
- **Contact instead of blocking.** If the tool fetches too much, or a kommune doesn't want it, they can write to you instead of blocking your internet address.
- **Common practice.** Many public data services ask automated clients to include contact details this way; Wikipedia and OpenStreetMap are well-known examples.

What to know: the address ends up in the server logs of the kilder you fetch from, and nowhere else. No law requires it and the code would work without it, but the tool refuses to fetch without one, on purpose. Use an address you are comfortable sharing; your own is fine. Set it in the app, or with `export SPOERG_KONTAKT="you@example.com"` in Terminal.

## The code, section by section

**sources.py + kilder.json**: the registry.

- **SOURCES 1 REGISTRY** (`load_sources`, `save_sources`, `usable`, `urls`, `display_name`): 24 kilder with system, address, status. `collect.KOMMUNER` is `urls()`: every FirstAgenda kilde with an address.
- **SOURCES 2 PROBE** (`candidate_urls`, `probe`): tries `dagsordener.<domain>`, `dagsorden.<domain>` and `dagsordener-referater.<domain>` through the polite client and looks for FirstAgenda in the page. Reports "found", "robots.txt refuses" or "not found".
- **SOURCES 3 UDVALG** (`find_udvalg`, `udvalg_from_saved`): committee names from the menu on any FirstAgenda page (menu items carrying a committee id; group headers are skipped).
- **SOURCES 4 CHECKLIST** (`slug`, `same_udvalg`, `checklist`, `instructions`): one task per committee and year. A task is done when *any* saved page in `gemt/<kilde>/` holds meetings of that committee in that year, whatever the file is called.
- **SOURCES 5 IMPORT** (`detect_kilde`, `suggested_name`, `import_page`, `find_saved_pages`): a saved page or pasted list is assigned to its kilde by the host in its meeting links (`dagsorden.rm.dk` → Region Midtjylland) and stored as `gemt/<kilde>/<udvalg>-<years>.html`.
- **SOURCES 6 BOOKMARK** (`BOOKMARKLET`): a one-line JavaScript bookmark. Clicked on a meeting list, it copies the meeting links already on screen (no extra requests to the site); falls back to a copy dialog if the clipboard is unavailable.

**read_pdf.py**: one referat PDF → meeting, items, sections.

- **READ 1 TEXT**: pypdf page by page. Bold text is drawn 4× on top of itself; `FAUX_BOLD` collapses it.
- **READ 2 HEADER**: "REFERAT <udvalg> d. DD-MM-YYYY", even when the date wraps.
- **READ 3 CONTENTS**: "Title ...... 12", or a cut-off title without dots.
- **READ 4 ITEMS**: page ranges from the contents; "Punkt N: title" (joined across line wraps), case number, closed items.
- **READ 5 SECTIONS**: RESUME, INDSTILLING, "BESLUTNING I <UDVALG> DEN <date>" (kommuner) or bare "BESLUTNING" (Region Midtjylland), Sagsfremstilling …, each with its start page.
- **READ 6 PRIVACY** (`redact`): CPR numbers, e-mails, phone numbers. The phone rule is strict so year columns ("2026 2027") survive.

**collect.py**: meetings and PDFs.

- **COLLECT 1 SITES**: `KOMMUNER` from `kilder.json`; PDF and meeting URLs.
- **COLLECT 2 POLITE** (`PoliteClient`, `user_agent`): `urllib.robotparser` before every request, honest user agent with contact address, pause.
- **COLLECT 3 MEETINGS** (`find_meetings`, `merge`): meeting links in HTML; a Dagsorden later published as Referat is upgraded.
- **COLLECT 4 DOWNLOAD** (`missing_pdfs`, `download_pdfs`): referater only, optionally limited to chosen meetings, with a progress callback (used by the app).
- **COLLECT 5 IMPORT** (`import_pdf`): a hand-downloaded PDF is matched to its meeting by header.

**daily.py**: new meetings automatically.

- **DAILY 1 WHICH** (`auto_kilder`, `set_auto`): kilder marked `"auto": true` in `kilder.json`.
- **DAILY 2 RUN** (`run`, `file_logger`): front page → merge meetings → download new referater → index → `data/daily.log`. Front pages only, never `/api`, so running daily catches every new meeting from now on; history still comes from saved pages.
- **DAILY 3 CRON** (`cron_line`, `last_log`): the exact `crontab` line (project's own Python, contact address), shown in the app.

**build_index.py**: `data/index.db`.

- **INDEX 1 TABLES**: `chunks` (kommune, udvalg, date, item, section, page, URL, text, vector) + FTS5 (`unicode61 remove_diacritics 0` keeps æøå).
- **INDEX 2 CHUNKS**: about 1,200 characters, paragraphs kept together.
- **INDEX 3 ADD** (`add_pdf`, `index_new_pdfs`): idempotent by the PDF's SHA-1; `--rebuild` starts over (needed after parser fixes).
- **INDEX 4 VECTORS** (`add_vectors`): optional `bge-m3` embeddings via Ollama.

**ask.py**: search and answer.

- **ASK 1 SEARCH** (`query_words`, `stem`, `keyword_search`, `search`): FTS5 with prefix matching + cosine similarity, fused with Σ 1/(60 + rank); decisions get a small boost. Keyword search runs twice, for chunks with **all** the question's words and for chunks with **any** of them, and combines the two rankings the same way. Chunks with all the words rise to the top, so one common word no longer pulls in unrelated items, while a strong match on one rare word still gets a place. Question words a referat rarely uses ("besluttet", "udvalget", "forhold") are skipped, and common Danish endings are cut (`økonomien` → `økonomi*`, `kontrolstatistikken` → `kontrolstatistik*`).
- **ASK 1b DECISION** (`is_final_decision`, `add_final_decisions`): the decision dated the meeting's own day (or a bare "BESLUTNING") is added for every item found and marked "(ENDELIG BESLUTNING)".
- **ASK 2 PROMPT**: only the numbered sources; cite them; who decided and when; recommendation vs decision; say so if the answer isn't there.
- **ASK 3 MODEL** (`ollama_chat`, `context_size`): temperature 0.1; context grows with the prompt, because Ollama's small default silently truncates.
- **ASK 4 CHECK** (`check_citations`, `tidy_answer`): [1], [1][2], [1, 4], [2-3]; years like [2026] ignored.
- **ASK 5 OVERVIEW** (`udvalg_list`, `items_overview`, `recurring_topics`, `question_for`): what an udvalg actually deals with, read from the item titles in the index. Routine items (Mødedeltagere, Gensidig orientering, Evt. …) can be hidden; recurring topics skip stopwords and the udvalg's own name. Search (ASK 1) can also be limited to chosen udvalg.

**eval.py**: how good is the search? (optional)

- **EVAL 1 CASES** (`load_cases`): `data/eval.json`, one entry per question: the question, the kilde, optionally the udvalg and date, and (part of) the title of the item that holds the answer.
- **EVAL 2 TEMPLATE** (`make_template`): `--skabelon <kilde>` picks 15 real items spread over the meetings; you write the questions in your own words (copying the title makes the test too easy).
- **EVAL 3 SCORE** (`score_case`, `item_order`): runs the same search as the app and finds the rank of the right item, counting each item once.
- **EVAL 4 REPORT** (`summarize`): right item first / in the top 3 / among the 8 sources, each line marked ✅ 🟡 ❌, and one line added to `data/eval-log.txt` so runs before and after a change can be compared. `--model gemma3:4b` also checks that the answer cites the right item.

**The app** (`app.py` → four pages):

- **ASKPAGE** (`page_ask.py`): question, model picker, kilde, udvalg and date filters (can be filled in from Overblik), search-only mode, sources with ✅ and links to the PDF page.
- **OVERVIEWPAGE** (`page_overview.py`): pick kilde and udvalg → counts, recurring topics (click to filter), every meeting with its items (✅ decision, 🔒 closed), a link to the item's page, and "Spørg", which opens the Spørg page with a ready question limited to that udvalg. Why: you can only ask good questions if you know what is on the agenda.
- **COLLECTPAGE** (`page_collect.py`): choose kilde, committees and years back, then get the meeting lists one of three ways: **A** save pages in the browser under any name and import them from *Downloads* (or drag them in), **B** the bookmarklet + paste, **C** the checklist with exact file names. One status table counts all three. Then download (chosen years or all missing) and index. Section **4** sets which kilder `daily.py` fetches, runs it once as a test, and shows the cron line.
- **SOURCESPAGE** (`page_sources.py`): all kilder with status and own numbers (known, downloaded, searchable), probe unknown kilder, add a kilde by hand.

## Tests

`python -m pytest` runs 92 tests in under a second. They use only synthetic data and never contact a kommune or region. GitHub runs them automatically on every push (`.github/workflows/test.yml`).

## License

MIT (see `LICENSE`). The code is free to use. The minutes themselves belong to the kommuner and regioner that publish them; this repository contains none of them.

## Known limits and next steps

- **Search precision**: improved (all words first, endings cut, question words skipped), but keyword search still can't connect different words for the same thing ("ydernummer" vs "nynedsættelse"). Embeddings (`bge-m3`) help there. Measured with `eval.py` on 26 questions about real items (keyword search only): right item first 19 → 21, in the top 3 24 → 24. The two still missed use other words than the minutes ("høj aktivitet" for "højtydere", "oliefyrene" for "Olie- og gasfyr").
- **History**: older meeting lists must be saved in the browser, because `/api` is off-limits.
- **Evaluation**: `eval.py` measures the search. Comparing the answers against a strong cloud model given the same PDFs would show how close the local model gets.
- **Small local models' Danish** varies: compare `gemma3:4b`, `gemma3:12b` and others.
