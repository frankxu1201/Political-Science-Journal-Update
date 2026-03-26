"""
polisci_toolkit.py
------------------
All-in-one toolkit for political science literature research.

Three tools:
  [1] Journal Update    — recent articles from top 20 polisci journals
  [2] Journal Search    — keyword search across top 20 journals (past N years)
  [3] Citation Network  — references + citing papers for a given DOI

Sources: CrossRef, Semantic Scholar, OpenAlex

Run with:  python polisci_toolkit.py
"""

import importlib.util
import os
import re
import sys
import time
import unicodedata
from datetime import date, timedelta

# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------
_REQUIRED = {"requests": "requests", "fpdf": "fpdf"}
_missing = [pkg for mod, pkg in _REQUIRED.items() if importlib.util.find_spec(mod) is None]
if _missing:
    print("The following required packages are not installed:")
    for pkg in _missing:
        print(f"  {pkg}")
    print(f"\nPlease run:  pip install {' '.join(_missing)}")
    input("\nPress Enter to close...")
    sys.exit(1)

import requests
from fpdf import FPDF

# ---------------------------------------------------------------------------
# *** PASTE YOUR SEMANTIC SCHOLAR API KEY HERE (or leave blank) ***
# Get a free key at: https://www.semanticscholar.org/product/api
# ---------------------------------------------------------------------------
SEMANTIC_SCHOLAR_API_KEY = ""  # leave empty to be prompted at runtime

# ---------------------------------------------------------------------------
# Top 20 Political Science Journals
# ---------------------------------------------------------------------------
JOURNALS = {
    "American Political Science Review":     ["0003-0554", "1537-5943"],
    "American Journal of Political Science":  ["0092-5853", "1540-5907"],
    "Journal of Politics":                   ["0022-3816", "1468-2508"],
    "World Politics":                        ["0043-8871", "1086-3338"],
    "International Organization":            ["0020-8183", "1531-5088"],
    "British Journal of Political Science":  ["0007-1234", "1469-2112"],
    "Comparative Politics":                  ["0010-4159", "2151-6227"],
    "Comparative Political Studies":         ["0010-4140", "1552-3829"],
    "PS: Political Science & Politics":      ["1049-0965", "1537-5935"],
    "Political Research Quarterly":          ["1065-9129", "1938-274X"],
    "International Studies Quarterly":       ["0020-8833", "1468-2478"],
    "Political Science Quarterly":           ["0032-3195", "1538-165X"],
    "Public Opinion Quarterly":              ["0033-362X", "1537-5331"],
    "Journal of Conflict Resolution":        ["0022-0027", "1552-8766"],
    "International Security":               ["0162-2889", "1531-4804"],
    "Legislative Studies Quarterly":         ["0362-9805", "1939-9162"],
    "Political Theory":                     ["0090-5917", "1552-7476"],
    "Public Administration Review":          ["0033-3352", "1540-6210"],
    "Journal of Political Economy":          ["0022-3808", "1537-534X"],
    "Politics & Gender":                    ["1743-923X", "1743-9248"],
}

# ===========================================================================
#  SHARED: Config & Constants
# ===========================================================================
BASE_URL_S2      = "https://api.semanticscholar.org/graph/v1/paper"
CROSSREF_BASE    = "https://api.crossref.org"
CROSSREF_HEADERS = {"User-Agent": "polisci_toolkit/1.0 (mailto:frank.x@wustl.edu)"}
RATE_SLEEP       = 1.0
PAGE_SIZE_CR     = 100
S2_BATCH_SIZE    = 500
S2_PAGE_SIZE     = 500

# S2 field lists
S2_PAPER_FIELDS = "title,authors,year,citationCount,abstract,tldr,venue,journal,externalIds,url"
S2_REF_FIELDS   = "title,authors,year,citationCount,abstract,venue,journal,externalIds,url"

# ===========================================================================
#  SHARED: Text cleaning
# ===========================================================================
REPLACEMENTS = {
    "\u2014": "--",  "\u2013": "-",
    "\u2018": "'",   "\u2019": "'",
    "\u201c": '"',   "\u201d": '"',
    "\u2026": "...",
    "\u00e1": "a", "\u00e9": "e", "\u00ed": "i", "\u00f3": "o", "\u00fa": "u",
    "\u00c1": "A", "\u00c9": "E", "\u00cd": "I", "\u00d3": "O", "\u00da": "U",
    "\u00e0": "a", "\u00e8": "e", "\u00ec": "i", "\u00f2": "o", "\u00f9": "u",
    "\u00e2": "a", "\u00ea": "e", "\u00ee": "i", "\u00f4": "o", "\u00fb": "u",
    "\u00e4": "a", "\u00eb": "e", "\u00ef": "i", "\u00f6": "o", "\u00fc": "u",
    "\u00e6": "ae", "\u00f8": "o", "\u00e5": "a", "\u00df": "ss",
    "\u0144": "n",  "\u0143": "N", "\u0142": "l", "\u0141": "L",
    "\u010d": "c",  "\u0161": "s", "\u017e": "z",
}


