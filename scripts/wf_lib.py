# Shared helpers for the workflow scripts (run.py, screens.py, sectors.py, thesis.py, sheet_write.py); not run by itself.
# Atomic writes (temp file, then rename), the screener cache (data/companies/<SYM>/scr/<name>.json), industry labels,
# quarter and period names (YYYY-MM, the month a quarter ends: 2026-09 = Jul-Sep 2026, whatever a company's own
# year-end; a period of another length adds its months: 2026-03_12m, 2026-09_6m; built and parsed only here), each
# company's year-ends from its statements, live prices from Kite (the read-only wrapper), and the sheet through
# google_sheets.py (imported only when the sheet is used, so the rest stays standard library only).
import calendar, csv, datetime as dt, io, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import COMPANIES_DIR, run_dir  # noqa: E402,F401

RUN_RE = re.compile(r'^(\d{4})-(03|06|09|12)(_full)?$')
QRE = re.compile(r'^(\d{4})-(03|06|09|12)$')
PERIOD_RE = re.compile(r'^(\d{4})-(0[1-9]|1[0-2])(?:_(\d{1,2})m)?$')
MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
MON_NUM = {m: i for i, m in enumerate(calendar.month_abbr) if m}  # 'Jan' -> 1


def run_quarter(run):
    """The quarter a run folder names (runs/2026-09_full -> 2026-09)."""
    return re.sub(r'_full$', '', os.path.basename(os.path.normpath(run)))


def doc_part(doc, head):
    """A mode's --help from a script docstring: its usage lines plus its '---- <head>' section."""
    parts = doc.split('\n---- ')
    return parts[0] + '\n---- ' + next(p for p in parts[1:] if p.startswith(head))


def nse_equity_rows():
    """Rows of NSE's newest saved mainboard and SME equity lists (data/market/EQUITY_L_<date>.csv, SME_EQUITY_L_<date>.csv),
    keys stripped with '_' read as a space (SYMBOL, NAME OF COMPANY, ISIN NUMBER, ...); [] when none is saved."""
    import csv
    import glob
    out = []
    for pat in ('EQUITY_L_*.csv', 'SME_EQUITY_L_*.csv'):
        files = sorted(glob.glob(os.path.join('data', 'market', pat)))
        if files:
            with open(files[-1], encoding='utf-8-sig') as f:
                out += [{k.strip().replace('_', ' '): (v or '').strip() for k, v in r.items() if k} for r in csv.DictReader(f)]
    return out


def fail(msg, code=1):
    """Print a clear error line and exit non-zero."""
    print(f'ERROR: {msg}', file=sys.stderr, flush=True)
    sys.exit(code)


# ---------- values and dates ----------
def fnum(x):
    """A float, or None (blank, text, NaN)."""
    try:
        v = float(x)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def load(path):
    """The `data` of a saved JSON answer, or None when the file is missing or not JSON."""
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh).get('data')
    except (OSError, ValueError):
        return None


def series(pairs):
    """Chart points [[iso date, value], ...] -> sorted [(date, float)], skipping points without a number."""
    out = []
    for p in pairs or []:
        try:
            v = float(p[1])
            out.append((dt.date.fromisoformat(p[0]), v))
        except (TypeError, ValueError, IndexError):
            pass
    return sorted(out)


def month_end(y, m):
    return dt.date(y, m, calendar.monthrange(y, m)[1])


def add_years(d, n):
    """The same day n years on (29 Feb -> 28 Feb)."""
    try:
        return d.replace(year=d.year + n)
    except ValueError:
        return d.replace(year=d.year + n, day=28)


def parse_period(lbl):
    """'Mar 2015' / 'Mar 2015 15m' / 'Mar 2023 (S) 2m' / '31-MAR-2026' / '2026-03-31' -> (date, months)."""
    if len(lbl) == 10 and lbl[4] == '-' and lbl[:4].isdigit():  # ISO date (exchange items)
        return month_end(int(lbl[:4]), int(lbl[5:7])), 12
    p = [x for x in lbl.replace('-', ' ').split() if x != '(S)']
    if len(p) >= 3 and p[0].isdigit():  # 31 MAR 2026
        return month_end(int(p[2]), MON_NUM[p[1].title()]), 12
    months = int(p[2][:-1]) if len(p) > 2 and p[2].endswith('m') else 12
    return month_end(int(p[1]), MON_NUM[p[0][:3].title()]), months


