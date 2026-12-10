# Spørg referaterne: instruktioner til AI-assistenter

Læs først `STATUS.md` (status, fund, beslutninger, næste skridt; findes kun lokalt, ikke på GitHub) og `README.md` (koden afsnit for afsnit). Rodmappens `AGENTS.md` gælder også.

## Projektets regler

1. **Svar på dansk.** Kode, kommentarer og README er på engelsk; `KOM-I-GANG.md` og appens tekster på dansk.
2. **Hent aldrig fra kommunernes og regionernes dagsordenssider selv** (`dagsordener.*.dk`, `dagsorden.*.dk`, alle adresser i `kilder.json`). Deres robots.txt udelukker AI-robotter (bl.a. ClaudeBot og Claude-User). Brug ikke WebFetch, curl eller lignende mod dem, og kør ikke `collect.py`, `daily.py`, appens hente-knapper eller `sources.probe` uden brugerens udtrykkelige ja hver gang, og opret, ændr eller fjern aldrig en `crontab`-linje; det gør brugeren selv. Indsamlingen er brugerens program, kørt af brugeren.
3. **Rør aldrig `/api`** på de sider, heller ikke i kode. `PoliteClient` skal blive ved med at tjekke robots.txt før hver forespørgsel.
4. **Referater bliver lokalt.** Indsæt ikke større stykker referattekst i en AI-samtale; arbejd med koden og de syntetiske testdata i `tests/`. Rigtige referater, `data/` og `gemt/` kommer aldrig i git (`.gitignore`). `kilder.json` må gerne i git.
5. **Sprogmodellen kører lokalt** (Ollama). Foreslå ikke cloud-AI til svarene uden at nævne konflikten med kommunernes holdning.
6. **Kør `python -m pytest` før og efter hver ændring.** Ny funktion eller fejlrettelse → ny test, gerne først.
7. **Bevar navngivningen**: afsnit hedder `READ 1-6`, `COLLECT 1-5`, `INDEX 1-4`, `ASK 1-5` (+ `ASK 1b`), `SOURCES 1-6`, `DAILY 1-3`, `EVAL 1-4`, `ASKPAGE 1-3`, `OVERVIEWPAGE 1-3`, `COLLECTPAGE 1-5`, `SOURCESPAGE 1-3` i både kode og README. Nye afsnit følger samme mønster og beskrives i README.
8. **Persondata**: `read_pdf.redact` fjerner CPR-numre, e-mails og telefonnumre. Gør reglerne strammere, aldrig løsere, og test at almindelige tal (fx årstal i budgetter) ikke rammes.
9. **Spørg før** installationer, sletninger, flytninger, publicering og ændringer uden for denne mappe (rodmappens princip 4).
10. **Opdatér `STATUS.md`** ved slutningen af en større arbejdssession, hvis brugeren godkender det.

## Filerne

| Fil | Rolle |
|---|---|
| `kilder.json` | registeret over kommuner og regioner: system, adresse, status |
| `sources.py` | registeret, tjek af ukendte kilder, udvalgsmenu, tjekliste, import af gemte sider, bogmærket |
| `daily.py` | automatisk daglig hentning fra forsiderne (kilder med `"auto": true`), log i `data/daily.log` |
| `collect.py` | finder møder (forside, gemte sider i `gemt/`) og henter PDF'er høfligt → `data/meetings.json`, `data/pdf/` |
| `read_pdf.py` | én PDF → møde, punkter, afsnit; fjerner persondata |
| `build_index.py` | PDF'er → `data/index.db` (SQLite FTS5 + valgfri vektorer) |
| `ask.py` | hybrid søgning, endelig beslutning, prompt, Ollama, kontrol af kildehenvisninger, overblik over udvalg |
| `eval.py` | afprøvning: hvor ofte finder søgningen det rigtige punkt (`data/eval.json` → `data/eval-log.txt`) |
| `Start Spørg referaterne.command` | start appen med dobbeltklik på Mac |
| `app.py` | Streamlit: navigation mellem de fire sider |
| `page_ask.py`, `page_overview.py`, `page_collect.py`, `page_sources.py` | siderne Spørg, Overblik, Hent referater og Kilder |
| `tests/` | 92 tests med syntetiske data |
