# Scripts index

Single entry point for the deterministic scripts under `scripts/`: which script to use in which situation, and the step that calls it. Each script's `--help` (`python -I scripts/<name>.py --help`) holds its flags, command line, outputs, resume behaviour and checks before re-running.

## Running scripts

- Run from the project root (PowerShell) as `python -I scripts/<name>.py`; `--help` always works with plain `python -I`.
- The run folder comes from `config.py` (`RUN`, or the `RUN` environment variable, else the newest `runs/FY*`).
- Python 3.13 with `google-api-python-client`, `google-auth` and `google-auth-oauthlib` (the sheet), `pypdf`, `openpyxl`, `Pillow` (so `page.images` works on scanned PDFs) and `pymupdf` (renders a page to an image, for tables drawn as graphics); `curl.exe` for downloads.
- The project folder is synced by Google Drive: to put a file back (after a test), write its content anew (an edit, `git checkout`), never copy or move a backup over it: a copy keeps the backup's older modification time, and Drive then syncs the newer test version back over it. Drive also marks folders read-only, which Windows refuses to delete: scripts remove folders with `wf_lib.remove_tree`, which clears the attribute first.
- On Windows, UTF-8 as the system code page (Region → Administrative → Change system locale → "Beta: Use Unicode UTF-8 for worldwide language support"): without it the screener library fails on import and `python -I` scripts fail printing non-ASCII text (`-I` ignores `PYTHONUTF8`).

## Scripts reference

| Script | Use it for | Caller step |
|---|---|---|
| [`run.py`](run.py) | Starting a run, listing its companies, checking what is pending | S1, S7, after S12 |
| [`screens.py`](screens.py) | Running the market screens and the whole-market sweep; building the universe | S2 |
| [`triage.py`](triage.py) | Scoring the universe and cutting gate batches | S3 |
| [`sectors.py`](sectors.py) | Any per-sector computation: sector numbers, focus order and emerging queue, upcoming-theme watches, call log | S4, S5, S6R |
| [`gate_merge.py`](gate_merge.py) | Merging the gate decisions after the batches, and their price watches | S6R |
| [`scr_company.py`](scr_company.py) | Fetching one company's screener data (public mode) | S4, S6, S8, S12 |
| [`exch_company.py`](exch_company.py) | Fetching one company's exchange items (NSE, and BSE where it adds) through the global exchange tools | S4, S6, S8, S11 |
| [`company_docs.py`](company_docs.py) | Downloading a company's filings listed in its saved screener answers | S8 |
| `screener_in.py` (global Screener tool) | Any single screener tool call saved to a file | S2 (through `screens.py`), ad hoc |
| [`facts_check.py`](facts_check.py) | Checking a company's `facts.json` against cached figures | S10 |
| `pdf_text.py` (global PDF tool) | Turning a PDF into text with page markers | S10, other scripts |
| [`thesis.py`](thesis.py) | Registering a company's thesis markers and checking them | S12, S9 |
| [`sheet_write.py`](sheet_write.py) | Writing the listing or allocation to the sheet with read-back; checking an allocation's arithmetic against the caps | S12, S13, S13R, S14 |
| [`sheet_layout.py`](sheet_layout.py) | Changing the sheet to the List + Watchlist layout, or repairing its headers, formulas and formats | manual (with the user's go-ahead) |
| [`kite_holdings.py`](kite_holdings.py) | The holdings: from Kite (to the local copy, the sheet and the run), else the saved copy; alerts on repeated Kite failures | S1, S13 |
| [`google_sheets.py`](google_sheets.py) | Every read and write of the Google Sheet (not run; login via global `get_google_token.py`) | imported |
| [`wf_lib.py`](wf_lib.py) | Shared helpers for the workflow scripts (not run) | imported |
| [`config.py`](config.py) | Every path the scripts use (not run) | imported |
| [`mb_history.py`](mb_history.py) | Fetching long price and valuation history from the chart API | S4 |
| [`reg_orders.py`](reg_orders.py) | Keeping regulatory orders (SEBI's enforcement orders, NSE's investigation circulars) locally as text and searching them by company or promoter name | S6 (news check) |
| `bse_tool.py`, `nse_tool.py` (global exchange tools) | Ad-hoc exchange endpoints, downloads, BSE-only raw items (`exch_company.py` runs their `fetch`) | S10 |
| [`filing_pdf.py`](filing_pdf.py) | Fetching an NSE or BSE filing PDF that company_docs.py didn't download, with a keyword search over its text | S10 |