# ---------- quarters ----------
def q_name(y, m):
    """(2026, 9) -> '2026-09': the quarter ending in month m (3, 6, 9 or 12) of year y."""
    if m not in (3, 6, 9, 12):
        raise ValueError(f'a quarter ends in March, June, September or December, not month {m}')
    return f'{y:04d}-{m:02d}'


def q_parse(q):
    """'2026-09' -> (2026, 9)."""
    m = QRE.match(q or '')
    if not m:
        raise ValueError(f'not a quarter name: {q!r} (YYYY-MM, the month the quarter ends: 03, 06, 09 or 12)')
    return int(m.group(1)), int(m.group(2))


def q_end(q):
    """'2026-09' -> date(2026, 9, 30)."""
    return month_end(*q_parse(q))


def q_of(d):
    """date (any day of a quarter) -> its quarter name, e.g. 2026-08-10 -> '2026-09'."""
    return q_name(d.year, (d.month + 2) // 3 * 3)


def q_of_label(label):
    """screener period label 'Sep 2026' (or '30-SEP-2026') -> '2026-09'."""
    return q_of(parse_period(label)[0])


def q_index(q):
    """A running quarter number, so differences count quarters."""
    y, m = q_parse(q)
    return y * 4 + m // 3


def q_from_index(i):
    """The quarter name of a running quarter number (q_index's inverse)."""
    y, k = divmod(i - 1, 4)
    return q_name(y, 3 * (k + 1))


def period_name(end, months=3):
    """A period by its end date and length: a quarter is its quarter name ('2026-09'); any other length adds its
    months ('2026-03_12m', '2026-09_6m', '2015-12_15m')."""
    return f'{end.year:04d}-{end.month:02d}' + ('' if months == 3 else f'_{months}m')


def period_parse(p):
    """'2026-03_12m' -> (date(2026, 3, 31), 12); '2026-09' -> (date(2026, 9, 30), 3)."""
    m = PERIOD_RE.match(p or '')
    if not m:
        raise ValueError(f'not a period name: {p!r} (YYYY-MM for a quarter, YYYY-MM_<n>m for n months)')
    return month_end(int(m.group(1)), int(m.group(2))), int(m.group(3) or 3)


def year_ends(sym):
    """{year: (end date, months)} of the company's financial years, from its saved screener statements (both bases;
    'Dec 2025', 'Mar 2022 15m', 'Mar 2024 (S)')."""
    out = {}
    d = os.path.join(COMPANIES_DIR, sym, 'scr')
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else ():
        if not f.startswith('profit_loss') or not f.endswith('.json'):
            continue
        for lbl in (load(os.path.join(d, f)) or {}).get('years') or []:
            try:
                e, n = parse_period(str(lbl))
            except (KeyError, ValueError, IndexError):
                continue  # 'TTM' and the like
            out.setdefault(e.year, (e, n))
    return out


def year_end(sym, year):
    """(end date, months) of the company's financial year that ends in `year`: from its statements; a year they don't
    show takes the month of the nearest year they do (12 months); no statements: March."""
    ye = year_ends(sym)
    if year in ye:
        return ye[year]
    if not ye:
        return month_end(year, 3), 12
    near = min(ye, key=lambda y: (abs(y - year), -y))
    return month_end(year, ye[near][0].month), 12


def is_year_end_quarter(sym, q):
    """Whether quarter q is the last quarter of one of the company's financial years (its results are the annual,
    audited ones)."""
    e = q_end(q)
    return year_end(sym, e.year)[0] == e


# ---------- files ----------
def _atomic(path, write):
    d = os.path.dirname(path) or '.'
    os.makedirs(d, exist_ok=True)
    tmp = f'{path}.tmp{os.getpid()}'
    with open(tmp, 'w', encoding='utf-8', newline='') as fh:
        write(fh)
    os.replace(tmp, path)


def remove_tree(path):
    """Delete a folder and what it holds, clearing the read-only attribute Google Drive sets on synced folders
    (Windows refuses to delete a read-only folder)."""
    import shutil
    import stat

    def writable(fn, p, _):
        os.chmod(p, stat.S_IWRITE)
        fn(p)
    shutil.rmtree(path, onexc=writable)


def write_text(path, text):
    _atomic(path, lambda fh: fh.write(text))


def write_json(path, obj):
    _atomic(path, lambda fh: json.dump(obj, fh, ensure_ascii=False, indent=1))


def write_csv(path, fields, rows, delimiter=','):
    def w(fh):
        cw = csv.DictWriter(fh, fieldnames=fields, delimiter=delimiter, extrasaction='ignore', lineterminator='\n')
        cw.writeheader()
        for r in rows:
            cw.writerow({k: ('' if r.get(k) is None else r.get(k)) for k in fields})
    _atomic(path, w)


def append_csv(path, fields, rows):
    """Append whole rows (header first if the file is new); one write call, so a crash never leaves half a row."""
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    buf = io.StringIO()
    cw = csv.DictWriter(buf, fieldnames=fields, extrasaction='ignore', lineterminator='\n')
    if new:
        cw.writeheader()
    for r in rows:
        cw.writerow({k: ('' if r.get(k) is None else r.get(k)) for k in fields})
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'a', encoding='utf-8', newline='') as fh:
        fh.write(buf.getvalue())