def normalize_text(text: str) -> str:
    if not text:
        return ""
    import html as _html
    text = _html.unescape(text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"\[\s*\]", "", text)
    text = re.sub(r"\s+([.,;:!?\)\]])", r"\1", text)
    text = re.sub(r"([\(\[])\s+", r"\1", text)
    text = re.sub(r"([,;:!?])([A-Za-z])", r"\1 \2", text)
    text = re.sub(r"(?<=[a-z]{2})\.([A-Z])", r". \1", text)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(line for line in lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def protect_line_breaks(text: str) -> str:
    nbsp = "\xa0"
    def _protect_parens(m: re.Match) -> str:
        inner = m.group(0)
        return inner.replace(" ", nbsp) if len(inner) <= 55 else inner
    text = re.sub(r"\([^)]{1,55}\)", _protect_parens, text)
    text = re.sub(
        r"(?<=[A-Za-z]) (=|<|>|<=|>=) (\d)",
        lambda m: nbsp + m.group(1) + nbsp + m.group(2), text)
    text = re.sub(
        r"\b(of|in|on|at|to|by|or|an|as|is|it|if|so|no|do|up|we|vs)\s+(\S)",
        lambda m: m.group(1) + nbsp + m.group(2), text, flags=re.IGNORECASE)
    text = re.sub(r"(e\.g\.|i\.e\.|cf\.|vs\.) ", r"\1" + nbsp, text)
    return text


def clean(text: str) -> str:
    if not text:
        return ""
    text = normalize_text(text)
    text = protect_line_breaks(text)
    for src, dst in REPLACEMENTS.items():
        text = text.replace(src, dst)
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return text.encode("latin-1", errors="replace").decode("latin-1")


def strip_jats(text: str) -> str:
    """Remove JATS XML tags from CrossRef abstracts."""
    import html as _html
    text = _html.unescape(text)
    text = re.sub(r"</?(jats:)?(p|sec|title|body|abstract|list|list-item)\s*/?>",
                  "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]*\n+", "\n\n", text)
    text = re.sub(r"^\s*Abstract\s*", "", text, flags=re.IGNORECASE)
    return text.strip()


# ===========================================================================
#  SHARED: HTTP & API helpers
# ===========================================================================
def api_get(url: str, params: dict, headers: dict, retries: int = 3) -> dict:
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers=headers, timeout=30)
            if r.status_code == 404:
                return {"_not_found": True}
            if r.status_code == 429:
                wait = 15 * (attempt + 1)
                print(f"  Rate limited. Waiting {wait}s ...", flush=True)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            if attempt == retries - 1:
                print(f"  Request error: {e}", flush=True)
                return {}
            time.sleep(3)
    return {}


def resolve_s2_api_key() -> str:
    key = SEMANTIC_SCHOLAR_API_KEY.strip()
    if key:
        return key
    print("No Semantic Scholar API key found in script.")
    print("  Get a free key at: https://www.semanticscholar.org/product/api")
    print("  Tip: paste your key into SEMANTIC_SCHOLAR_API_KEY near the top of this script.\n")
    key = input("Enter Semantic Scholar API key (or press Enter to skip): ").strip()
    return key


def make_s2_headers(api_key: str) -> dict:
    return {"x-api-key": api_key} if api_key else {}


# ===========================================================================
#  SHARED: Abstract fallback sources
# ===========================================================================
def fetch_openalex_abstract(doi: str) -> str:
    try:
        r = requests.get(
            f"https://api.openalex.org/works/doi:{doi}",
            headers=CROSSREF_HEADERS, timeout=10)
        if r.status_code == 200:
            inv = r.json().get("abstract_inverted_index") or {}
            if not inv:
                return ""
            word_pos = [(pos, word) for word, positions in inv.items() for pos in positions]
            word_pos.sort()
            return " ".join(w for _, w in word_pos)
    except Exception:
        pass
    return ""


def fetch_crossref_abstract(doi: str) -> str:
    try:
        r = requests.get(
            f"{CROSSREF_BASE}/works/{doi}",
            headers=CROSSREF_HEADERS, timeout=10)
        if r.status_code == 200:
            raw = r.json().get("message", {}).get("abstract", "")
            return strip_jats(raw) if raw else ""
    except Exception:
        pass
    return ""


def fetch_s2_abstract_by_title(title: str, s2_headers: dict) -> str:
    try:
        words = re.sub(r"[^a-zA-Z0-9\s]", "", title).split()
        query = " ".join(words[:10])
        r = requests.get(
            f"{BASE_URL_S2}/search",
            params={"query": query, "fields": "title,abstract", "limit": 3},
            headers=s2_headers, timeout=15)
        if r.status_code == 200:
            for p in r.json().get("data", []):
                p_title = (p.get("title") or "").lower().strip()
                if p_title and p_title == title.lower().strip():
                    abstract = p.get("abstract") or ""
                    if abstract:
                        return abstract
    except Exception:
        pass
    return ""


# ===========================================================================
#  SHARED: CrossRef article parsing
# ===========================================================================
def _best_pub_date(item: dict) -> str:
    for key in ("published", "published-online", "published-print"):
        pub = item.get(key)
        if pub:
            dp = pub.get("date-parts", [[]])[0]
            if dp:
                parts = [str(x) for x in dp if x is not None]
                return "-".join(parts)
    return ""


def parse_crossref_work(item: dict, journal_name: str = "") -> dict:
    title_list = item.get("title") or []
    title = title_list[0] if title_list else "Untitled"

    authors_raw   = item.get("author") or []
    author_names  = []
    aff_strings   = []
    for a in authors_raw:
        given  = a.get("given", "")
        family = a.get("family", "")
        name   = f"{given} {family}".strip() if (given or family) else a.get("name", "Unknown")
        author_names.append(name)
        aff_list = a.get("affiliation") or []
        if aff_list:
            aff_name = aff_list[0].get("name", "")
            if aff_name:
                aff_strings.append(f"{name} ({aff_name})")

    authors_str      = "; ".join(author_names) if author_names else "Unknown"
    affiliations_str = "; ".join(aff_strings)
    doi = (item.get("DOI") or "").lower()
    url = item.get("URL") or (f"https://doi.org/{doi}" if doi else "")
    raw_abstract = item.get("abstract", "")
    abstract = strip_jats(raw_abstract) if raw_abstract else "No abstract available."

    return {
        "title":        title,
        "authors":      authors_str,
        "affiliations": affiliations_str,
        "doi":          doi,
        "url":          url,
        "abstract":     abstract,
        "pub_date":     _best_pub_date(item),
        "citations":    0,
        "journal":      journal_name,
    }


