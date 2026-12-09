# Spørg referaterne: kom i gang

*English: [README.md](README.md)*

Stil spørgsmål om beslutninger i byråd, regionsråd og udvalg, fx i **Viborg Kommune** og **Region Midtjylland**, og få svar med henvisning til præcis det referat, møde og punkt, svaret bygger på. Alt kører på din egen Mac, også sprogmodellen.

```
 Hent referater (appen / collect.py)   →   søgeindeks (build_index.py)   →   Spørg (appen / ask.py)
 finder møder, henter PDF'er               læser PDF'erne, deler i punkter       søger, lokal model svarer,
 data/pdf/<kilde>/                         data/index.db                         kilderne tjekkes
```

## 1. Installér (én gang)

```bash
cd ~/AI-arbejdsrum/spoerg-referaterne
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest            # skal sige "48 passed"
```

**Ollama** kører sprogmodellen på din Mac. Hent appen på https://ollama.com, åbn den, og hent modellerne:

```bash
ollama pull gemma3:4b       # skriver svarene (omkring 3 GB)
ollama pull bge-m3          # søgning efter betydning (omkring 1 GB), valgfri
```

Har din Mac 16 GB RAM eller mere, giver `gemma3:12b` bedre dansk.

## 2. Start appen

```bash
cd ~/AI-arbejdsrum/spoerg-referaterne
source .venv/bin/activate
streamlit run app.py
```

Appen har tre sider i menuen til venstre.

### Kilder

Oversigt over kommuner og regioner, og om de bruger **FirstAgenda**, det system værktøjet kan hente fra:

| Farve | Betyder |
|---|---|
| 🟢 | bekræftet, kan bruges |
| 🟡 | FirstAgenda set i søgeresultater, men ikke tjekket af dig |
| ⚪ | ukendt: tryk "Tjek" for at lade programmet prøve de almindelige adresser |
| 🔴 | bruger et andet system, kan ikke bruges |

Du kan også tilføje en kilde i hånden. Kilderne gemmes i `kilder.json`. Genstart appen efter en ændring.

### Hent referater

1. **Vælg kilde**, og skriv din e-mail. Den sendes med hver forespørgsel, så kommunen kan se, hvem der henter.
2. **Hent forsiden** én gang. Så kender appen udvalgene og årets nyeste møder.
3. **Vælg udvalg og hvor mange år tilbage.**
4. **Gem siderne i browseren efter tjeklisten.** Appen viser præcis, hvilket udvalg og år der skal vælges, og hvilket filnavn siden skal gemmes med (i Chrome: Cmd + S, "Webside, komplet"). Hvorfor i hånden? Listerne bag menuerne kommer fra sidernes `/api`, som programmer ikke må bruge.
5. Tryk **Find møder i gemte sider** → **Hent referater** → **Opdater søgeindeks**.

Tjeklisten viser ✅, når en side er gemt og indeholder møder fra det rigtige år, og ⚠️, hvis siden ikke indeholdt møder. Så skal den gemmes igen.

### Spørg

Stil et spørgsmål. Vælg i sidebaren, hvilke kommuner og regioner der skal søges i, og hvor mange kilder modellen får (6-8 giver de mest fokuserede svar). Hvert svar har nummererede kildehenvisninger, og kilderne vises under svaret:

- ✅ betyder, at svaret bruger kilden.
- "(ENDELIG BESLUTNING)" er det, mødet faktisk besluttede. Et udvalgs tidligere "beslutning" i samme sag er ofte kun en indstilling.
- "Åbn referatet på siden" åbner PDF'en hos kommunen eller regionen, på den rigtige side.

Uden Ollama kan appen stadig søge.

## Mappen

```
spoerg-referaterne/
  app.py, page_*.py          appen
  collect.py, read_pdf.py,   programmet
  build_index.py, ask.py,
  sources.py, kilder.json    kilderegisteret
  tests/                     48 tests
  gemt/<kilde>/              sider, du har gemt i browseren (<udvalg>-<år>.html)
  data/pdf/<kilde>/          hentede referater
  data/meetings.json         alle kendte møder
  data/index.db              søgeindekset
```

`gemt/` og `data/` kommer aldrig på GitHub (`.gitignore`).

## Fra Terminal i stedet for appen

```bash
export SPOERG_KONTAKT="din@mail.dk"
python collect.py --kommune viborg                                   # forsiden
python collect.py --from-html "gemt/viborg/*.html" --kommune viborg  # gemte sider
python build_index.py                                                # nye referater ind i indekset
python build_index.py --rebuild --no-vectors                         # byg forfra (efter rettelser i read_pdf.py)
```

## Hvorfor skal den bruge din e-mail?

Hver gang programmet beder om en side eller et referat, sender det en kort tekst med om, hvem der spørger (en såkaldt *User-Agent*):

`SpoergReferaterne/0.1 (privat laeringsprojekt; kontakt: din@mail.dk)`

- **Åbenhed:** kommunerne og regionerne blokerer anonyme AI-robotter. Et program, der siger, hvem der står bag, og hvad det skal bruges til, er let at skelne fra dem i deres logfiler.
- **Kontakt frem for blokering:** henter programmet for meget, eller ønsker en kommune det ikke, kan de skrive til dig i stedet for at lukke for din internetadresse.
- **God skik:** mange offentlige datatjenester beder programmer om kontaktoplysninger på denne måde, fx Wikipedia og OpenStreetMap.

Adressen havner i serverloggen hos de kommuner og regioner, du henter fra, og ingen andre steder. Ingen lov kræver den, men programmet henter bevidst ikke uden. Brug en adresse, du er tryg ved at dele; din egen er fin. Skriv den i appen, eller med `export SPOERG_KONTAKT="din@mail.dk"` i Terminal.

## Regler, programmet overholder

- **robots.txt:** kommunernes og regionernes sider forbyder AI-robotter helt og `/api` for alle. Programmet tjekker robots.txt før **hver** forespørgsel, rører aldrig `/api` og præsenterer sig ærligt som "SpoergReferaterne" med din kontaktadresse.
- **Høflighed:** 3 sekunders pause mellem forespørgsler, og intet hentes to gange.
- **Ingen AI-firmaer:** sprogmodellen kører lokalt, så referaterne aldrig sendes til et AI-firma.
- **Persondata:** CPR-numre, e-mails og telefonnumre fjernes, før teksten gemmes. Referaterne nævner borgere, fysioterapeuter og klinikker; de bliver på din computer.
