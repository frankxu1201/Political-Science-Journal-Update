# journal-update

*what came out this month?*

A Python script that auto-generates a PDF report of recent articles from top political science journals.

---

## What It Does

Give it a time window, get a PDF.

The script scans 20 political science journals for articles published in the past month (or any custom range) and produces a formatted PDF report containing:

- **Cover page** — summary table listing all journals and article counts
- **Per-journal sections** — each article with title, authors, institutional affiliations, publication date, DOI, citation count, and abstract

**Data sources** work in layers:

| Layer | Source | What it provides |
|-------|--------|-----------------|
| Primary | CrossRef API | Article discovery (ISSN-based), author names, affiliations |
| Enrichment | Semantic Scholar API | Abstracts, citation counts |
| Fallback | OpenAlex API | Abstracts (inverted index reconstruction) |
| Last resort | S2 title search | Abstracts for stubborn cases |

Some publishers (notably University of Chicago Press — *Journal of Politics*, *JPE*) do not share abstracts with any metadata service. For these, the PDF links directly to the publisher page.

---

## Journals Covered

The default list includes 20 journals (fully customizable — edit the `JOURNALS` dict in the script):

| Journal | Journal |
|---------|---------|
| American Political Science Review | International Studies Quarterly |
| American Journal of Political Science | Political Science Quarterly |
| Journal of Politics | Public Opinion Quarterly |
| World Politics | Journal of Conflict Resolution |
| International Organization | International Security |
| British Journal of Political Science | Legislative Studies Quarterly |
| Comparative Politics | Political Theory |
| Comparative Political Studies | Public Administration Review |
| PS: Political Science & Politics | Journal of Political Economy |
| Political Research Quarterly | Politics & Gender |

To add or remove journals, edit the `JOURNALS` dictionary near the top of the script. Each entry maps a display name to one or more ISSNs:

```python
JOURNALS = {
    "American Political Science Review": ["0003-0554", "1537-5943"],
    # add your own ...
}
```

---

## Requirements

- Python 3.10+
- Two packages (the script will tell you if either is missing):

```bash
pip install requests fpdf
```

- A **Semantic Scholar API key** (free, optional) — [get one here](https://www.semanticscholar.org/product/api)
  - Without a key the script still works, but S2 enrichment is slower and more rate-limited
  - CrossRef and OpenAlex do not require keys

---

## Usage

1. Open a terminal and run:

```bash
python journal_update.py
```

2. The script will prompt you interactively:

```
Enter Semantic Scholar API key (or press Enter to skip):
Days back to search [default 30]:
```

3. The PDF is saved in the **same folder as the script**, named automatically:
```
journal_update_2026-03-23.pdf
```

4. After each run, you can choose to generate another report or exit.

**Tip:** To skip the API key prompt every time, paste your key directly into the script:

```python
SEMANTIC_SCHOLAR_API_KEY = "your_key_here"
```

---

## Output Example

```
============================================================
  Political Science Journal Update
  Yifan (Frank) Xu
  Washington University in St. Louis
  frank.x@wustl.edu
============================================================

Semantic Scholar API key: configured.

Days back to search [default 30]: 30

Date range: 2026-02-21  to  2026-03-23

Fetching articles from 20 journals ...

  American Political Science Review ...
    ISSN 0003-0554: 12 article(s) found
    Enriching with Semantic Scholar ...
  American Journal of Political Science ...
    ISSN 0092-5853: 8 article(s) found
    Enriching with Semantic Scholar ...
  Journal of Politics ...
    ISSN 0022-3816: 15 article(s) found
    Enriching with Semantic Scholar ...
    Fetching 15 missing abstract(s) from OpenAlex / S2 title search ...
    15 article(s) still without abstract (publisher does not share abstracts)
  ...

Total articles retrieved: 142

Building PDF ...
PDF saved to: C:\Users\...\journal_update_2026-03-23.pdf
```

---

## PDF Formatting

The script includes several text-processing steps to ensure clean PDF output:

- **JATS XML stripping** — CrossRef abstracts often contain XML markup; block tags become paragraph breaks, inline tags are removed cleanly
- **HTML entity decoding** — `&amp;`, `&#39;`, etc. are converted to readable characters
- **Formatting cleanup** — removes empty parentheses, fixes spacing around punctuation, collapses extra whitespace
- **Line-break protection** — uses non-breaking spaces to prevent awkward PDF wrapping (e.g., keeps `n = 1,266` together, prevents orphaned prepositions)

---

## Notes

- The script respects API rate limits automatically (Semantic Scholar: ~1 req/sec; CrossRef: ~0.4 sec between calls; OpenAlex: 0.3 sec)
- Runtime depends on article volume — typically 3-8 minutes for 20 journals over a 30-day window
- All data comes from free, public APIs; no web scraping or authentication beyond the optional S2 key

---

## Author

**Yifan (Frank) Xu**
Washington University in St. Louis
frank.x@wustl.edu