# ===========================================================================
#  SHARED: S2 batch enrichment (for journal update & search)
# ===========================================================================
def batch_enrich_s2(articles: list[dict], headers: dict) -> None:
    doi_map = {a["doi"]: a for a in articles if a["doi"]}
    if not doi_map:
        return
    fields = "abstract,tldr,citationCount,externalIds"
    dois = list(doi_map.keys())
    for i in range(0, len(dois), S2_BATCH_SIZE):
        chunk = [f"DOI:{d}" for d in dois[i : i + S2_BATCH_SIZE]]
        try:
            r = requests.post(
                f"{BASE_URL_S2}/batch",
                params={"fields": fields}, headers=headers,
                json={"ids": chunk}, timeout=30)
            if r.status_code != 200:
                print(f"  S2 batch returned HTTP {r.status_code}", flush=True)
                continue
            for p in r.json():
                if not p:
                    continue
                doi_id = (p.get("externalIds") or {}).get("DOI", "").lower()
                art = doi_map.get(doi_id)
                if not art:
                    continue
                art["citations"] = p.get("citationCount") or 0
                if art["abstract"] == "No abstract available.":
                    s2_abs = p.get("abstract") or ""
                    tldr = (p.get("tldr") or {}).get("text", "") \
                           if isinstance(p.get("tldr"), dict) else ""
                    if s2_abs and tldr:
                        art["abstract"] = f"{s2_abs}\n\n[Auto-summary]: {tldr}"
                    elif s2_abs:
                        art["abstract"] = s2_abs
                    elif tldr:
                        art["abstract"] = f"[Auto-summary]: {tldr}"
        except Exception as e:
            print(f"  S2 batch error: {e}", flush=True)
        time.sleep(RATE_SLEEP)


def fill_missing_abstracts(articles: list[dict], s2_headers: dict) -> None:
    missing = [a for a in articles if a["abstract"] == "No abstract available." and a["doi"]]
    if not missing:
        return
    print(f"    Fetching {len(missing)} missing abstract(s) from OpenAlex / S2 ...", flush=True)
    found = 0
    for a in missing:
        abstract = fetch_openalex_abstract(a["doi"])
        time.sleep(0.3)
        if not abstract:
            abstract = fetch_s2_abstract_by_title(a["title"], s2_headers)
            time.sleep(RATE_SLEEP)
        if abstract:
            a["abstract"] = abstract
            found += 1
    still_missing = len(missing) - found
    if still_missing:
        print(f"    {still_missing} article(s) still without abstract.", flush=True)


# ###########################################################################
#
#  TOOL 1: JOURNAL UPDATE  — recent articles from top 20 journals
#
# ###########################################################################

def fetch_crossref_journal(issn: str, start_date: str, end_date: str,
                           max_results: int = 200) -> list[dict]:
    url = f"{CROSSREF_BASE}/journals/{issn}/works"
    params = {
        "filter": (f"from-pub-date:{start_date},until-pub-date:{end_date},"
                   "type:journal-article"),
        "select": ("DOI,title,author,published,published-print,published-online,"
                   "container-title,abstract,URL,type"),
        "rows": min(PAGE_SIZE_CR, max_results), "offset": 0,
        "sort": "published", "order": "desc",
    }
    results = []
    while len(results) < max_results:
        data = api_get(url, params, CROSSREF_HEADERS)
        if data.get("_not_found") or not data:
            break
        message = data.get("message") or {}
        items = message.get("items") or []
        if not items:
            break
        results.extend(items)
        total = message.get("total-results", 0)
        if len(results) >= total or len(results) >= max_results:
            break
        params["offset"] += len(items)
        time.sleep(0.4)
    return results[:max_results]


def fetch_all_journals_update(start_date: str, end_date: str,
                              s2_headers: dict) -> dict[str, list[dict]]:
    results = {}
    for jname, issns in JOURNALS.items():
        print(f"  {jname} ...", flush=True)
        raw_items = []
        for issn in issns:
            items = fetch_crossref_journal(issn, start_date, end_date)
            if items:
                raw_items = items
                print(f"    ISSN {issn}: {len(items)} article(s) found", flush=True)
                break
            time.sleep(0.3)
        if not raw_items:
            print(f"    No articles found.", flush=True)
            results[jname] = []
            continue
        articles = [parse_crossref_work(it, jname) for it in raw_items]
        print(f"    Enriching with Semantic Scholar ...", flush=True)
        batch_enrich_s2(articles, s2_headers)
        fill_missing_abstracts(articles, s2_headers)
        results[jname] = articles
    return results


class JournalUpdatePDF(FPDF):
    def __init__(self, start_date: str, end_date: str):
        super().__init__()
        self._start = start_date
        self._end = end_date
        self._journal = ""

    def header(self):
        self.set_font("Helvetica", "B", 10)
        self.cell(0, 7, clean("Political Science Journal Update"), align="C", ln=True)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(80, 80, 80)
        subtitle = f"{self._start}  to  {self._end}"
        if self._journal:
            subtitle += f"   |   {self._journal}"
        self.cell(0, 5, clean(subtitle), align="C", ln=True)
        self.set_text_color(0, 0, 0)
        self.ln(1)
        self.set_draw_color(30, 80, 160)
        self.set_line_width(0.4)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")
        self.set_text_color(0, 0, 0)

    def cover_page(self, summary: dict[str, int]):
        self._journal = ""
        self.add_page()
        self.ln(8)
        self.set_font("Helvetica", "B", 20)
        self.set_text_color(30, 80, 160)
        self.multi_cell(0, 11, clean("Political Science Journal Update"), align="C")
        self.set_font("Helvetica", "", 12)
        self.set_text_color(60, 60, 60)
        self.cell(0, 8, clean(f"{self._start}  to  {self._end}"), align="C", ln=True)
        self.ln(8)
        self.set_font("Helvetica", "B", 11)
        self.set_fill_color(30, 80, 160)
        self.set_text_color(255, 255, 255)
        self.cell(0, 9, clean("  Journal Summary"), fill=True, ln=True)
        self.ln(2)
        self.set_text_color(0, 0, 0)
        fill = False
        for jname, count in summary.items():
            self.set_fill_color(240, 245, 255) if fill else self.set_fill_color(252, 252, 255)
            self.set_font("Helvetica", "", 9)
            count_label = str(count) if count > 0 else "--"
            self.cell(155, 6, clean(f"  {jname}"), fill=True)
            self.cell(0, 6, clean(count_label), align="R", fill=True, ln=True)
            fill = not fill
        self.ln(6)
        total = sum(summary.values())
        self.set_font("Helvetica", "B", 10)
        self.set_fill_color(220, 230, 245)
        self.cell(0, 7, clean(f"  Total articles retrieved: {total}"), fill=True, ln=True)
        self.ln(8)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 100, 100)
        self.multi_cell(0, 5, clean(
            "Sources: CrossRef (journal data, author affiliations)  +  "
            "Semantic Scholar API (abstracts, citation counts)"), align="C")
        self.set_text_color(0, 0, 0)

    def journal_section_header(self, name: str, count: int):
        self._journal = name
        self.add_page()
        self.set_font("Helvetica", "B", 13)
        self.set_fill_color(30, 80, 160)
        self.set_text_color(255, 255, 255)
        self.cell(0, 10, clean(f"  {name}"), fill=True, ln=True)
        self.set_text_color(80, 80, 80)
        self.set_font("Helvetica", "I", 9)
        self.cell(0, 6, clean(f"  {count} article(s) in the selected date range"), ln=True)
        self.set_text_color(0, 0, 0)
        self.ln(4)


