# Shared helpers for the workflow scripts (run.py, screens.py, sectors.py, thesis.py, sheet_write.py); not run by itself.
# Atomic writes (temp file, then rename), the screener cache (data/companies/<SYM>/scr/<name>.json), industry labels,
# quarter and period names (YYYY-MM, the month a quarter ends: 2026-09 = Jul-Sep 2026, whatever a company's own
# year-end; a period of another length adds its months: 2026-03_12m, 2026-09_6m; built and parsed only here), each
# company's year-ends from its statements, and the sheet through
# google_sheets.py (imported only when the sheet is used, so the rest stays standard library only).
import calendar, csv, datetime as dt, io, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import COMPANIES_DIR, run_dir  # noqa: E402,F401

RUN_RE = re.compile(r'^(\d{4})-(03|06|09|12)(_full)?$')
QRE = re.compile(r'^(\d{4})-(03|06|09|12)$')
PERIOD_RE = re.compile(r'^(\d{4})-(0[1-9]|1[0-2])(?:_(\d{1,2})m)?$')
MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
MON_NUM = {m: i for i, m in enumerate(calendar.month_abbr) if m}  # 'Jan' -> 1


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
    """'Mar 2015' / 'Mar 2015 15m' / 'Mar 2023 (S) 2m' / '31-MAR-2026' -> (date, months)."""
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


# ---------- the screener cache ----------
def scr_path(sym, name):
    return os.path.join(COMPANIES_DIR, sym, 'scr', name + '.json')


def scr(sym, name):
    """The `data` of a cached screener answer, or None."""
    return load(scr_path(sym, name))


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
