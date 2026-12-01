"""The holdings, fetched from Kite whenever they are needed (sources/kite.md); data/kite/holdings.csv is the fallback.
--out PATH also writes the holdings (holdings.csv's format) to PATH: Kite's answer, or when Kite fails, data/kite/holdings.csv
  as the latest (prints "KITE FAILED ... using data/kite/holdings.csv fetched <time>"; none saved: "NO FALLBACK", exit 4).
A network, timeout or Cloudflare error is asked again after 30 s and 120 s (a login error is not).
Every Kite attempt is logged in data/kite/fetch_log.json (time, ok, error). When the attempts since the last success are
  3 or more and span 2 hours or more, it prints a line starting "KITE ALERT" (count, first failure, last success, errors):
  tell the user, since the login or credentials may be broken.
--from-sheet PATH writes the sheet's holdings (rows with Qty > 0) to PATH in holdings.csv's
  format, reading nothing from Kite; the sheet unreadable: prints "SHEET NOT READ", writes nothing, exits 2.
Without it: pulls holdings through the official Kite CLI (read-only: sources/kite.md) and writes the same data to two copies:
  - data/kite/: holdings_<YYYY-MM-DD_HHMM>.json (the CLI's answer as is) and holdings.csv (the latest, one row per stock);
  - the sheet's Holdings tab (sheetId 104) through google_sheets.py (the Google API Python client): only the data columns (layout: sources/kite.md).
    Status (F) and the Notes cells (M2 down) are S13's decisions and are never written; only the header M1 gets the fetch time.
    Rows are never deleted (sold => Qty 0).
Kite unavailable: changes nothing except the sheet's Kite-stale column (Q = TRUE on every holding row), prints when each
  copy was last fetched and which is newer, writes the fallback to --out, exits 3.
The sheet unreachable (login, API) or a sheet write fails: the local copy is still saved; prints a line starting "SHEET NOT UPDATED", exits 0.
Also printed: "sold: ...", "new holding ...", "NO FREE ROW ..." (rows 2-100 full).
Usage (from the project root):
  python scripts/kite_holdings.py --out <run>/holdings.csv   fetch from Kite, write local, sheet and PATH (S1, S13)
  python scripts/kite_holdings.py                            fetch from Kite, write local and sheet
  python scripts/kite_holdings.py --from-sheet PATH          the sheet's holdings to PATH, no Kite call
Kite is called through the global read-only Kite wrapper (~/.common-ai/tools/zerodha/kite_wrapper.py), which uses the
  stored config and renews a lapsed session itself.
Overrides (tests): env KITE_EXE (run that exe directly, bypassing the wrapper), SHEETS_STUB (google_sheets.py's stand-in
  for Google); KITE_EXE=<the raw kite.exe> with KITE_CONFIG=<missing file> simulates a lapsed Kite login.
Sheet login, errors and Google's quota retries: google_sheets.py.
"""
import argparse, csv, datetime as dt, json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from google_sheets import SHEET, SheetError, sheet_get, sheets_call  # noqa: E402

# The global read-only Kite wrapper (it adds the stored config and renews the session itself); KITE_EXE runs that exe instead.
KITE_WRAPPER = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'zerodha', 'kite_wrapper.py')
KITE_CMD = [os.environ['KITE_EXE']] if os.environ.get('KITE_EXE') else [sys.executable, KITE_WRAPPER]
TAB = 'Holdings'
FIRST, LAST = 2, 100            # rows with pre-filled formulas
HDR, HDR_TEXT = 'M1', 'Notes · Kite fetched '      # Notes header cell carries the fetch time: "Notes · Kite fetched YYYY-MM-DD HH:MM"
OLD_STAMP = 'T1:U1'     # old home of the stamp (label, value); read as a fallback for one transition, then cleared
STAMP_RE = re.compile(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}')
OUT = os.path.join('data', 'kite')
LATEST = os.path.join(OUT, 'holdings.csv')
MARKET = os.path.join('data', 'market')   # NSE's equity lists (EQUITY_L_<date>.csv, SME_EQUITY_L_<date>.csv)
FIELDS = ['sym', 'isin', 'name', 'qty', 'avg_cost', 'last_price', 'google_code', 'screener_url', 'fetched_at']
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def sheet_put(data):  # data: [(range, [[...]])], RAW so tickers, codes and dates stay as sent
    body = {'valueInputOption': 'RAW', 'data': [{'range': f'{TAB}!{a}', 'values': v} for a, v in data]}
    sheets_call('values.batchUpdate', body=body)


def col(vals, i):  # column i of a 2-D answer, padded to rows FIRST..LAST
    out = [(r[i] if i < len(r) else '') for r in vals]
    return out + [''] * (LAST - FIRST + 1 - len(out))


