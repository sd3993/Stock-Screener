# Shared helpers for the workflow scripts (run.py, screens.py, sectors.py, thesis.py, sheet_write.py); not run by itself.
# Atomic writes (temp file, then rename), the screener cache (data/companies/<SYM>/scr/<name>.json), industry labels,
# quarter names (FYaabbQn: the Indian fiscal year from April 20aa to March 20bb, Q1 = Apr-Jun ... Q4 = Jan-Mar;
# FY2627Q2 = Jul-Sep 2026; built and parsed only here), and the sheet through
# google_sheets.py (imported only when the sheet is used, so the rest stays standard library only).
import calendar, csv, datetime as dt, io, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import COMPANIES_DIR, run_dir  # noqa: E402,F401

RUN_RE = re.compile(r'^FY(\d{2})(\d{2})Q([1-4])(_full)?$')
QRE = re.compile(r'^FY(\d{2})(\d{2})Q([1-4])$')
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
    """'Mar 2015' / 'Mar 2015 15m' / '31-MAR-2026' -> (date, months)."""
    p = lbl.replace('-', ' ').split()
    if len(p) >= 3 and p[0].isdigit():  # 31 MAR 2026
        return month_end(int(p[2]), MON_NUM[p[1].title()]), 12
    months = int(p[2][:-1]) if len(p) > 2 and p[2].endswith('m') else 12
    return month_end(int(p[1]), MON_NUM[p[0][:3].title()]), months


# ---------- quarters ----------
def fyq_name(fy, q):
    """(2027, 2) -> 'FY2627Q2'; fy is the year the fiscal year ends (in March)."""
    return f'FY{(fy - 1) % 100:02d}{fy % 100:02d}Q{q}'


def fyq_parse(fyq):
    """'FY2627Q2' -> (2027, 2): the year the fiscal year ends and the quarter. bb 90-99 is 19bb, else 20bb."""
    m = QRE.match(fyq or '')
    if not m or (int(m.group(1)) + 1) % 100 != int(m.group(2)):
        raise ValueError(f'not a quarter name: {fyq!r} (FYaabbQn: the fiscal year from April 20aa to March 20bb, '
                         f'bb = aa + 1, n = 1-4)')
    bb = int(m.group(2))
    return (1900 + bb if bb >= 90 else 2000 + bb), int(m.group(3))


def fyq_end(fyq):
    """'FY2627Q2' -> date(2026, 9, 30)."""
    fy, q = fyq_parse(fyq)
    y, mo = (fy - 1, 3 * q + 3) if q < 4 else (fy, 3)
    return month_end(y, mo)


def fyq_of(d):
    """date (any day of a quarter) -> 'FYaabbQn'."""
    q = {4: 1, 5: 1, 6: 1, 7: 2, 8: 2, 9: 2, 10: 3, 11: 3, 12: 3, 1: 4, 2: 4, 3: 4}[d.month]
    fy = d.year + 1 if d.month >= 4 else d.year
    return fyq_name(fy, q)


def fyq_of_label(label):
    """screener period label 'Sep 2026' (or '30-SEP-2026') -> 'FY2627Q2'."""
    return fyq_of(parse_period(label)[0])


def fyq_index(fyq):
    """A running quarter number, so differences count quarters."""
    fy, q = fyq_parse(fyq)
    return fy * 4 + q


def fyq_from_index(i):
    """The quarter name of a running quarter number (fyq_index's inverse)."""
    fy, q0 = divmod(i - 1, 4)
    return fyq_name(fy, q0 + 1)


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