def read_csv(path, delimiter=','):
    with open(path, encoding='utf-8-sig', newline='') as fh:
        return list(csv.DictReader(fh, delimiter=delimiter))


def read_json(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


# ---------- live prices from Kite ----------
KITE_WRAPPER = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'zerodha', 'kite_wrapper.py')
KITE_INSTR = os.path.join('data', 'kite', 'equity_instruments.json')
KITE_EQ_SUFFIXES = ('', '-BE', '-SM', '-ST', '-BZ')  # NSE equity series Kite marks in the tradingsymbol (EQ has none)


def kite_call(*args, timeout=300):
    """(answer, None) or (None, {'type', 'message'}) from the read-only Kite wrapper (`--json` added); KITE_EXE runs that
    exe instead (tests). A call running past timeout seconds is stopped and reported as an error."""
    import subprocess
    cmd = [os.environ['KITE_EXE']] if os.environ.get('KITE_EXE') else [sys.executable, KITE_WRAPPER]
    try:
        r = subprocess.run([*cmd, '--json', *args], capture_output=True, text=True, encoding='utf-8', timeout=timeout)
    except OSError as e:
        return None, {'type': 'CLI missing', 'message': f'kite CLI not found at {cmd[-1]}: {e}'[:300]}
    except subprocess.TimeoutExpired:
        return None, {'type': 'timeout', 'message': f'no answer in {timeout} s'}
    try:
        out = json.loads(r.stdout) if r.stdout.strip() else None
    except ValueError:
        out = None
    if isinstance(out, dict) and out.get('ok') is False:
        e = out.get('error')
        return None, e if isinstance(e, dict) else {'type': 'error', 'message': str(e)[:300]}
    if r.returncode != 0:
        return None, {'type': 'error', 'message': (r.stderr or r.stdout or f'exit {r.returncode}').strip()[-300:]}
    return out, None


def kite_err(err):
    """One line for a kite_call error."""
    return f"{err.get('type', 'error')}: {str(err.get('message'))[:200]}" if isinstance(err, dict) else str(err)


def kite_instruments():
    """({'date', 'nse': [NSE equity tradingsymbols], 'bse': {BSE code: tradingsymbol}}, warning or None), from Kite's
    instrument list, saved as data/kite/equity_instruments.json and refreshed once a day (series change: EQ <-> BE);
    a failed refresh keeps the saved copy and says so."""
    today = dt.date.today().isoformat()
    old = None
    try:
        old = read_json(KITE_INSTR) if os.path.exists(KITE_INSTR) else None
    except ValueError:
        pass
    if old and old.get('date') == today:
        return old, None
    tmp = KITE_INSTR + '.download'
    os.makedirs(os.path.dirname(KITE_INSTR), exist_ok=True)
    _, err = kite_call('market', 'instruments', '--out', tmp)
    try:
        with open(tmp, encoding='utf-8') as fh:
            d = json.load(fh)
        m = {'date': today,
             'nse': sorted(x['tradingsymbol'] for x in d if x.get('exchange') == 'NSE' and x.get('instrument_type') == 'EQ'),
             'bse': {str(int(x['instrument_token']) >> 8): x['tradingsymbol'] for x in d
                     if x.get('exchange') == 'BSE' and x.get('instrument_type') == 'EQ'}}
        if len(m['nse']) < 1000 or len(m['bse']) < 1000:
            raise ValueError(f"only {len(m['nse'])} NSE and {len(m['bse'])} BSE equities")
        write_json(KITE_INSTR, m)
        return m, None
    except (OSError, ValueError, KeyError, TypeError) as e:
        return old, f"Kite instrument list not refreshed ({kite_err(err) if err else e}); " + (f"using the copy of {old['date']}" if old else 'no saved copy')
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def kite_key(sym, inst, bse_code=None):
    """Kite's quote key for a company: NSE:<symbol><series suffix> for an NSE symbol Kite lists (EQ first, then -BE,
    -SM, -ST, -BZ), else BSE:<tradingsymbol> for its BSE code (a BSE-only company's sym, or bse_code); None if neither."""
    s = str(sym)
    if not s.isdigit():
        nse = inst.get('_nse_set') or set(inst.get('nse') or ())
        for x in KITE_EQ_SUFFIXES:
            if s + x in nse:
                return f'NSE:{s}{x}'
    code = s if s.isdigit() else (str(bse_code) if bse_code else None)
    t = (inst.get('bse') or {}).get(code) if code else None
    return f'BSE:{t}' if t else None