def _add_article_common(pdf: FPDF, number: int, article: dict,
                        show_journal: bool = False):
    """Shared article rendering for journal update & search PDFs."""
    # Title bar
    pdf.set_fill_color(225, 233, 248)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(20, 50, 120)
    pdf.multi_cell(0, 7, clean(f"  [{number}]  {article['title']}"), fill=True)
    pdf.set_text_color(0, 0, 0)
    pdf.ln(1)

    # Journal name (search mode only)
    if show_journal and article.get("journal"):
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(30, 80, 160)
        pdf.cell(0, 5, clean(f"Journal: {article['journal']}"), ln=True)

    # Authors / affiliations
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(50, 50, 50)
    if article.get("affiliations"):
        pdf.multi_cell(0, 5, clean(f"Authors: {article['affiliations']}"))
    else:
        pdf.multi_cell(0, 5, clean(f"Authors: {article['authors']}"))

    # Metadata
    meta_parts = []
    if article.get("pub_date"):
        meta_parts.append(f"Published: {article['pub_date']}")
    if article.get("citations", 0) > 0:
        meta_parts.append(f"Citations: {article['citations']:,}")
    if article.get("doi"):
        meta_parts.append(f"DOI: {article['doi']}")
    if meta_parts:
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(30, 80, 160)
        pdf.multi_cell(0, 5, clean("  |  ".join(meta_parts)))

    # URL
    bare_doi_url = f"https://doi.org/{article['doi']}" if article.get("doi") else ""
    if article.get("url") and article["url"].lower() != bare_doi_url.lower():
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(0, 100, 180)
        pdf.multi_cell(0, 5, clean(f"URL: {article['url']}"))

    pdf.set_text_color(0, 0, 0)
    pdf.ln(1)

    # Abstract
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Abstract:", ln=True)
    abstract = article.get("abstract", "No abstract available.")
    if abstract == "No abstract available.":
        pdf.set_font("Helvetica", "I", 9)
        pdf.set_text_color(130, 130, 130)
        doi_url = f"https://doi.org/{article['doi']}" if article.get("doi") else ""
        note = "Abstract not available via metadata services."
        if doi_url:
            note += f"  View on publisher site: {doi_url}"
        pdf.multi_cell(0, 5, clean(note))
        pdf.set_text_color(0, 0, 0)
    else:
        pdf.set_font("Helvetica", "", 9)
        if len(abstract) > 2500:
            abstract = abstract[:2497] + "..."
        pdf.multi_cell(0, 5, clean(abstract))
    pdf.ln(4)

    # Divider
    pdf.set_draw_color(190, 190, 190)
    pdf.set_line_width(0.2)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(5)


def build_update_pdf(journal_results: dict[str, list[dict]],
                     start_date: str, end_date: str, out_path: str) -> None:
    pdf = JournalUpdatePDF(start_date, end_date)
    pdf.set_margins(18, 20, 18)
    pdf.set_auto_page_break(auto=True, margin=20)
    summary = {j: len(arts) for j, arts in journal_results.items()}
    pdf.cover_page(summary)
    for jname, articles in journal_results.items():
        if not articles:
            continue
        pdf.journal_section_header(jname, len(articles))
        for i, article in enumerate(articles, 1):
            _add_article_common(pdf, i, article)
    pdf.output(out_path)
    print(f"\nPDF saved to:  {os.path.abspath(out_path)}", flush=True)


def run_journal_update(s2_headers: dict):
    """Tool 1: Journal Update."""
    days_str  = input("Days back to search [default 30]: ").strip()
    days_back = int(days_str) if days_str.isdigit() else 30
    end   = date.today()
    start = end - timedelta(days=days_back)
    start_date, end_date = start.isoformat(), end.isoformat()
    print(f"\nDate range: {start_date}  to  {end_date}", flush=True)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_path   = os.path.join(script_dir, f"journal_update_{end_date}.pdf")
    print(f"\nFetching articles from {len(JOURNALS)} journals ...\n", flush=True)
    journal_results = fetch_all_journals_update(start_date, end_date, s2_headers)
    total = sum(len(v) for v in journal_results.values())
    print(f"\nTotal articles retrieved: {total}", flush=True)
    if total == 0:
        print("No articles found. PDF not generated.")
        return
    print("\nBuilding PDF ...", flush=True)
    build_update_pdf(journal_results, start_date, end_date, out_path)


# ###########################################################################
#
#  TOOL 2: JOURNAL SEARCH  — keyword search across journals
#
# ###########################################################################

