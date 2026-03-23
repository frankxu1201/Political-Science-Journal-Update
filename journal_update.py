"""
journal_update.py
-----------------
Auto-generates a monthly update of political science journal articles.

Sources:
  Primary   — CrossRef API  (ISSN-based journal filtering, author affiliations)
  Secondary — Semantic Scholar API  (abstracts, citation counts)

Run with:  python journal_update.py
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
# Top 20 Political Science Journals  (fully customizable)
# Format: "Display Name": ["print-ISSN", "online-ISSN", ...]
# ISSNs are tried in order; first one that returns results is used.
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

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BASE_URL_S2      = "https://api.semanticscholar.org/graph/v1/paper"
CROSSREF_BASE    = "https://api.crossref.org"
CROSSREF_HEADERS = {"User-Agent": "journal_update/1.0 (mailto:frank.x@wustl.edu)"}
RATE_SLEEP       = 1.0    # seconds between S2 API calls
PAGE_SIZE_CR     = 100    # CrossRef items per request
S2_BATCH_SIZE    = 500    # S2 batch API limit

# ---------------------------------------------------------------------------
# Text cleaning  (shared logic from doi_network.py)
# ---------------------------------------------------------------------------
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
    """Fix common formatting artifacts before PDF rendering."""
    if not text:
        return ""
    import html as _html
    text = _html.unescape(text)                        # &amp; → &, &#39; → ', etc.
    text = re.sub(r"\(\s*\)", "", text)                 # empty ()
    text = re.sub(r"\[\s*\]", "", text)                 # empty []
    text = re.sub(r"\s+([.,;:!?\)\]])", r"\1", text)    # space before punctuation
    text = re.sub(r"([\(\[])\s+", r"\1", text)          # space after opening bracket
    text = re.sub(r"([,;:!?])([A-Za-z])", r"\1 \2", text)   # missing space after punct (not period — breaks e.g./i.e./U.S.)
    text = re.sub(r"(?<=[a-z]{2})\.([A-Z])", r". \1", text)  # end-of-sentence period (2+ lowercase before .) — won't break U.S./e.g.
    text = re.sub(r"[ \t]+", " ", text)                 # collapse spaces
    lines = [line.strip() for line in text.split("\n")]
    text = "\n".join(line for line in lines)
    text = re.sub(r"\n{3,}", "\n\n", text)              # collapse blank lines
    return text.strip()


def protect_line_breaks(text: str) -> str:
    """Insert non-breaking spaces (\xa0) to prevent awkward PDF line breaks.

    fpdf's multi_cell splits ONLY on regular spaces (' ').  \xa0 is a valid
    latin-1 character that fpdf treats as a normal printable glyph, so it
    keeps the surrounding tokens on the same line.
    """
    nbsp = "\xa0"

    # 1. Keep short parenthetical expressions together  (b = 1,001; n = 1,266)
    def _protect_parens(m: re.Match) -> str:
        inner = m.group(0)
        if len(inner) <= 55:
            return inner.replace(" ", nbsp)
        return inner
    text = re.sub(r"\([^)]{1,55}\)", _protect_parens, text)

    # 2. Statistical notation:  n = 1,266   p < 0.05   b = 1,001
    #    Glue  letter =/</>/≤/≥ number  together
    text = re.sub(
        r"(?<=[A-Za-z]) (=|<|>|<=|>=) (\d)",
        lambda m: nbsp + m.group(1) + nbsp + m.group(2),
        text,
    )

    # 3. Prevent orphaned prepositions / articles at the END of a line.
    #    "the idea of something" → "the idea of\xa0something"
    #    Only glue a short word (2-3 chars) to the NEXT word.
    text = re.sub(
        r"\b(of|in|on|at|to|by|or|an|as|is|it|if|so|no|do|up|we|vs)\s+(\S)",
        lambda m: m.group(1) + nbsp + m.group(2),
        text,
        flags=re.IGNORECASE,
    )

    # 4. Keep "e.g." / "i.e." / "cf." glued to what follows
    text = re.sub(r"(e\.g\.|i\.e\.|cf\.|vs\.) ", r"\1" + nbsp, text)

    return text


def clean(text: str) -> str:
    """Normalize text, protect line breaks, then make it safe for latin-1 PDF output."""
    if not text:
        return ""
    text = normalize_text(text)
    text = protect_line_breaks(text)
    for src, dst in REPLACEMENTS.items():
        text = text.replace(src, dst)
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return text.encode("latin-1", errors="replace").decode("latin-1")


# ---------------------------------------------------------------------------
# Generic HTTP helper  (shared logic from doi_network.py)
# ---------------------------------------------------------------------------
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
    """Return the S2 API key: use hardcoded value if present, else prompt user."""
    key = SEMANTIC_SCHOLAR_API_KEY.strip()
    if key:
        return key
    print("No Semantic Scholar API key found in script.")
    print("  You can get a free key at: https://www.semanticscholar.org/product/api")
    print("  Tip: paste your key into SEMANTIC_SCHOLAR_API_KEY near the top of this script")
    print("       so you won't be prompted again.\n")
    key = input("Enter Semantic Scholar API key (or press Enter to skip — slower, may hit rate limits): ").strip()
    return key


def make_s2_headers(api_key: str) -> dict:
    return {"x-api-key": api_key} if api_key else {}


# ---------------------------------------------------------------------------
# Date helpers
# ---------------------------------------------------------------------------
def compute_date_range(days_back: int = 30) -> tuple[str, str]:
    """Return (start_date, end_date) as 'YYYY-MM-DD' strings."""
    end   = date.today()
    start = end - timedelta(days=days_back)
    return start.isoformat(), end.isoformat()


# ---------------------------------------------------------------------------
# CrossRef — journal article search
# ---------------------------------------------------------------------------
def strip_jats(text: str) -> str:
    """Remove JATS XML tags, preserving paragraph/block boundaries as newlines."""
    import html as _html
    text = _html.unescape(text)                         # &amp; → &, &#x2019; → '
    # 1. Replace block-level tags with newline
    text = re.sub(r"</?(jats:)?(p|sec|title|body|abstract|list|list-item)\s*/?>",
                  "\n", text, flags=re.IGNORECASE)
    # 2. Replace remaining tags with a space (e.g. <italic>, <bold>, <sup>)
    text = re.sub(r"<[^>]+>", " ", text)
    # 3. Collapse multiple spaces / blank lines
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]*\n+", "\n\n", text)
    # 4. Drop leading "Abstract" label
    text = re.sub(r"^\s*Abstract\s*", "", text, flags=re.IGNORECASE)
    return text.strip()


def fetch_crossref_journal(issn: str, start_date: str, end_date: str,
                           max_results: int = 200) -> list[dict]:
    """Fetch recent journal-article works from CrossRef for a given ISSN."""
    url = f"{CROSSREF_BASE}/journals/{issn}/works"
    params = {
        "filter": (
            f"from-pub-date:{start_date},"
            f"until-pub-date:{end_date},"
            "type:journal-article"
        ),
        "select": (
            "DOI,title,author,published,published-print,published-online,"
            "container-title,abstract,URL,type"
        ),
        "rows":  min(PAGE_SIZE_CR, max_results),
        "offset": 0,
        "sort":  "published",
        "order": "desc",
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


def _best_pub_date(item: dict) -> str:
    """Extract the best available publication date string from a CrossRef work."""
    for key in ("published", "published-online", "published-print"):
        pub = item.get(key)
        if pub:
            dp = pub.get("date-parts", [[]])[0]
            if dp:
                parts = [str(x) for x in dp if x is not None]
                return "-".join(parts)
    return ""


def parse_crossref_work(item: dict) -> dict:
    """Parse a CrossRef work item into a normalised article dict."""
    title_list = item.get("title") or []
    title = title_list[0] if title_list else "Untitled"

    # Authors + affiliations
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
    affiliations_str = "; ".join(aff_strings)  # may be empty

    doi = (item.get("DOI") or "").lower()
    url = item.get("URL") or (f"https://doi.org/{doi}" if doi else "")

    raw_abstract = item.get("abstract", "")
    abstract     = strip_jats(raw_abstract) if raw_abstract else "No abstract available."

    return {
        "title":        title,
        "authors":      authors_str,
        "affiliations": affiliations_str,
        "doi":          doi,
        "url":          url,
        "abstract":     abstract,
        "pub_date":     _best_pub_date(item),
        "citations":    0,   # filled by S2 enrichment
    }


# ---------------------------------------------------------------------------
# OpenAlex — abstract fallback  (from doi_network.py)
# ---------------------------------------------------------------------------
def fetch_openalex_abstract(doi: str) -> str:
    """Try OpenAlex API for abstract (stored as inverted index)."""
    try:
        r = requests.get(
            f"https://api.openalex.org/works/doi:{doi}",
            headers=CROSSREF_HEADERS,
            timeout=10,
        )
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


def fetch_s2_abstract_by_title(title: str, s2_headers: dict) -> str:
    """Search S2 by title as fallback — sometimes has abstracts that DOI lookup misses."""
    try:
        # Use first ~10 significant words of the title as query
        words = re.sub(r"[^a-zA-Z0-9\s]", "", title).split()
        query = " ".join(words[:10])
        r = requests.get(
            f"{BASE_URL_S2}/search",
            params={"query": query, "fields": "title,abstract", "limit": 3},
            headers=s2_headers,
            timeout=15,
        )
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


def fill_missing_abstracts(articles: list[dict], s2_headers: dict) -> None:
    """Multi-source fallback for articles still missing abstracts.
    Order: OpenAlex (inverted index) → S2 title search."""
    missing = [a for a in articles if a["abstract"] == "No abstract available." and a["doi"]]
    if not missing:
        return
    print(f"    Fetching {len(missing)} missing abstract(s) from OpenAlex / S2 title search ...",
          flush=True)
    found = 0
    for a in missing:
        # 1. OpenAlex inverted index
        abstract = fetch_openalex_abstract(a["doi"])
        time.sleep(0.3)
        # 2. S2 title search
        if not abstract:
            abstract = fetch_s2_abstract_by_title(a["title"], s2_headers)
            time.sleep(RATE_SLEEP)
        if abstract:
            a["abstract"] = abstract
            found += 1
    still_missing = len(missing) - found
    if still_missing:
        print(f"    {still_missing} article(s) still without abstract "
              "(publisher does not share abstracts with metadata services).", flush=True)


# ---------------------------------------------------------------------------
# Semantic Scholar — batch enrichment (adapted from doi_network.py)
# ---------------------------------------------------------------------------
def batch_enrich_s2(articles: list[dict], headers: dict) -> None:
    """
    Enrich article list in-place with S2 citation counts and better abstracts.
    Uses the S2 batch paper lookup endpoint.
    """
    doi_map = {a["doi"]: a for a in articles if a["doi"]}
    if not doi_map:
        return

    fields = "abstract,tldr,citationCount,externalIds"
    dois   = list(doi_map.keys())

    for i in range(0, len(dois), S2_BATCH_SIZE):
        chunk = [f"DOI:{d}" for d in dois[i : i + S2_BATCH_SIZE]]
        try:
            r = requests.post(
                f"{BASE_URL_S2}/batch",
                params={"fields": fields},
                headers=headers,
                json={"ids": chunk},
                timeout=30,
            )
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
                # Use S2 abstract only if CrossRef didn't provide one
                if art["abstract"] == "No abstract available.":
                    s2_abs = p.get("abstract") or ""
                    tldr   = (p.get("tldr") or {}).get("text", "") \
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


# ---------------------------------------------------------------------------
# Orchestration — fetch all journals
# ---------------------------------------------------------------------------
def fetch_all_journals(start_date: str, end_date: str,
                       s2_headers: dict) -> dict[str, list[dict]]:
    """Return {journal_name: [article_dict, ...]} for all configured journals."""
    results = {}
    for jname, issns in JOURNALS.items():
        print(f"  {jname} ...", flush=True)
        raw_items = []

        # Try each ISSN until we get results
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

        articles = [parse_crossref_work(it) for it in raw_items]
        print(f"    Enriching with Semantic Scholar ...", flush=True)
        batch_enrich_s2(articles, s2_headers)
        fill_missing_abstracts(articles, s2_headers)
        results[jname] = articles

    return results


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
class JournalUpdatePDF(FPDF):
    def __init__(self, start_date: str, end_date: str):
        super().__init__()
        self._start   = start_date
        self._end     = end_date
        self._journal = ""   # updated per section for header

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

    # ---- Cover page ----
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

        # Summary table header
        self.set_font("Helvetica", "B", 11)
        self.set_fill_color(30, 80, 160)
        self.set_text_color(255, 255, 255)
        self.cell(0, 9, clean("  Journal Summary"), fill=True, ln=True)
        self.ln(2)

        # Summary rows
        self.set_text_color(0, 0, 0)
        fill = False
        for jname, count in summary.items():
            self.set_fill_color(240, 245, 255) if fill else self.set_fill_color(252, 252, 255)
            self.set_font("Helvetica", "", 9)
            count_label = str(count) if count > 0 else "—"
            self.cell(155, 6, clean(f"  {jname}"), fill=True)
            self.cell(0,   6, clean(count_label), align="R", fill=True, ln=True)
            fill = not fill

        self.ln(6)
        total = sum(summary.values())
        self.set_font("Helvetica", "B", 10)
        self.set_fill_color(220, 230, 245)
        self.cell(0, 7, clean(f"  Total articles retrieved: {total}"), fill=True, ln=True)

        self.ln(8)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 100, 100)
        self.multi_cell(
            0, 5,
            clean("Sources: CrossRef (journal data, author affiliations)  +  "
                  "Semantic Scholar API (abstracts, citation counts)"),
            align="C",
        )
        self.set_text_color(0, 0, 0)

    # ---- Journal section header (starts a new page) ----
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

    # ---- Individual article entry ----
    def add_article(self, number: int, article: dict):
        # Title bar
        self.set_fill_color(225, 233, 248)
        self.set_font("Helvetica", "B", 10)
        self.set_text_color(20, 50, 120)
        self.multi_cell(0, 7, clean(f"  [{number}]  {article['title']}"), fill=True)
        self.set_text_color(0, 0, 0)
        self.ln(1)

        # Authors / affiliations
        self.set_font("Helvetica", "I", 9)
        self.set_text_color(50, 50, 50)
        if article["affiliations"]:
            self.multi_cell(0, 5, clean(f"Authors: {article['affiliations']}"))
        else:
            self.multi_cell(0, 5, clean(f"Authors: {article['authors']}"))

        # Metadata line: date | citations | DOI
        meta_parts = []
        if article["pub_date"]:
            meta_parts.append(f"Published: {article['pub_date']}")
        if article["citations"] > 0:
            meta_parts.append(f"Citations: {article['citations']:,}")
        if article["doi"]:
            meta_parts.append(f"DOI: {article['doi']}")
        if meta_parts:
            self.set_font("Helvetica", "B", 9)
            self.set_text_color(30, 80, 160)
            self.multi_cell(0, 5, clean("  |  ".join(meta_parts)))

        # URL (only show if different from bare DOI link)
        bare_doi_url = f"https://doi.org/{article['doi']}" if article["doi"] else ""
        if article["url"] and article["url"].lower() != bare_doi_url.lower():
            self.set_font("Helvetica", "", 8)
            self.set_text_color(0, 100, 180)
            self.multi_cell(0, 5, clean(f"URL: {article['url']}"))

        self.set_text_color(0, 0, 0)
        self.ln(1)

        # Abstract
        self.set_font("Helvetica", "B", 9)
        self.cell(0, 5, "Abstract:", ln=True)
        abstract = article["abstract"]
        if abstract == "No abstract available.":
            self.set_font("Helvetica", "I", 9)
            self.set_text_color(130, 130, 130)
            doi_url = f"https://doi.org/{article['doi']}" if article["doi"] else ""
            note = "Abstract not available via metadata services."
            if doi_url:
                note += f"  View on publisher site: {doi_url}"
            self.multi_cell(0, 5, clean(note))
            self.set_text_color(0, 0, 0)
        else:
            self.set_font("Helvetica", "", 9)
            if len(abstract) > 2500:
                abstract = abstract[:2497] + "..."
            self.multi_cell(0, 5, clean(abstract))
        self.ln(4)

        # Thin divider
        self.set_draw_color(190, 190, 190)
        self.set_line_width(0.2)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(5)


# ---------------------------------------------------------------------------
# PDF builder
# ---------------------------------------------------------------------------
def build_pdf(journal_results: dict[str, list[dict]],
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
            pdf.add_article(i, article)

    pdf.output(out_path)
    print(f"\nPDF saved to:  {os.path.abspath(out_path)}", flush=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    # ---- API key: check hardcoded value, else prompt ----
    api_key = resolve_s2_api_key()
    s2_headers = make_s2_headers(api_key)
    if api_key:
        print("Semantic Scholar API key: configured.\n", flush=True)
    else:
        print("Continuing without S2 API key (abstracts/citations may be limited).\n",
              flush=True)

    days_str  = input("Days back to search [default 30]: ").strip()
    days_back = int(days_str) if days_str.isdigit() else 30

    start_date, end_date = compute_date_range(days_back)
    print(f"\nDate range: {start_date}  to  {end_date}", flush=True)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_path   = os.path.join(script_dir, f"journal_update_{end_date}.pdf")

    print(f"\nFetching articles from {len(JOURNALS)} journals ...\n", flush=True)
    journal_results = fetch_all_journals(start_date, end_date, s2_headers)

    total = sum(len(v) for v in journal_results.values())
    print(f"\nTotal articles retrieved: {total}", flush=True)

    if total == 0:
        print("No articles found. PDF not generated.")
        return

    print("\nBuilding PDF ...", flush=True)
    build_pdf(journal_results, start_date, end_date, out_path)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("  Political Science Journal Update")
    print("  Yifan (Frank) Xu")
    print("  Washington University in St. Louis")
    print("  frank.x@wustl.edu")
    print("=" * 60)
    print()
    while True:
        try:
            main()
        except Exception as e:
            print(f"\nUnexpected error: {e}")
        again = input("\nGenerate another report? (y/n): ").strip().lower()
        if again != "y":
            break
    print("Goodbye!")
    input("Press Enter to close...")
