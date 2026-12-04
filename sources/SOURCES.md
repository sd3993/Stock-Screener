# Sources index

How to reach each source, and what has already been found about each, so no session re-researches it, with each source's own access rules. Which sources count: `/principles/data_rules.md`.

## Where each item comes from (start here)
| Need | Source | How (no model tokens unless noted) |
|---|---|---|
| Whole-market fields, idea screens (S2) | screener screens (logged in) | `/workflow/s2_screens.md`; `screens.py run` (through `screener_in.py`'s call, logged in), 200-row pages to file; `screens.py build` |
| Statements: 12 years, 13 quarters, both bases | screener public company page | `scr_company.py` → `scr/profit_loss…quarterly` |
| Shareholding by holder category (FIIs, DIIs, public), 12 quarters | screener page | `scr_company.py` → `scr/shareholding` |
| Exchange items: announcements with PDF links, insider trades, filed shareholding pattern per quarter (promoter %, pledge), pledge, SAST Reg 29, corporate actions, results and annual-report filing lists, RPT filings | NSE (and BSE: for BSE-only companies, and BSE's announcements and insider trades for companies on both) | `exch_company.py` → `nse/<item>.json`, `bse/<item>.json` (the global NSE/BSE tools' shared layouts); read with `wf_lib.exch` |
| Annual reports (back to about 2013), transcripts, credit-rating letters, peers, about text | screener page | `scr_company.py` → `scr/documents`, `credit_ratings`, `peers`, `overview` |
| Rating rationales (CRISIL, ICRA, India Ratings, CARE, Acuite, Brickwork, Infomerics, BCRISP) | the agencies, links from screener's credit-rating list | the global stock-ratings tool, through `company_docs.py <SYM> [--ratings-only]` |
| The documents themselves (results, ARs, transcripts, governance) | exchange PDFs | `company_docs.py`; text via `pdf_text.py` |
| BSE-only raw items (quarter list, filed summary, detailed results), ad-hoc endpoints | BSE | Global BSE tool (`/sources/exchanges.md`) |
| Long price, P/E, EPS, market cap history (about 2005 onward, incl. merged/delisted) | screener public chart API | `mb_history.py` |
| Stored price for the sheet (S12) | Kite last traded price (screener's current price where Kite has none) | `sheet_write.py listing` (its `--help`) |
| Official sector evidence (S5): policy releases, budget lines, sector statistics | PIB, ministries, CEA, indiabudget.gov.in | `pib.gov.in`: use the global PIB CLI tool (`pib_tool.py`); NITI Aayog report PDFs, `iea.org`, `indiabudget.gov.in` demand notes (`sbeNN.pdf`), committee reports on sansad.in, and ministry-hosted answer PDFs download with `curl.exe`; CEA's 2026 transmission tables are in PIB's Parliament answers; `mnre.gov.in` and `pmindia.gov.in` answer `curl.exe` (1 Dec 2026); `eparlib.sansad.in` timed out (retry later; Lok Sabha answers also come through PIB); India Ratings rationale pages (`/pressrelease/<id>`) are rendered by JavaScript, but their data comes with `curl.exe` from `https://www.indiaratings.co.in/pressReleases/GetPressreleaseData?pressReleaseId=<id>&issuerconcat=undefined` (JSON: title, issuer, sector, the rationale text as HTML); SEC filings open with WebFetch at www.sec.gov/Archives/... once the accession number is found through EDGAR full-text search. |

## Source references

- [`screener.md`](screener.md) — Main data source: access modes, query conventions and cached answers.
- [`exchanges.md`](exchanges.md) — Direct exchange access (NSE, BSE) for filings and history the main source lacks.
- [`kite.md`](kite.md) — Brokerage account access for holdings, read-only.
- [`sheet.md`](sheet.md) — The outcome store: spreadsheet access, layout and write ownership.