def read_tab():
    """Sheet holdings rows {row: {...}} and the Kite-fetched stamp."""
    v, hdr, old = sheet_get([f'{TAB}!A{FIRST}:Z{LAST}', f'{TAB}!{HDR}', f'{TAB}!{OLD_STAMP}'])
    idx = {k: ord(k) - 65 for k in 'BCDNOPQVZ'}
    cols = {k: col(v, i) for k, i in idx.items()}
    rows = {}
    for n in range(LAST - FIRST + 1):
        rows[FIRST + n] = {k: cols[k][n] for k in idx}
    m = STAMP_RE.search(str(hdr[0][0])) if hdr and hdr[0] else None
    if m:
        return rows, m.group(0)
    o = old[0][1] if old and len(old[0]) > 1 else ''   # transition: the old U1 stamp
    return rows, (str(o) if STAMP_RE.fullmatch(str(o)) else '')


def last_local():
    try:
        with open(LATEST, encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
        return rows, (rows[0]['fetched_at'] if rows else '')
    except FileNotFoundError:
        return [], ''


TRANSIENT = re.compile(r'cloudflare|timeout|timed out|network|connection|temporar|unavailable|5\d\d|rate', re.I)
TRANSIENT_WAITS = (30, 120)
FETCH_LOG = os.path.join(OUT, 'fetch_log.json')
ALERT_TRIES, ALERT_SPAN_H = 3, 2


def log_attempt(ok, err=None):
    """Record a Kite attempt; return an alert line when failures since the last success are many and spread out."""
    try:
        with open(FETCH_LOG, encoding='utf-8-sig') as f:
            log = json.load(f)
    except FileNotFoundError:
        log = []
    except ValueError:  # unreadable: keep it aside rather than lose the history
        os.replace(FETCH_LOG, FETCH_LOG + '.bad')
        log = []
    now = dt.datetime.now(IST)
    log.append({'at': now.strftime('%Y-%m-%d %H:%M:%S'), 'ok': ok,
                **({} if ok else {'error': f'{err.get("type", "error")}: {str(err.get("message"))[:160]}'})})
    log = log[-200:]
    os.makedirs(OUT, exist_ok=True)
    with open(FETCH_LOG, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    if ok:
        return None
    last_ok = next((e['at'] for e in reversed(log) if e['ok']), None)
    fails = [e for e in log if not e['ok'] and (last_ok is None or e['at'] > last_ok)]
    first = dt.datetime.strptime(fails[0]['at'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=IST)
    if len(fails) >= ALERT_TRIES and now - first >= dt.timedelta(hours=ALERT_SPAN_H):
        errs = sorted({e['error'] for e in fails})
        return (f'KITE ALERT: {len(fails)} failed Kite fetches since {fails[0]["at"]} (last success {last_ok or "none logged"}); '
                f'errors: {"; ".join(errs)}. Tell the user: the Kite login or credentials may be broken.')
    return None


def write_rows(path, rows):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def kite(*args):
    try:
        r = subprocess.run([*KITE_CMD, '--json', *args], capture_output=True, text=True, encoding='utf-8')
    except OSError as e:
        return None, {'type': 'CLI missing', 'message': f'kite CLI not found at {KITE_CMD[-1]}: {e}'}
    try:
        data = json.loads(r.stdout)
    except ValueError:
        data = None
    if r.returncode != 0 or data is None or (isinstance(data, dict) and data.get('ok') is False):
        err = data.get('error', {}) if isinstance(data, dict) else {'message': (r.stdout or r.stderr).strip()[:200]}
        return None, err
    return data, None


def compare(local_stamp, sheet_stamp, sheet_err):
    s = f'local data/kite/holdings.csv fetched {local_stamp or "never"}; '
    if sheet_err:
        return s + f'sheet not readable ({sheet_err})', 'local'
    s += f'sheet Holdings tab fetched {sheet_stamp or "never (no Kite fetched stamp)"}; '
    newer = 'sheet' if sheet_stamp and sheet_stamp > local_stamp else 'local'
    if local_stamp and local_stamp == sheet_stamp:
        return s + 'both the same fetch', 'local'
    return s + f'newer: {newer}', newer


# ---------- --from-sheet: the sheet's holdings, without Kite ----------
def from_sheet(path):
    try:
        srows, sstamp = read_tab()
    except SheetError as e:
        print(f'SHEET NOT READ ({e}); nothing written')
        return 2
    out = []
    for r in srows.values():
        if not r['Z'] or r['C'] in ('', 0):
            continue  # empty or sold row
        code = str(r['N'])
        out.append({'sym': r['Z'], 'isin': r['V'],
                    'name': r['B'], 'qty': r['C'], 'avg_cost': r['D'], 'last_price': r['P'],
                    'google_code': code, 'screener_url': r['O'], 'fetched_at': sstamp})
    if not out:
        print('no holdings on the sheet; nothing written')
        return 1
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction='ignore')
        w.writeheader()
        w.writerows(out)
    print(f'{len(out)} holdings from the sheet (Kite fetched {sstamp or "never"}) written to {path}')
    return 0


# ---------- names and codes ----------
def data_tab():
    """Data tab's ticker -> (google code, screener url, name), as S12 wrote them."""
    v, = sheet_get(['Data!A2:D300'])
    return {r[0]: (r[1] if len(r) > 1 else '', r[2] if len(r) > 2 else '', r[3] if len(r) > 3 else '')
            for r in v if r and r[0]}


def cached_name(sym):
    try:
        with open(os.path.join('data', 'companies', sym, 'scr', 'overview.json'), encoding='utf-8') as f:
            return (json.load(f).get('data') or {}).get('name') or ''
    except (OSError, ValueError):
        return ''


def nse_listed():
    """ISIN -> (NSE symbol, name) from the newest saved NSE mainboard and SME equity lists in data/market/."""
    out = {}
    for pat in ('EQUITY_L_', 'SME_EQUITY_L_'):
        files = sorted(f for f in os.listdir(MARKET) if f.startswith(pat) and f.endswith('.csv'))
        if not files:
            continue
        with open(os.path.join(MARKET, files[-1]), encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                r = {k.strip().replace('_', ' '): (v or '').strip() for k, v in r.items() if k}
                if r.get('ISIN NUMBER') and r.get('SYMBOL'):
                    out.setdefault(r['ISIN NUMBER'], (r['SYMBOL'], r.get('NAME OF COMPANY', '')))
    return out


def identity(h, known, held, listed):
    """(sym, name, google code, screener url) for one Kite holding, without calling Kite: the Holdings tab's row with the
    same ISIN first; else the NSE symbol when the ISIN is in NSE's equity lists, else the BSE code (a BSE instrument_token
    is the scrip code shifted left 8 bits); name, code and URL from the Data tab, screener's cache or NSE's list."""
    isin = h.get('isin') or ''
    r = held.get(isin) if isin else None
    if r and r['Z'] and r['N'] and r['O'] and r['B']:
        return str(r['Z']), r['B'], r['N'], r['O']
    nsym, lname = listed.get(isin, ('', ''))
    sym = nsym or str(int(h['instrument_token']) >> 8)
    g, u, n = known.get(sym, ('', '', ''))
    g = g or (f'NSE:{sym}' if nsym else f'BOM:{sym}')
    u = u or f'https://www.screener.in/company/{sym}/consolidated/'
    return sym, n or cached_name(sym) or lname or h['tradingsymbol'], g, u


# ---------- sheet sync ----------
def fill_identity(rows, data):
    """Ticker, name, Google code and screener URL for each row (identity()); no Kite call."""
    by_sym = {h['tradingsymbol']: h for h in data}
    try:
        known = data_tab()
        held = {r['V']: r for r in read_tab()[0].values() if r['V']}
    except SheetError:
        known, held = {}, {}
    listed = nse_listed()
    for row in rows:
        sym, name, g, u = identity(by_sym[row['sym']], known, held, listed)
        row.update(sym=sym, name=name, google_code=g, screener_url=u)


def sync_sheet(rows, stamp):
    try:
        sheet, _ = read_tab()
    except SheetError as e:
        return f'SHEET NOT UPDATED (could not read it: {e}); local copy saved'
    free = [r for r, s in sheet.items() if not s['Z']]
    used, writes, notes = set(), [], []
    for row in rows:
        r = next((n for n, s in sheet.items() if n not in used and s['V'] and s['V'] == row['isin']), None)
        if r is None:
            r = next((n for n, s in sheet.items() if n not in used and s['Z'] == row['sym']
                      and (not s['V'] or not row['isin'])), None)
        if r is None:
            if not free:
                notes.append(f'NO FREE ROW for {row["sym"]} (rows {FIRST}-{LAST} full); not written')
                continue
            r = free.pop(0)
            notes.append(f'new holding {row["sym"]} added at row {r} (status/notes for S13)')
        elif sheet[r]['Z'] != row['sym']:
            notes.append(f'row {r}: ticker {sheet[r]["Z"]} -> {row["sym"]} (same ISIN {row["isin"]})')
        used.add(r)
        name, g, u = row['name'], row['google_code'], row['screener_url']
        writes += [(f'B{r}:D{r}', [[name, row['qty'], row['avg_cost']]]),
                   (f'N{r}:Q{r}', [[g, u, row['last_price'], False]]),
                   (f'V{r}', [[row['isin'] or sheet[r]['V']]]), (f'Z{r}', [[row['sym']]])]
    for n, s in sheet.items():
        if s['Z'] and n not in used:
            if s['C'] not in (0, '0'):
                notes.append(f'sold: {s["Z"]} (row {n}) Qty set to 0; S13 removes the row')
            writes += [(f'C{n}', [[0]]), (f'Q{n}', [[False]])]
    writes += [(HDR, [[HDR_TEXT + stamp]])]
    try:
        old, = sheet_get([f'{TAB}!{OLD_STAMP}'])
        if any(c != '' for r in old for c in r):   # clear the old stamp cells once
            writes += [(OLD_STAMP, [['', '']])]
        sheet_put(writes)
        after, astamp = read_tab()
    except SheetError as e:
        return '\n'.join(notes + [f'SHEET NOT UPDATED (write failed: {e}); local copy saved'])
    bad = []
    for row in rows:
        r = next((n for n, s in after.items() if s['Z'] == row['sym']), None)
        if r is None or float(after[r]['C']) != float(row['qty']) or abs(float(after[r]['D']) - float(row['avg_cost'])) > 1e-6:
            bad.append(row['sym'])
    if astamp != stamp:
        bad.append(f'stamp {astamp!r}')
    status = f'SHEET CHECK FAILED for {bad}' if bad else f'sheet Holdings tab updated and read back ({len(rows)} holdings, Kite fetched {stamp} in {HDR})'
    return '\n'.join(notes + [status])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--from-sheet', metavar='PATH', help="no Kite: write the sheet's holdings to PATH")
    ap.add_argument('--out', metavar='PATH', help='also write the holdings to PATH (Kite, else data/kite/holdings.csv)')
    a = ap.parse_args()
    if a.from_sheet:
        return from_sheet(a.from_sheet)

    data, err = kite('portfolio', 'holdings')
    for wait in TRANSIENT_WAITS:  # network or Cloudflare trouble: wait and ask again; a login error is never retried
        if not (err and TRANSIENT.search(f'{err.get("type", "")} {err.get("message", "")}')):
            break
        print(f'Kite: {err.get("type", "error")}; asking again in {wait} s')
        time.sleep(wait)
        data, err = kite('portfolio', 'holdings')
    if err or not isinstance(data, list):
        err = err or {'message': 'unexpected answer'}
        print(f'Kite not available ({err.get("type", "error")}: {err.get("message")}); nothing fetched')
        alert = log_attempt(False, err)
        lrows, lstamp = last_local()
        if a.out:
            if lrows:
                write_rows(a.out, lrows)
                print(f'KITE FAILED: using data/kite/holdings.csv fetched {lstamp} as the latest; written to {a.out}')
            else:
                print('NO FALLBACK: data/kite/holdings.csv is missing; nothing written to ' + a.out)
        if alert:
            print(alert)
        try:
            sheet, sstamp = read_tab()
            stale = [(f'Q{n}', [[True]]) for n, s in sheet.items() if s['Z']]
            if stale:
                sheet_put(stale)
            print(compare(lstamp, sstamp, None)[0])
            print(f'sheet: Kite stale (Q) set TRUE on {len(stale)} holding rows; nothing else written')
        except SheetError as e:
            print(compare(lstamp, '', str(e))[0])
            print('SHEET NOT UPDATED (Kite stale not set)')
        return 4 if a.out and not lrows else 3

    log_attempt(True)
    now = dt.datetime.now(IST)
    stamp = now.strftime('%Y-%m-%d %H:%M')
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f'holdings_{now:%Y-%m-%d_%H%M}.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)

    rows, odd = [], []
    for h in data:
        parts = {'t1': h.get('t1_quantity') or 0, 'collateral': h.get('collateral_quantity') or 0,
                 'mtf': (h.get('mtf') or {}).get('quantity') or 0}
        if any(parts.values()):  # never seen yet: check against Kite web once, then record the rule in sources/kite.md
            odd.append(f'{h["tradingsymbol"]} {parts}')
        rows.append({'sym': h['tradingsymbol'], 'isin': h.get('isin'), 'name': '',
                     'qty': h['quantity'] + sum(parts.values()), 'avg_cost': h.get('average_price'),
                     'last_price': h.get('last_price'), 'google_code': '', 'screener_url': '', 'fetched_at': stamp})
    fill_identity(rows, data)
    sheet_msg = sync_sheet(rows, stamp)
    write_rows(LATEST, rows)
    print(f'{len(rows)} holdings saved to {LATEST} (Kite fetched {stamp})')
    if a.out:
        write_rows(a.out, [r for r in rows if float(r['qty'] or 0) > 0])
        print(f'written to {a.out}')
    print(sheet_msg)
    if odd:
        print('CHECK: T+1/collateral/MTF quantities added to qty; confirm against Kite web: ' + '; '.join(odd))
    return 0


if __name__ == '__main__':
    sys.exit(main())
