# polisci-toolkit

*a one-stop tool for political science literature research*

A Python script that bundles three research tools into a single interactive menu:

1. **Journal Update** -- catch up on the latest publications
2. **Journal Search** -- find papers on specific topics
3. **Citation Network** -- map the references and citations of any paper

All three tools produce formatted PDF reports with abstracts, author affiliations, and citation counts, drawn from multiple open data sources.

---

## Tools

### [1] Journal Update

*What came out this month?*

Scans 20 top political science journals for articles published in a recent time window (default: past 30 days). Use this to stay current with the literature without manually checking each journal's table of contents.

**Output:** A PDF report with a cover-page summary table and per-journal sections. Each article entry includes title, authors, affiliations, publication date, DOI, citation count, and abstract.

### [2] Journal Search

*Has anyone published on my topic?*

Searches across the same 20 journals for articles matching your keywords over the past N years (default: 10). You provide comma-separated keywords (e.g., `gender, Japanese politics`) and choose whether ALL or ANY must appear in the title or abstract.

This is useful for scoping a literature review, checking whether a research idea has already been explored, or finding empirical work on a specific topic in top journals.

**Output:** A PDF report of matching articles grouped by journal, with the same metadata as Journal Update.

### [3] Citation Network

*What should I read next?*

Given a paper's DOI, retrieves (A) all papers it cites and (B) all papers that cite it, sorted by citation count. This helps you map a literature quickly -- start from one key paper and discover the most influential works in its neighborhood.

**Output:** A PDF report with the focal paper's full metadata, followed by two sections (references and forward citations), each entry with title, authors, journal, year, citation count, and abstract.

---

## Data Sources

All data comes from free, public APIs -- no web scraping or paywalled access required.

| Layer | Source | What it provides |
|-------|--------|-----------------|
| Primary | CrossRef API | Article discovery (ISSN-based), author names, affiliations |
| Enrichment | Semantic Scholar API | Abstracts, citation counts, auto-summaries |
| Fallback | OpenAlex API | Abstracts (inverted index reconstruction) |
| Last resort | S2 title search | Abstracts for stubborn cases |

Some publishers (notably University of Chicago Press -- *Journal of Politics*, *JPE*) do not share abstracts with any metadata service. For these articles, the PDF links directly to the publisher page.

---

## Journals Covered

The default list includes 20 journals (fully customizable -- edit the `JOURNALS` dict in the script):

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

- A **Semantic Scholar API key** (free, optional) -- [get one here](https://www.semanticscholar.org/product/api)
  - Without a key the script still works, but abstract/citation enrichment is slower and more rate-limited
  - CrossRef and OpenAlex do not require keys

---

## Usage

1. Open a terminal and run:

```bash
python polisci_toolkit.py
```

2. The script prompts for your Semantic Scholar API key once at startup (or reads it from the script if you've pasted it in).

3. Choose a tool from the menu:

```
============================================================
  Political Science Research Toolkit
  Yifan (Frank) Xu
  Washington University in St. Louis
  frank.x@wustl.edu
============================================================

------------------------------------------------------------
  Choose a tool:

  [1]  Journal Update
       Catch up on the latest publications from the top 20
       political science journals.

  [2]  Journal Search
       Search for specific topics across the top 20 political
       science journals over the past N years.

  [3]  Citation Network
       Explore the citation neighborhood of a single paper.

  [q]  Quit
------------------------------------------------------------

Enter choice (1/2/3/q):
```

4. Follow the prompts for your chosen tool. Each tool will ask for its specific inputs:

   - **Journal Update:** number of days back (default 30)
   - **Journal Search:** keywords (comma-separated), match mode (all/any), years back (default 10)
   - **Citation Network:** DOI, max papers per section (default 300)

5. The PDF is saved in the **same folder as the script**, named automatically:

```
journal_update_2026-03-26.pdf
journal_search_gender_Japanesepolitics_2026-03-26.pdf
citation_network_10.1017_S0003055421000150.pdf
```

6. After each run, the menu reappears so you can use another tool or quit.

**Tip:** To skip the API key prompt every time, paste your key directly into the script:

```python
SEMANTIC_SCHOLAR_API_KEY = "your_key_here"
```

---

## Output Examples

### Journal Update

```
--- Journal Update ---
Days back to search [default 30]: 30

Date range: 2026-02-24  to  2026-03-26

Fetching articles from 20 journals ...

  American Political Science Review ...
    ISSN 0003-0554: 12 article(s) found
    Enriching with Semantic Scholar ...
  Journal of Politics ...
    ISSN 0022-3816: 15 article(s) found
    Enriching with Semantic Scholar ...
    Fetching 15 missing abstract(s) from OpenAlex / S2 ...
  ...

Total articles retrieved: 142

Building PDF ...
PDF saved to: C:\Users\...\journal_update_2026-03-26.pdf
```

### Journal Search

```
--- Journal Search ---
Enter search keywords (comma-separated): gender, Japanese politics
Match mode — 'all' or 'any' [default: all]: all
Years to search back [default: 10]: 10

Searching 20 journals for: gender, Japanese politics ...

  American Political Science Review ...
    ISSN 0003-0554: 28 candidate(s) from CrossRef
    Enriching with Semantic Scholar ...
    3 article(s) match keywords in title/abstract
  ...

Total matching articles: 17

Building PDF ...
PDF saved to: C:\Users\...\journal_search_gender_Japanesepolitics_2026-03-26.pdf
```

### Citation Network

```
--- Citation Network ---
Enter DOI: 10.1177/0022002715603097
Max papers to retrieve per section [default 300]: 300

Fetching focal paper ...
  Found: When Security Dominates the Agenda
  Year: 2016  |  Citations: 47

Fetching references (up to 300) ...
  Retrieved 65 references.

Fetching citing papers (up to 300) ...
  Retrieved 47 citing papers.

Building PDF ...
PDF saved to: C:\Users\...\citation_network_10.1177_0022002715603097.pdf
```

---

## PDF Formatting

The script includes several text-processing steps to ensure clean PDF output:

- **JATS XML stripping** -- CrossRef abstracts often contain XML markup; block tags become paragraph breaks, inline tags are removed cleanly
- **HTML entity decoding** -- `&amp;`, `&#39;`, etc. are converted to readable characters
- **Formatting cleanup** -- removes empty parentheses, fixes spacing around punctuation, collapses extra whitespace
- **Line-break protection** -- uses non-breaking spaces to prevent awkward PDF wrapping (e.g., keeps `n = 1,266` together, prevents orphaned prepositions)

---

## Notes

- The script respects API rate limits automatically (Semantic Scholar: ~1 req/sec; CrossRef: ~0.4 sec; OpenAlex: 0.3 sec between calls)
- **Journal Update** typically takes 3-8 minutes for 20 journals over a 30-day window
- **Journal Search** takes longer (5-15 minutes) because it enriches abstracts before filtering, and searches across 10 years of data
- **Citation Network** runtime depends on how many references/citations the paper has -- usually 2-5 minutes
- All data comes from free, public APIs; no web scraping or authentication beyond the optional S2 key
- The three original standalone scripts (`journal_update.py`, `journal_search.py`, `doi_network.py`) still work independently if preferred

---

## Author

**Yifan (Frank) Xu**

Washington University in St. Louis

frank.x@wustl.edu