def fetch_crossref_keyword_search(issn: str, query: str,
                                  start_date: str, end_date: str,
                                  max_results: int = 500) -> list[dict]:
    url = f"{CROSSREF_BASE}/journals/{issn}/works"
    params = {
        "query.bibliographic": query,
        "filter": (f"from-pub-date:{start_date},until-pub-date:{end_date},"
                   "type:journal-article"),
        "select": ("DOI,title,author,published,published-print,published-online,"
                   "container-title,abstract,URL,type,score"),
        "rows": min(PAGE_SIZE_CR, max_results), "offset": 0,
        "sort": "relevance", "order": "desc",
    }
    results = []
    while len(results) < max_results:
        data = api_get(url, params, CROSSREF_HEADERS)
        if data.get("_not_found") or not data:
            break
        message = data.get("message") or {}
        items = message.get("items") or []
        if not items:
            break
        results.extend(items)
        total = message.get("total-results", 0)
        if len(results) >= total or len(results) >= max_results:
            break
        params["offset"] += len(items)
        time.sleep(0.4)
    return results[:max_results]


def keywords_match(article: dict, keywords: list[str], match_mode: str = "all") -> bool:
    searchable = (article["title"] + " " + article.get("abstract", "")).lower()
    if match_mode == "all":
        return all(kw.lower() in searchable for kw in keywords)
    else:
        return any(kw.lower() in searchable for kw in keywords)


def search_all_journals(keywords: list[str], match_mode: str,
                        start_date: str, end_date: str,
                        s2_headers: dict) -> list[dict]:
    query_str = " ".join(keywords)
    all_matches = []
    for jname, issns in JOURNALS.items():
        print(f"  {jname} ...", flush=True)
        raw_items = []
        for issn in issns:
            items = fetch_crossref_keyword_search(issn, query_str, start_date, end_date)
            if items:
                raw_items = items
                print(f"    ISSN {issn}: {len(items)} candidate(s) from CrossRef", flush=True)
                break
            time.sleep(0.3)
        if not raw_items:
            print(f"    No results.", flush=True)
            continue
        articles = [parse_crossref_work(it, jname) for it in raw_items]
        print(f"    Enriching with Semantic Scholar ...", flush=True)
        batch_enrich_s2(articles, s2_headers)
        fill_missing_abstracts(articles, s2_headers)
        matched = [a for a in articles if keywords_match(a, keywords, match_mode)]
        print(f"    {len(matched)} article(s) match keywords in title/abstract", flush=True)
        all_matches.extend(matched)

    def sort_key(a):
        parts = a["pub_date"].split("-") if a["pub_date"] else []
        year  = int(parts[0]) if len(parts) >= 1 and parts[0].isdigit() else 0
        month = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
        day   = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0
        return (year, month, day, a["citations"])
    all_matches.sort(key=sort_key, reverse=True)
    return all_matches


class JournalSearchPDF(FPDF):
    def __init__(self, keywords: list[str], start_date: str, end_date: str):
        super().__init__()
        self._keywords = keywords
        self._start = start_date
        self._end = end_date

    def header(self):
        self.set_font("Helvetica", "B", 10)
        self.cell(0, 7, clean("Political Science Journal Keyword Search"), align="C", ln=True)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(80, 80, 80)
        kw_str = ", ".join(self._keywords)
        self.cell(0, 5, clean(f"Keywords: {kw_str}  |  {self._start} to {self._end}"),
                  align="C", ln=True)
        self.set_text_color(0, 0, 0)
        self.ln(1)
        self.set_draw_color(30, 80, 160)
        self.set_line_width(0.4)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(3)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")
        self.set_text_color(0, 0, 0)

    def cover_page(self, articles: list[dict], match_mode: str):
        self.add_page()
        self.ln(8)
        self.set_font("Helvetica", "B", 20)
        self.set_text_color(30, 80, 160)
        self.multi_cell(0, 11, clean("Political Science Journal Keyword Search"), align="C")
        self.set_font("Helvetica", "", 12)
        self.set_text_color(60, 60, 60)
        kw_str = ", ".join(self._keywords)
        mode_label = "ALL keywords" if match_mode == "all" else "ANY keyword"
        self.cell(0, 8, clean(f'Keywords: "{kw_str}" ({mode_label})'), align="C", ln=True)
        self.cell(0, 8, clean(f"{self._start}  to  {self._end}"), align="C", ln=True)
        self.ln(8)
        journal_counts = {}
        for a in articles:
            j = a["journal"]
            journal_counts[j] = journal_counts.get(j, 0) + 1
        self.set_font("Helvetica", "B", 11)
        self.set_fill_color(30, 80, 160)
        self.set_text_color(255, 255, 255)
        self.cell(0, 9, clean("  Results by Journal"), fill=True, ln=True)
        self.ln(2)
        self.set_text_color(0, 0, 0)
        fill = False
        for jname in JOURNALS:
            count = journal_counts.get(jname, 0)
            if count == 0:
                continue
            self.set_fill_color(240, 245, 255) if fill else self.set_fill_color(252, 252, 255)
            self.set_font("Helvetica", "", 9)
            self.cell(155, 6, clean(f"  {jname}"), fill=True)
            self.cell(0, 6, clean(str(count)), align="R", fill=True, ln=True)
            fill = not fill
        self.ln(6)
        self.set_font("Helvetica", "B", 10)
        self.set_fill_color(220, 230, 245)
        self.cell(0, 7, clean(f"  Total matching articles: {len(articles)}"), fill=True, ln=True)
        self.ln(8)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 100, 100)
        self.multi_cell(0, 5, clean(
            "Sources: CrossRef (journal data, author affiliations)  +  "
            "Semantic Scholar API (abstracts, citation counts)"), align="C")
        self.set_text_color(0, 0, 0)


