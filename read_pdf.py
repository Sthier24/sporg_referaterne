"""
read_pdf.py  =  turns one referat PDF into a meeting with agenda items
=====================================================================
FirstAgenda PDFs (used by Viborg, Silkeborg, Randers and many other kommuner)
have the same layout:

  page 1      "REFERAT <udvalg> d. DD-MM-YYYY", participants, table of contents
              (title ......... page number)
  each item   starts on a new page: optional cover page "Punkt N: title",
              then RESUME, INDSTILLING, BESLUTNING I <UDVALG> DEN <dato>,
              Sagsfremstilling (Historik, Beskrivelse, Økonomiske forhold …)

Sections (same names in README.md):
  READ 1  TEXT      PDF -> one cleaned text per page          (page_texts, clean_page)
  READ 2  HEADER    which udvalg, which date                  (parse_header)
  READ 3  CONTENTS  table of contents -> item start pages     (parse_contents)
  READ 4  ITEMS     cut pages into items, find number, sagsnr (split_items)
  READ 5  SECTIONS  cut an item into RESUME, BESLUTNING …     (split_sections)
  READ 6  PRIVACY   remove CPR numbers, e-mails, phone numbers (redact)
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# READ 1. TEXT
# ---------------------------------------------------------------------------
# Bold text in these PDFs is drawn 4 times on top of itself, so text extraction
# returns "Punkt 1: XPunkt 1: XPunkt 1: XPunkt 1: X". Same text 4x in a row -> once.
FAUX_BOLD = re.compile(r"(.{3,}?)\1{3}", re.DOTALL)


def clean_page(text: str) -> str:
    text = FAUX_BOLD.sub(r"\1", text)
    text = text.replace(" ", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text.strip()


def page_texts(pdf_path: Path | str) -> list[str]:
    """One cleaned text per page (index 0 = page 1)."""
    import pypdf
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # these PDFs trigger harmless warnings
    reader = pypdf.PdfReader(str(pdf_path))
    return [clean_page(p.extract_text() or "") for p in reader.pages]


# ---------------------------------------------------------------------------
# READ 2. HEADER
# ---------------------------------------------------------------------------
HEADER = re.compile(r"(REFERAT|DAGSORDEN)\s+(.+?)\s+d\.\s*(\d{2})-(\d{2})-(\d{4})", re.DOTALL)


@dataclass
class Meeting:
    kind: str        # "Referat" or "Dagsorden"
    udvalg: str      # e.g. "Byrådet (2026-2029)"
    date: str        # ISO, e.g. "2026-11-11"


def parse_header(first_page: str) -> Meeting | None:
    m = HEADER.search(first_page[:400])
    if not m:
        return None
    kind, udvalg, dd, mm, yyyy = m.groups()
    return Meeting(kind=kind.capitalize(), udvalg=" ".join(udvalg.split()), date=f"{yyyy}-{mm}-{dd}")


# ---------------------------------------------------------------------------
# READ 3. CONTENTS: "Title ........ 12" or, for titles cut short, "Long title 12"
# ---------------------------------------------------------------------------
CONTENTS_LINE = re.compile(r"^(.*?\S)\s*(?:\.{2,}\s*|\s)(\d{1,4})$")
SKIP_TITLES = ("underskriftsark",)  # signature page, no content


def parse_contents(pages: list[str]) -> list[tuple[str, int]]:
    """[(title, start page), …] from the table of contents, in page order."""
    entries: list[tuple[str, int]] = []
    started = False
    for page_no, text in enumerate(pages, start=1):
        if entries and page_no >= min(p for _, p in entries):
            break  # reached the first item: the contents are over
        for line in text.splitlines():
            if "Indholdsfortegnelse" in line:
                started = True
                continue
            if not started:
                continue
            m = CONTENTS_LINE.match(line.strip())
            if m and int(m.group(2)) > page_no:
                title = m.group(1).rstrip(". ")
                entries.append((title, int(m.group(2))))
    return sorted(entries, key=lambda e: e[1])


# ---------------------------------------------------------------------------
# READ 4. ITEMS
# ---------------------------------------------------------------------------
PUNKT_LINE = re.compile(r"^Punkt\s+(\d+):\s*(.+)$", re.MULTILINE)
SAGSNR = re.compile(r"^(?:\d{2}/\d{3,6}|\d{2}\.\d{2}\.\d{2}-[A-Z]\d{2}-\d+-\d{2}|EMN-\d{4}-\d+)$", re.MULTILINE)


@dataclass
class Item:
    number: int            # "Punkt N" if printed, otherwise its place in the contents
    title: str
    sagsnr: str
    first_page: int        # page numbers in the PDF (1-based), for links: …pdf#page=N
    last_page: int
    pages: list[str] = field(default_factory=list)  # text per page of this item
    closed: bool = False   # "lukket" item: only a short public note

    @property
    def text(self) -> str:
        return "\n".join(self.pages)


def split_items(pages: list[str]) -> list[Item]:
    contents = parse_contents(pages)
    items = []
    for i, (title, start) in enumerate(contents):
        end = contents[i + 1][1] - 1 if i + 1 < len(contents) else len(pages)
        if title.lower().startswith(SKIP_TITLES) or start > len(pages):
            continue
        item_pages = pages[start - 1:end]
        text = "\n".join(item_pages)
        punkt = PUNKT_LINE.search(text)
        number = int(punkt.group(1)) if punkt else i + 1
        full_title = _full_title(text, punkt) if punkt else title
        sagsnr = SAGSNR.search(text)
        items.append(Item(number=number, title=full_title, sagsnr=sagsnr.group(0) if sagsnr else "",
                          first_page=start, last_page=end, pages=item_pages,
                          closed=bool(re.search(r"lukket sag|behandlet lukket", text[:600], re.IGNORECASE))))
    return items


def _full_title(text: str, punkt: re.Match) -> str:
    """Long titles wrap onto the next line(s); stop at the sagsnr or "Fraværende"."""
    title = punkt.group(2).strip()
    for line in text[punkt.end():].splitlines()[1:4]:
        line = line.strip()
        if not line or SAGSNR.fullmatch(line) or line.startswith("Fraværende"):
            break
        title += " " + line
    return title


# ---------------------------------------------------------------------------
# READ 5. SECTIONS
# ---------------------------------------------------------------------------
SECTION_HEADINGS = re.compile(
    # "BESLUTNING I <UDVALG> DEN <dato>" (kommuner) or just "BESLUTNING" (Region Midtjylland)
    r"^(RESUME|INDSTILLING|BESLUTNING I .+? DEN \d{2}-\d{2}-\d{4}|BESLUTNING|Beslutning(?: [^\n]{0,60})?|Sagsfremstilling|Historik|"
    r"Beskrivelse|Inddragelse og høring|Økonomiske forhold og konsekvenser|Juridiske og planmæssige forhold|"
    r"Kommunikation|Tidsplan|Bilag|Resum[eé]|Indstilling|Sagsbeskrivelse|Baggrund)\s*$",
    re.MULTILINE)


@dataclass
class Section:
    heading: str   # "RESUME", "BESLUTNING I BYRÅDET (2026-2029) DEN 11-11-2026", "Beskrivelse" …
    text: str
    page: int      # page in the PDF where the section starts


def split_sections(item: Item) -> list[Section]:
    """Cut an item into its headed sections, remembering the page each starts on."""
    sections: list[Section] = []
    heading, buf, start_page = "Indledning", [], item.first_page
    for offset, page_text in enumerate(item.pages):
        page_no = item.first_page + offset
        pos = 0
        for m in SECTION_HEADINGS.finditer(page_text):
            buf.append(page_text[pos:m.start()])
            if "".join(buf).strip():
                sections.append(Section(heading, "".join(buf).strip(), start_page))
            heading, buf, start_page, pos = m.group(1).strip(), [], page_no, m.end()
        buf.append(page_text[pos:] + "\n")
    if "".join(buf).strip():
        sections.append(Section(heading, "".join(buf).strip(), start_page))
    return sections


def is_decision(heading: str) -> bool:
    return heading.upper().startswith("BESLUTNING")


# ---------------------------------------------------------------------------
# READ 6. PRIVACY: always remove CPR numbers, e-mail addresses and phone numbers.
#   Names and addresses of politicians, companies and properties stay: they are
#   what the decisions are about. Keep the index on your own computer.
# ---------------------------------------------------------------------------
CPR = re.compile(r"\b(?:0[1-9]|[12]\d|3[01])(?:0[1-9]|1[0-2])\d{2}-\d{4}\b")       # ddmmyy-xxxx
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
# Strict on purpose: "12 34 56 78", "+45 12345678" or "tlf. 12345678". A looser rule
# would also hit year columns in budget tables ("2026 2027").
PHONE = re.compile(r"(?:\+45\s?\d{8}|(?<![\d.])\d{2} \d{2} \d{2} \d{2}(?![\d.])|(?i:tlf\.?|telefon)[:\s]*\d{8})")


def redact(text: str) -> str:
    text = CPR.sub("[cpr]", text)
    text = EMAIL.sub("[e-mail]", text)
    return PHONE.sub("[telefon]", text)


# ---------------------------------------------------------------------------
# All in one
# ---------------------------------------------------------------------------
@dataclass
class ParsedPdf:
    meeting: Meeting
    items: list[Item]


def read_referat(pdf_path: Path | str) -> ParsedPdf:
    pages = [redact(p) for p in page_texts(pdf_path)]
    meeting = parse_header(pages[0] if pages else "")
    if meeting is None:
        raise ValueError(f"{pdf_path}: no 'REFERAT/DAGSORDEN <udvalg> d. DD-MM-YYYY' header found")
    return ParsedPdf(meeting=meeting, items=split_items(pages))