def kite_prices(syms, bse_codes=None):
    """Kite's last traded price per company in one batch: ({sym: {'price', 'key'}}, [warnings]). A company Kite doesn't
    list, or a failed call (the Kite wrapper retries network errors itself), is left out and named in the warnings."""
    import time
    inst, w = kite_instruments()
    warns = [w] if w else []
    if not inst:
        return {}, warns + ['no Kite instrument list: no Kite prices']
    inst = dict(inst, _nse_set=set(inst.get('nse') or ()))
    keys = {s: kite_key(s, inst, (bse_codes or {}).get(s)) for s in syms}
    miss = [s for s, k in keys.items() if not k]
    if miss:
        warns.append('not listed on Kite: ' + ', '.join(miss))
    want = sorted({k for k in keys.values() if k})
    got = {}
    for i in range(0, len(want), 500):
        part = want[i:i + 500]
        ans, err = kite_call('market', 'ltp', *part)
        if isinstance(ans, dict):
            got.update(ans)
        else:
            warns.append(f'Kite LTP failed ({kite_err(err) if err else "unexpected answer"})')
        time.sleep(1)
    out = {}
    for s, k in keys.items():
        p = fnum((got.get(k) or {}).get('last_price')) if k else None
        if p:
            out[s] = {'price': p, 'key': k}
        elif k and got:
            warns.append(f'{s}: no Kite price for {k}')
    return out, warns


# ---------- the screener cache ----------
def scr_path(sym, name):
    return os.path.join(COMPANIES_DIR, sym, 'scr', name + '.json')


def scr(sym, name):
    """The `data` of a cached screener answer, or None."""
    return load(scr_path(sym, name))


# ---------- exchange items (exch_company.py; row layouts: the global NSE/BSE tools' --help) ----------
def exch_path(sym, exchange, item):
    return os.path.join(COMPANIES_DIR, sym, exchange, item + '.json')


EXCH_DATE = {'announcements': 'date', 'actions': 'ex_date', 'results': 'period_end', 'annual_reports': 'year_end',
             'shp': 'quarter_end'}


def exch_module():
    """The global exchange module (row layouts, trade matching, the NSE/BSE comparison)."""
    p = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'exchange')
    if p not in sys.path:
        sys.path.insert(0, p)
    import exch_items
    return exch_items