def build_search_pdf(articles: list[dict], keywords: list[str], match_mode: str,
                     start_date: str, end_date: str, out_path: str) -> None:
    pdf = JournalSearchPDF(keywords, start_date, end_date)
    pdf.set_margins(18, 20, 18)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.cover_page(articles, match_mode)
    journal_order = list(JOURNALS.keys())
    journal_articles = {}
    for a in articles:
        journal_articles.setdefault(a["journal"], []).append(a)
    global_num = 0
    for jname in journal_order:
        arts = journal_articles.get(jname, [])
        if not arts:
            continue
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 13)
        pdf.set_fill_color(30, 80, 160)
        pdf.set_text_color(255, 255, 255)
        pdf.cell(0, 10, clean(f"  {jname}"), fill=True, ln=True)
        pdf.set_text_color(80, 80, 80)
        pdf.set_font("Helvetica", "I", 9)
        pdf.cell(0, 6, clean(f"  {len(arts)} matching article(s)"), ln=True)
        pdf.set_text_color(0, 0, 0)
        pdf.ln(4)
        for a in arts:
            global_num += 1
            _add_article_common(pdf, global_num, a, show_journal=False)
    pdf.output(out_path)
    print(f"\nPDF saved to:  {os.path.abspath(out_path)}", flush=True)


def run_journal_search(s2_headers: dict):
    """Tool 2: Journal Search."""
    kw_input = input("Enter search keywords (comma-separated, e.g. 'gender, Japanese politics'): ").strip()
    if not kw_input:
        print("No keywords provided.")
        return
    keywords = [k.strip() for k in kw_input.split(",") if k.strip()]
    print(f"  Keywords: {keywords}")

    mode_input = input("Match mode — 'all' (every keyword must appear) or 'any' [default: all]: ").strip().lower()
    match_mode = "any" if mode_input == "any" else "all"
    print(f"  Match mode: {match_mode.upper()}")

    years_str = input("Years to search back [default: 10]: ").strip()
    years_back = int(years_str) if years_str.isdigit() else 10
    end_date   = date.today().isoformat()
    start_date = date(date.today().year - years_back, date.today().month, date.today().day).isoformat()
    print(f"  Date range: {start_date}  to  {end_date}")

    kw_slug = "_".join(re.sub(r"[^a-zA-Z0-9]", "", k) for k in keywords)
    if len(kw_slug) > 60:
        kw_slug = kw_slug[:60]
    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_path   = os.path.join(script_dir, f"journal_search_{kw_slug}_{end_date}.pdf")

    print(f"\nSearching {len(JOURNALS)} journals for: {', '.join(keywords)} ...\n", flush=True)
    articles = search_all_journals(keywords, match_mode, start_date, end_date, s2_headers)
    print(f"\nTotal matching articles: {len(articles)}", flush=True)

    if not articles:
        print("No matching articles found. PDF not generated.")
        return
    print("\nBuilding PDF ...", flush=True)
    build_search_pdf(articles, keywords, match_mode, start_date, end_date, out_path)


# ###########################################################################
#
#  TOOL 3: CITATION NETWORK  — references + citing papers for a DOI
#
# ###########################################################################

def fetch_s2_paper(doi: str, headers: dict) -> dict:
    url = f"{BASE_URL_S2}/DOI:{doi}"
    data = api_get(url, {"fields": S2_PAPER_FIELDS}, headers)
    time.sleep(RATE_SLEEP)
    return data


def fetch_s2_pages(endpoint: str, headers: dict,
                   max_results: int) -> tuple[list[dict], bool]:
    """Paginate through S2 references or citations endpoint."""
    results = []
    offset = 0
    suppressed = False
    while len(results) < max_results:
        limit = min(S2_PAGE_SIZE, max_results - len(results))
        data = api_get(endpoint, {"fields": S2_REF_FIELDS, "limit": limit, "offset": offset},
                       headers)
        if data.get("data") is None and "citingPaperInfo" in data:
            suppressed = True
            break
        batch = data.get("data") or []
        if not batch:
            break
        results.extend(batch)
        offset += len(batch)
        if len(batch) < limit:
            break
        time.sleep(RATE_SLEEP)
    return results, suppressed


def parse_s2_paper(raw: dict) -> dict:
    """Parse an S2 paper dict (handles nested citedPaper/citingPaper)."""
    p = raw.get("citedPaper") or raw.get("citingPaper") or raw
    authors = ", ".join(a.get("name", "") for a in p.get("authors", []))
    journal = ((p.get("journal") or {}).get("name") or p.get("venue") or "")
    doi_id = (p.get("externalIds") or {}).get("DOI", "")
    url = p.get("url") or (f"https://doi.org/{doi_id}" if doi_id else "")
    abstract = p.get("abstract") or ""
    tldr = (p.get("tldr") or {}).get("text", "") if isinstance(p.get("tldr"), dict) else ""
    if abstract and tldr:
        summary = f"{abstract}\n\n[Auto-summary]: {tldr}"
    elif abstract:
        summary = abstract
    elif tldr:
        summary = f"[Auto-summary]: {tldr}"
    else:
        summary = "No abstract available."
    return {
        "title":     p.get("title") or "Untitled",
        "authors":   authors or "Unknown",
        "journal":   journal,
        "year":      str(p.get("year") or "n.d."),
        "citations": p.get("citationCount") or 0,
        "abstract":  summary,
        "url":       url,
        "doi":       doi_id,
    }


def fetch_crossref_references(doi: str) -> list[str]:
    try:
        r = requests.get(f"{CROSSREF_BASE}/works/{doi}",
                         headers=CROSSREF_HEADERS, timeout=10)
        if r.status_code == 200:
            refs = r.json().get("message", {}).get("reference", [])
            return [ref["DOI"] for ref in refs if ref.get("DOI")]
    except Exception:
        pass
    return []


def batch_lookup_s2(dois: list[str], headers: dict) -> list[dict]:
    results = []
    fields = "title,authors,year,citationCount,abstract,venue,journal,externalIds,url"
    for i in range(0, len(dois), S2_BATCH_SIZE):
        chunk = [f"DOI:{d}" for d in dois[i:i + S2_BATCH_SIZE]]
        try:
            r = requests.post(
                f"{BASE_URL_S2}/batch",
                params={"fields": fields}, headers=headers,
                json={"ids": chunk}, timeout=30)
            if r.status_code == 200:
                for p in r.json():
                    if p:
                        results.append(parse_s2_paper(p))
        except Exception as e:
            print(f"  Batch lookup error: {e}", flush=True)
        time.sleep(RATE_SLEEP)
    return results


