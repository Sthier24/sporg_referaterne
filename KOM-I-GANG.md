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
python -m pytest            # skal sige "92 passed"
```

**Ollama** kører sprogmodellen på din Mac. Hent appen på https://ollama.com, åbn den, og hent modellerne:

```bash
ollama pull gemma3:4b       # skriver svarene (omkring 3 GB)
ollama pull bge-m3          # søgning efter betydning (omkring 1 GB), valgfri
```

Har din Mac 16 GB RAM eller mere, giver `gemma3:12b` bedre dansk.

## 2. Start appen

**Nemmest:** dobbeltklik på **`Start Spørg referaterne.command`** i projektmappen. Den starter Ollama, hvis den ikke kører, og derefter appen. Første gang siger macOS måske, at filen ikke kan åbnes: højreklik på den, vælg **Åbn**, og så **Åbn** igen. Har du hentet projektet fra GitHub, skal du først én gang skrive `chmod +x "Start Spørg referaterne.command"` i Terminal i mappen.

Eller i Terminal:

```bash
cd ~/AI-arbejdsrum/spoerg-referaterne
source .venv/bin/activate
streamlit run app.py
```

Appen har fire sider i menuen til venstre.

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
4. **Hent mødelisterne fra browseren**, på den måde du synes er lettest. Listerne bag menuerne kommer fra sidernes `/api`, som programmer ikke må bruge, så du klikker dem frem:
   - **A. Gem og importér:** vælg udvalg og år på kommunens side, tryk Søg, **Cmd + S**, gem i **Overførsler** med browserens eget navn. Tryk så **Importér fra Overførsler**, eller træk filerne ind i appen. Appen kan selv se, hvilken kommune eller region siden er fra.
   - **B. Bogmærke (ét klik):** opsæt én gang et bogmærke med teksten fra appen. Klik på det, når mødelisten står på skærmen, og indsæt (Cmd + V) i appen. Det læser kun det, der står på skærmen, og sender intet til kommunen.
   - **C. Tjekliste:** gem hver side med præcis det filnavn, appen viser, i projektets mappe.
   Status-tabellen tæller alle tre måder: ✅ når et udvalg og år har møder, ⚠️ hvis siden var tom.
5. Tryk **Hent referater fra de valgte år** eller **Hent alle manglende** → **Opdater søgeindeks**.
6. **Automatisk hver dag (valgfrit):** vælg de kilder, der skal hentes automatisk, og tryk **Kør nu (test)**. Vil du have det til at ske hver morgen, viser appen den linje, du skal sætte ind med `crontab -e` i Terminal. Den henter nye møder fra forsiderne, så du aldrig skal gemme sider for nye møder.

### Spørg

Stil et spørgsmål. Vælg i sidebaren, hvilke kommuner og regioner der skal søges i, og hvor mange kilder modellen får (6-8 giver de mest fokuserede svar). Hvert svar har nummererede kildehenvisninger, og kilderne vises under svaret:

- ✅ betyder, at svaret bruger kilden.
- "(ENDELIG BESLUTNING)" er det, mødet faktisk besluttede. Et udvalgs tidligere "beslutning" i samme sag er ofte kun en indstilling.
- "Åbn referatet på siden" åbner PDF'en hos kommunen eller regionen, på den rigtige side.

Du kan også vælge **udvalg** i sidebaren. Tomt felt betyder alle udvalg.

Uden Ollama kan appen stadig søge.

### Overblik

Brug den, når du ikke ved, hvad du skal spørge om. Vælg kommune eller region og udvalg, så viser siden:

- **Emner der går igen**: de ord, der står i flest punkttitler. Klik på et, så ser du kun de punkter.
- **Møder og punkter**: alle møder, nyeste først, med punkternes titler. ✅ betyder, at punktet har en beslutningstekst, og 🔒 betyder lukket punkt. Faste punkter som mødedeltagere og evt. er skjult, men kan vises.
- **Åbn** åbner referatet på punktets side.
- **Spørg** åbner Spørg-siden med et færdigt spørgsmål om punktet, kun i det udvalg. Du kan rette spørgsmålet, før du trykker Enter.

Siden læser kun fra det, du allerede har hentet.

## 3. Afprøv søgningen (valgfrit)

Vil du vide, hvor godt søgningen virker, så lav et lille sæt spørgsmål, du kender svaret på:

```bash
python eval.py --skabelon region-midtjylland
```

Det skriver 15 rigtige punkter fra regionens referater i `data/eval.json`. Åbn filen, og skriv ved hvert `"spørgsmål"` et spørgsmål med dine egne ord, som punktet svarer på. Kopiér ikke titlen, for så bliver testen for let. Kør så:

```bash
python eval.py --uden-vektorer
```

Hvert spørgsmål får ✅ (det rigtige punkt kom først), 🟡 (det var blandt kilderne) eller ❌ (ikke fundet), og til sidst fx *"Rigtigt punkt først: 11/15 · i top 3: 13/15"*. Resultatet gemmes i `data/eval-log.txt`, så du kan sammenligne før og efter en ændring. Med `--model gemma3:4b` tjekker den også, om modellens svar henviser til det rigtige punkt (langsomt).

## Mappen

```
spoerg-referaterne/
  app.py, page_*.py          appen
  collect.py, read_pdf.py,   programmet
  build_index.py, ask.py,
  sources.py, kilder.json    kilderegisteret
  daily.py                   automatisk daglig hentning
  eval.py                    afprøvning af søgningen
  Start Spørg referaterne.command   start appen med dobbeltklik
  tests/                     92 tests
  gemt/<kilde>/              sider, du har gemt i browseren (<udvalg>-<år>.html)
  data/pdf/<kilde>/          hentede referater
  data/meetings.json         alle kendte møder
  data/index.db              søgeindekset
  data/daily.log             hvad den daglige hentning har gjort
  data/eval.json             dine afprøvningsspørgsmål
  data/eval-log.txt          resultaterne af afprøvningerne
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