def exch(sym, item):
    """Rows of an exchange item, the same layout whichever exchange it came from, newest first, or None when not saved.
    insider: every NSE row (with BSE's declared identity fields where the trade pairs) plus each BSE trade NSE lacks
    (pairing: the exchange module's match_insider; identical trades stay separate, spelling variants pair).
    shp and pledge: per quarter (pledge: per source and date) the copy filed or revised last, from either exchange (each
    row keeps its 'exchange'): BSE often holds a revision NSE's list lacks.
    Every other item: NSE's rows when it has any, else BSE's (a company listed only on BSE,
    or one whose NSE feed is still empty after moving from BSE); for dated items (EXCH_DATE) BSE's rows from before NSE's
    first one are added (NSE's history starts late for a company that moved from BSE)."""
    files = [(ex, load(exch_path(sym, ex, item))) for ex in ('nse', 'bse')]
    files = [(ex, f) for ex, f in files if f is not None and 'rows' in f]
    if not files:
        return None
    if item in ('shp', 'pledge') and len(files) == 2:
        # per quarter the latest filing of the two exchanges' copies: BSE often holds a revised shareholding pattern
        # that NSE's list still shows as the original (ADVAIT, RAMRAT, SPMLINFRA, HINDZINC: 6 of 8 differences)
        key = (lambda r: r.get('quarter_end')) if item == 'shp' else (lambda r: (r.get('source'), r.get('as_of')))
        when = lambda r: (max(str(r.get('revised') or ''), str(r.get('filed') or r.get('disclosed') or '')),
                          bool(r.get('revised')) or r.get('status') == 'Revised')  # same day: the revision wins
        best = {}
        for ex, f in files:
            for r in f['rows']:
                if r.get('error'):
                    continue
                k = key(r)
                if k not in best or when(r) > when(best[k]):
                    best[k] = r
        rows = list(best.values())
        return sorted(rows, key=lambda r: str(r.get('quarter_end') or r.get('as_of') or ''), reverse=True)
    if item != 'insider':
        rows = next((f['rows'] for ex, f in files if f['rows']), files[0][1]['rows'])
        k = EXCH_DATE.get(item)
        if k and len(files) == 2 and files[0][1]['rows'] and files[1][1]['rows']:
            # NSE's history can start late (a company that moved from BSE): BSE's rows from before NSE's first one
            first = min((str(r.get(k)) for r in rows if r.get(k)), default=None)
            if first:
                rows = rows + [r for r in files[1][1]['rows'] if r.get(k) and str(r[k]) < first]
        return rows
    # every NSE row stays (two identical trades are two trades); a BSE row is added unless it pairs with an NSE row
    # (the global exchange module's match_insider: same trade, the names equal or two spellings of one person); the
    # paired NSE row takes BSE's declared identity (PAN, address, ...), which NSE's feeds lack
    out = [dict(r) for r in files[0][1]['rows']]
    if len(files) > 1:
        X = exch_module()
        pairs, _, b_only = X.match_insider(out, files[1][1]['rows'])
        for ra, rb in pairs:
            for k in ('pan', 'cin', 'din', 'address', 'phone'):
                if not ra.get(k) and rb.get(k):
                    ra[k] = rb[k]
        out += b_only
    return sorted(out, key=lambda r: (r.get('filed') or r.get('date') or ''), reverse=True)


_exch_tools = {}


def exch_download(url, dest):
    """A file from either exchange through its global tool's download (bseindia.com/bsesme.com: bse_tool, with the
    AttachLive fallback; nseindia: nse_tool; both check the file and retry, as their --help says). Raises on failure."""
    ex = 'bse' if re.search(r'bseindia\.com|bsesme\.com', url) else 'nse' if re.search(r'nseindia\.(com|in)', url) else None
    if not ex:
        raise ValueError(f'not an NSE or BSE link: {url}')
    if ex not in _exch_tools:
        p = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', ex)
        if p not in sys.path:
            sys.path.insert(0, p)
        m = __import__(f'{ex}_tool')
        _exch_tools[ex] = (m, m.get_session())
    m, s = _exch_tools[ex]
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    m.download(url, dest, session=s)


SHP_SKIP_CTX = re.compile(r'MutualFund|Insurance|Institution|Bank|Alternative|Venture|Provident|NBFC|Depositor|Sovereign|'
                          r'NonResidentIndians|ForeignPortfolio|^D_Details', re.I)


def shp_holders(sym):
    """(names, xbrl path or None, error or None): every promoter and promoter-group holder named in the company's latest
    filed shareholding-pattern XBRL (the newest row of exch(sym, 'shp'), whichever exchange's copy that is; both use the
    same taxonomy), skipping holders in institution categories (funds, insurers, banks, FPIs, NRIs, 'Details of' rows).
    The XBRL is cached as data/companies/<SYM>/<nse|bse>/shp_<file name> and downloaded through that exchange's tool
    when absent, so a filing is read once."""
    rows = [r for r in (exch(sym, 'shp') or []) if r.get('xbrl') and not r.get('error')]
    if not rows:
        return [], None, 'no shp item saved (exch_company.py)'
    x = rows[0]
    ex = 'bse' if re.search(r'bseindia\.com|bsesme\.com', x['xbrl']) else 'nse'
    p = os.path.join(COMPANIES_DIR, sym, ex, 'shp_' + re.sub(r'\W', '_', x['xbrl'].rsplit('/', 1)[-1]))
    if not os.path.exists(p):
        try:
            exch_download(x['xbrl'], p)
        except Exception as e:
            return [], None, f'shareholding XBRL not downloaded ({type(e).__name__}): {x["xbrl"]}'
    out = []
    with open(p, encoding='utf-8', errors='replace') as fh:
        xml = fh.read()
    for c, n in re.findall(r'<(?:[\w-]+:)?NameOfTheShareholder[^>]*contextRef="([^"]+)"[^>]*>([^<]*)<', xml):
        n = n.replace('&amp;', '&').strip()
        if n and not SHP_SKIP_CTX.search(c) and n not in out:
            out.append(n)
    return out, p, None