def enrich_network_abstracts(papers: list[dict]) -> None:
    """Fill missing abstracts from CrossRef / OpenAlex (for citation network)."""
    missing = [p for p in papers if p["abstract"] == "No abstract available." and p["doi"]]
    if not missing:
        return
    print(f"  Fetching {len(missing)} missing abstract(s) from CrossRef / OpenAlex ...",
          flush=True)
    for p in missing:
        abstract = fetch_crossref_abstract(p["doi"])
        time.sleep(0.3)
        if not abstract:
            abstract = fetch_openalex_abstract(p["doi"])
            time.sleep(0.3)
        if abstract:
            p["abstract"] = abstract


class NetworkPDF(FPDF):
    def __init__(self, focal_title: str, doi: str):
        super().__init__()
        self._focal_title = focal_title
        self._doi = doi

    def header(self):
        self.set_font("Helvetica", "B", 12)
        self.cell(0, 9, clean("Citation Network Report"), align="C", ln=True)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(80, 80, 80)
        self.multi_cell(0, 5, clean(f"Focal paper: {self._focal_title}"), align="C")
        self.set_text_color(0, 0, 0)
        self.ln(2)
        self.set_draw_color(80, 80, 80)
        self.set_line_width(0.5)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")
        self.set_text_color(0, 0, 0)

    def section_title(self, text: str):
        self.set_font("Helvetica", "B", 13)
        self.set_fill_color(30, 80, 160)
        self.set_text_color(255, 255, 255)
        self.cell(0, 10, clean(f"  {text}"), fill=True, ln=True)
        self.set_text_color(0, 0, 0)
        self.ln(4)

    def focal_paper_box(self, paper: dict, doi: str):
        self.set_fill_color(240, 245, 255)
        self.set_draw_color(30, 80, 160)
        self.set_line_width(0.5)
        self.set_font("Helvetica", "B", 11)
        self.multi_cell(0, 7, clean(paper["title"]), fill=True)
        self.set_font("Helvetica", "I", 9)
        self.set_text_color(50, 50, 50)
        self.multi_cell(0, 5, clean(f"Authors: {paper['authors']}"), fill=True)
        self.set_font("Helvetica", "", 9)
        self.set_text_color(30, 80, 160)
        jy = f"{paper['journal']}  ({paper['year']})" if paper["journal"] else paper["year"]
        self.cell(0, 5, clean(jy), ln=True, fill=True)
        self.set_text_color(0, 0, 0)
        self.cell(0, 5, clean(f"DOI: {doi}"), ln=True, fill=True)
        self.cell(0, 5, clean(f"Cited by: {paper['citations']:,} papers"), ln=True, fill=True)
        self.ln(3)
        self.set_font("Helvetica", "B", 9)
        self.cell(0, 5, "Abstract:", ln=True, fill=True)
        self.set_font("Helvetica", "", 9)
        self.multi_cell(0, 5, clean(paper["abstract"]), fill=True)
        self.ln(6)

    def add_paper(self, number: int, paper: dict, section_color: tuple):
        r, g, b = section_color
        self.set_fill_color(r, g, b)
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 10)
        self.cell(0, 7, clean(f"  [{number}]  {paper['title']}"), fill=True, ln=True)
        self.set_text_color(0, 0, 0)
        self.ln(1)
        self.set_font("Helvetica", "I", 9)
        self.set_text_color(50, 50, 50)
        self.multi_cell(0, 5, clean(f"Authors: {paper['authors']}"))
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(30, 80, 160)
        jy = f"{paper['journal']}  ({paper['year']})" if paper["journal"] else paper["year"]
        self.cell(0, 5, clean(jy), ln=True)
        self.set_text_color(60, 60, 60)
        self.set_font("Helvetica", "", 9)
        cite_line = f"Cited by: {paper['citations']:,}"
        if paper["url"]:
            cite_line += f"  |  URL: {paper['url']}"
        self.multi_cell(0, 5, clean(cite_line))
        self.set_text_color(0, 0, 0)
        self.ln(1)
        self.set_font("Helvetica", "B", 9)
        self.cell(0, 5, "Abstract:", ln=True)
        self.set_font("Helvetica", "", 9)
        self.multi_cell(0, 5, clean(paper["abstract"]))
        self.ln(5)
        self.set_draw_color(200, 200, 200)
        self.set_line_width(0.3)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(5)


def build_network_pdf(focal: dict, doi: str, references: list[dict],
                      citations: list[dict], out_path: str) -> None:
    pdf = NetworkPDF(focal_title=focal["title"], doi=doi)
    pdf.set_margins(18, 20, 18)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    pdf.section_title("Focal Paper")
    pdf.focal_paper_box(focal, doi)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(245, 245, 245)
    pdf.cell(0, 7, clean(
        f"  References retrieved: {len(references)}   |   "
        f"Citing papers retrieved: {len(citations)}"
    ), fill=True, ln=True)
    pdf.ln(4)
    pdf.add_page()
    pdf.section_title(f"Part A -- Papers Cited by This Paper  ({len(references)} papers, sorted by citation count)")
    for i, p in enumerate(references, 1):
        pdf.add_paper(i, p, section_color=(50, 100, 180))
    pdf.add_page()
    pdf.section_title(f"Part B -- Papers Citing This Paper  ({len(citations)} papers, sorted by citation count)")
    for i, p in enumerate(citations, 1):
        pdf.add_paper(i, p, section_color=(160, 60, 40))
    pdf.output(out_path)
    print(f"\nPDF saved to: {os.path.abspath(out_path)}", flush=True)