_labels = {}


def industry(sym):
    """The industry label (the last, narrowest element of overview.json `sectors`), or None."""
    if sym not in _labels:
        s = [x for x in ((scr(sym, 'overview') or {}).get('sectors') or []) if x]
        _labels[sym] = s[-1] if s else None
    return _labels[sym]


def table(data):
    """A screener table {label: [values]} plus its period labels (quarters or years)."""
    if not data:
        return {}, []
    periods = data.get('quarters') or data.get('years') or []
    rows = {}
    for r in data.get('rows') or []:
        rows.setdefault(r.get('label'), [fnum(v) for v in (r.get('values') or [])])
    return rows, periods


def holdings_syms(path):
    return [r['sym'] for r in read_csv(path)] if os.path.exists(path) else []


# ---------- the sheet (google_sheets.py) ----------
def sheets_mod():
    import google_sheets  # sheets_call(), sheet_get(), SheetError, SHEET
    return google_sheets


def sheet_meta():
    """{title: sheetId} of every tab."""
    d = sheets_mod().sheets_call('get', fields='sheets.properties(sheetId,title)')
    return {s['properties']['title']: s['properties']['sheetId'] for s in d.get('sheets', [])}


def sheet_get(ranges, render='UNFORMATTED_VALUE'):
    return sheets_mod().sheet_get(ranges, render)


PUT_LIMIT = 1000000  # characters of JSON body per values.batchUpdate call (Google advises requests under 2 MB)


def put_chunks(data, limit=PUT_LIMIT):
    """[(range, [[...]])] -> calls, each a list of (range, values) whose JSON stays under limit; a range too big for one
    call is split at row boundaries (ranges 'Tab!A2:B300'), so no row is ever split across calls."""
    pieces = []
    for a, v in data:
        if len(json.dumps({'range': a, 'values': v})) <= limit:
            pieces.append((a, v))
            continue
        m = re.match(r'^(.*)!([A-Z]+)(\d+):([A-Z]+)(\d+)$', a)
        if not m:
            raise ValueError(f'range {a} is over {limit} characters and not splittable by rows')
        tab, c0, r0, c1 = m.group(1), m.group(2), int(m.group(3)), m.group(4)
        i = 0
        while i < len(v):
            j, s = i, 200
            while j < len(v) and (j == i or s + len(json.dumps(v[j])) + 2 < limit):
                s += len(json.dumps(v[j])) + 2
                j += 1
            pieces.append((f'{tab}!{c0}{r0 + i}:{c1}{r0 + j - 1}', v[i:j]))
            i = j
    calls, cur, size = [], [], 0
    for a, v in pieces:
        n = len(json.dumps({'range': a, 'values': v})) + 2
        if cur and size + n > limit - 100:
            calls.append(cur)
            cur, size = [], 0
        cur.append((a, v))
        size += n
    if cur:
        calls.append(cur)
    return calls


def sheet_put(data, option='RAW'):
    """data: [(range with tab, [[...]])], RAW (default) so tickers, codes and dates stay as sent; USER_ENTERED for
    formulas. Sent in as many values.batchUpdate calls as put_chunks() needs."""
    for part in put_chunks(data):
        body = {'valueInputOption': option, 'data': [{'range': a, 'values': v} for a, v in part]}
        sheets_mod().sheets_call('values.batchUpdate', body=body)


def sheet_clear(ranges):
    return sheets_mod().sheets_call('values.batchClear', body={'ranges': ranges})


def sheet_batch(requests):
    return sheets_mod().sheets_call('batchUpdate', body={'requests': requests})


def quote_tab(title):
    return "'" + title.replace("'", "''") + "'" if re.search(r'[^A-Za-z0-9_]', title) else title


def col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch.upper()) - 64
    return n - 1


def col_letters(i):
    s, i = '', i + 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s