def run_citation_network(s2_headers: dict):
    """Tool 3: Citation Network."""
    doi_raw = input("Enter DOI (e.g. 10.1017/S0003055421000150): ").strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "https://dx.doi.org/"):
        if doi_raw.startswith(prefix):
            doi_raw = doi_raw[len(prefix):]
            break
    doi = doi_raw.strip()
    if not doi:
        print("No DOI entered.")
        return

    max_str = input("Max papers to retrieve per section [default 300]: ").strip()
    max_results = int(max_str) if max_str.isdigit() else 300

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(script_dir, f"citation_network_{doi.replace('/', '_')}.pdf")

    # 1. Focal paper
    print(f"\nFetching focal paper: DOI:{doi} ...", flush=True)
    raw_focal = fetch_s2_paper(doi, s2_headers)
    if not raw_focal or raw_focal.get("_not_found"):
        print(f"\nError: Paper not found in Semantic Scholar for DOI '{doi}'.")
        print("Check that the DOI is correct and exists in Semantic Scholar.")
        return
    focal = parse_s2_paper(raw_focal)
    paper_id = raw_focal["paperId"]
    if focal["abstract"] == "No abstract available." and focal["doi"]:
        focal["abstract"] = (
            fetch_crossref_abstract(focal["doi"])
            or fetch_openalex_abstract(focal["doi"])
            or focal["abstract"]
        )
    print(f"  Found: {focal['title'][:80]}")
    print(f"  Year: {focal['year']}  |  Citations: {focal['citations']:,}")

    # 2. References
    print(f"\nFetching references (up to {max_results}) ...", flush=True)
    raw_refs, refs_suppressed = fetch_s2_pages(
        f"{BASE_URL_S2}/{paper_id}/references", s2_headers, max_results)
    if refs_suppressed:
        print("  Publisher suppressed references in S2. Falling back to CrossRef ...", flush=True)
        ref_dois = fetch_crossref_references(doi)
        print(f"  Found {len(ref_dois)} reference DOIs in CrossRef. Looking up in S2 ...",
              flush=True)
        references = sorted(batch_lookup_s2(ref_dois[:max_results], s2_headers),
                            key=lambda p: p["citations"], reverse=True)
    else:
        references = sorted([parse_s2_paper(r) for r in raw_refs],
                            key=lambda p: p["citations"], reverse=True)
    print(f"  Retrieved {len(references)} references.")
    enrich_network_abstracts(references)

    # 3. Citations
    print(f"\nFetching citing papers (up to {max_results}) ...", flush=True)
    raw_cits, _ = fetch_s2_pages(
        f"{BASE_URL_S2}/{paper_id}/citations", s2_headers, max_results)
    citations = sorted([parse_s2_paper(c) for c in raw_cits],
                       key=lambda p: p["citations"], reverse=True)
    print(f"  Retrieved {len(citations)} citing papers.")
    enrich_network_abstracts(citations)

    # 4. Build PDF
    print("\nBuilding PDF ...", flush=True)
    build_network_pdf(focal, doi, references, citations, out_path)


# ###########################################################################
#
#  MAIN MENU
#
# ###########################################################################

def main():
    # ---- API key (shared across all tools) ----
    api_key = resolve_s2_api_key()
    s2_headers = make_s2_headers(api_key)
    if api_key:
        print("Semantic Scholar API key: configured.\n", flush=True)
    else:
        print("Continuing without S2 API key (abstracts/citations may be limited).\n",
              flush=True)

    while True:
        print("-" * 60)
        print("  Choose a tool:\n")
        print("  [1]  Journal Update")
        print("       Catch up on the latest publications from the top 20")
        print("       political science journals. Retrieves all articles")
        print("       published in a recent time window (default: past 30")
        print("       days) with abstracts and citation counts.\n")
        print("  [2]  Journal Search")
        print("       Search for specific topics across the top 20 political")
        print("       science journals over the past N years. Useful for")
        print("       literature reviews -- find out what has been published")
        print("       on your research interests (e.g., 'gender, Japanese")
        print("       politics') by searching titles and abstracts.\n")
        print("  [3]  Citation Network")
        print("       Explore the citation neighborhood of a single paper.")
        print("       Given a DOI, retrieves all papers it cites (references)")
        print("       and all papers that cite it (forward citations), sorted")
        print("       by impact. Great for mapping a literature or finding")
        print("       key works related to a paper you are reading.\n")
        print("  [q]  Quit")
        print("-" * 60)
        choice = input("\nEnter choice (1/2/3/q): ").strip().lower()

        if choice == "1":
            print("\n--- Journal Update ---")
            print("Scanning 20 top political science journals for recent articles.")
            print("Output: a PDF report organized by journal, with abstracts,")
            print("author affiliations, and citation counts.\n")
            try:
                run_journal_update(s2_headers)
            except Exception as e:
                print(f"\nError: {e}")
        elif choice == "2":
            print("\n--- Journal Search ---")
            print("Search by keywords across 20 top political science journals.")
            print("You can specify multiple keywords (comma-separated) and choose")
            print("whether ALL or ANY must appear in the title or abstract.")
            print("Output: a PDF report of matching articles grouped by journal.\n")
            try:
                run_journal_search(s2_headers)
            except Exception as e:
                print(f"\nError: {e}")
        elif choice == "3":
            print("\n--- Citation Network ---")
            print("Enter a DOI to map its citation network. The tool retrieves")
            print("(A) papers cited by it and (B) papers that cite it, enriched")
            print("with abstracts and citation counts from multiple sources.")
            print("Output: a PDF report with the focal paper, references, and")
            print("forward citations sorted by citation count.\n")
            try:
                run_citation_network(s2_headers)
            except Exception as e:
                print(f"\nError: {e}")
        elif choice == "q":
            break
        else:
            print("Invalid choice. Please enter 1, 2, 3, or q.")

        print()


if __name__ == "__main__":
    print("=" * 60)
    print("  Political Science Research Toolkit")
    print("  Yifan (Frank) Xu")
    print("  Washington University in St. Louis")
    print("  frank.x@wustl.edu")
    print("=" * 60)
    print()
    main()
    print("Goodbye!")
    input("Press Enter to close...")
