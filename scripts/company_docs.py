"""S8 downloads from the company's saved answers (run exch_company.py and scr_company.py first): results filings (last 8),
investor presentations and call transcripts (last 6 quarters), governance and business filings (3 years) from the
exchange announcements (NSE's, or BSE's for a company listed only on BSE; wf_lib.exch); annual reports (last 3) and
exchange-hosted transcripts from screener's document list. No saved announcements: says so and exits 1. PDFs with text,
into data/companies/<SYM>/<YYYY-MM>/ (an annual report in the quarter its financial year ends, per the company's
statements), recorded in index.json; nothing indexed is downloaded again. An index entry whose
file is not on disk is dropped and the file fetched again; a failed download is listed once under missing; an annual
report without a numeric year (screener's "Unknown") is skipped. NSE archive links (.com and .in) go to archives.nseindia.com.
Downloads go through the site's global tool where one exists (BSE and BSE SME: bse_tool; NSE: nse_tool; rating agencies:
stock-ratings), curl otherwise.
Rating rationales: every link in screener's credit-rating list (scr/credit_ratings.json) through the stock-ratings tool
(CRISIL, ICRA, India Ratings, CARE, Acuite, Brickwork, Infomerics, BCRISP), into the quarter folder of the rationale's
date (India Ratings' own date, else the list title's date, a title without a year being the latest such date not after
today, else a YYYYMMDD in the link; undated: data/companies/<SYM>/ratings/), with a .txt copy (PDF text, HTML or the
India Ratings JSON's rationale sections as text); index type rating_rationale, source the agency; a link that fails is
listed under missing with the reason and tried again on the next run.
  python scripts/company_docs.py SYM                    everything above
  python scripts/company_docs.py SYM --ratings-only     only the rating rationales (S6; needs scr_company.py --only
                                                    credit_ratings first); exit 1 when any link failed
"""
import datetime as dt, hashlib, json, os, re, subprocess, sys
if __name__ == '__main__' and {'-h', '--help'} & set(sys.argv[1:]):
    print(__doc__)
    sys.exit(0)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import COMPANIES_DIR as FILINGS_DIR
from wf_lib import exch, period_name, q_of, year_end

def quarter_of(d):
    """The quarter name of the quarter that contains date d, e.g. 2026-08-10 -> 2026-09."""
    return q_of(d)

def reported_quarter(d):
    """Quarter a results filing, transcript or presentation filed on date d reports: the one ended before d."""
    return quarter_of(dt.date(d.year, ((d.month - 1) // 3) * 3 + 1, 1) - dt.timedelta(days=1))

def parse_date(s):
    if not s:
        return None
    s = str(s)[:10]
    for f in ('%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y'):
        try:
            return dt.datetime.strptime(s, f).date()
        except ValueError:
            pass
    m = re.match(r'([A-Za-z]{3}) (\d{4})', s)  # "Aug 2026"
    if m:
        return dt.datetime.strptime('01 ' + m.group(0), '%d %b %Y').date()
    return None

def url_id(url):
    """Short file id from an exchange or document link, without its extension."""
    name = url.split('Pname=')[-1] if 'Pname=' in url else url.rsplit('/', 1)[-1]
    return re.sub(r'\W', '', re.sub(r'\.pdf$', '', name, flags=re.I))[:40]

def load_index(sym):
    p = os.path.join(FILINGS_DIR, sym, 'index.json')
    if os.path.exists(p):
        idx = json.load(open(p, encoding='utf-8-sig'))
        idx.setdefault('files', []); idx.setdefault('missing', []); idx.setdefault('fetched_direct', [])
        # an entry whose file is not on disk is dropped, so the file is fetched again (and never used as a duplicate)
        gone = [f for f in idx['files'] if not f.get('file') or
                not os.path.exists(os.path.join(FILINGS_DIR, sym, f['file'].replace(chr(92), '/')))]
        if gone:
            print(f'{sym}: {len(gone)} indexed files not on disk; their entries dropped and refetched')
            idx['files'] = [f for f in idx['files'] if f not in gone]
        return idx
    return {'sym': sym, 'files': [], 'missing': [], 'fetched_direct': []}

def save_index(sym, idx):
    p = os.path.join(FILINGS_DIR, sym, 'index.json')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(idx, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

_tools = {}


def _tool(name):
    """The global exchange tool module (bse_tool or nse_tool) and one session for the run."""
    if name not in _tools:
        sys.path.insert(0, os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', name.split('_')[0]))
        m = __import__(name)
        _tools[name] = (m, m.get_session())
    return _tools[name]


def _bse_get(url, dest):
    """A BSE or BSE SME file through the BSE tool (it tries AttachLive for an AttachHis link and checks the file)."""
    m, s = _tool('bse_tool')
    try:
        m.download(url, dest, session=s)
        return True
    except Exception:
        return False


def _nse_get(url, dest):
    """An NSE file through the NSE tool's session (it reaches the archives host curl hangs on)."""
    m, s = _tool('nse_tool')
    try:
        s.download(url, dest)
        return True
    except Exception:
        return False


def download(url, dest):
    """Free download (document links, exchange PDFs): BSE and BSE SME links through the BSE tool, NSE links through
    the NSE tool, other sites (no tool) with curl; returns sha256 or None."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if re.search(r'bseindia\.com|bsesme\.com', url):
        ok = _bse_get(url, dest)
    elif 'nseindia.' in url:
        ok = _nse_get(url, dest)
    else:
        r = subprocess.run(['curl.exe', '-s', '-L', '-m', '120', '-A', 'Mozilla/5.0', '-o', dest, '-w', '%{http_code}', url],
                           capture_output=True, text=True)
        ok = r.stdout.strip() == '200'
    if not ok or not os.path.exists(dest) or os.path.getsize(dest) < 200:
        if os.path.exists(dest):
            os.remove(dest)
        return None
    head = open(dest, 'rb').read(512).lstrip().lower()
    if dest.lower().endswith('.pdf') and not head.startswith(b'%pdf'):
        os.remove(dest)  # an HTML error page, not the PDF
        return None
    return hashlib.sha256(open(dest, 'rb').read()).hexdigest()

def have(idx, url):
    return any(f.get('source_url') == url for f in idx['files'])

def get(sym, idx, url, quarter, fname, typ, period, filed, source, ident, text=False):
    """Download url into data/companies/<SYM>/<quarter>/<fname> unless indexed; returns the path or None."""
    if not url or have(idx, url):
        return None
    rel = os.path.join(quarter, fname)
    dest = os.path.join(FILINGS_DIR, sym, rel)
    sha = download(url, dest)
    if not sha:
        m = {'what': f'{typ} {period} {filed}', 'tried': url}
        if m not in idx['missing']:
            idx['missing'].append(m)
        return None
    dup = next((f for f in idx['files'] if f.get('sha256') == sha), None)
    if dup:
        os.remove(dest)
        rel = dup['file']
    txt = None
    if text and dest.lower().endswith('.pdf') and not dup:
        txt = rel.replace('\\', '/') + '.txt'
        pdf_tool = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'pdf', 'pdf_text.py')
        subprocess.run([sys.executable, pdf_tool, dest, '1', '9999', dest + '.txt'], capture_output=True)
    idx['files'].append({'file': rel.replace('\\', '/'), 'quarter': quarter, 'type': typ, 'period': period,
                         'filed_date': str(filed), 'source': source, 'id': ident, 'source_url': url, 'sha256': sha,
                         'text_file': txt, 'scanned': None})
    return dest

sym = sys.argv[1]
base = os.path.join('data', 'companies', sym, 'scr')
load = lambda n: (json.load(open(os.path.join(base, n + '.json'), encoding='utf-8'))['data']
                  if os.path.exists(os.path.join(base, n + '.json')) else {})
today = dt.date.today()
GOV = re.compile(r'auditor|preferential|qip|warrant|reg(ulation)?\.? ?(7|29|31)|sast|substantial acquisition|pledge|'
                 r'encumbr|credit rating|sebi|show cause|penalt|fine|litigation|court|tribunal|nclt|related party|resign|'
                 r'fraud|forensic|default|insolvency|order|contract|acquisition|merger|demerger|amalgamation|buyback|'
                 r'rights issue|allotment|change in (director|management|kmp)|cessation|appointment', re.I)

def nse(url):  # nsearchives.nseindia.com / .in hang for curl; archives.nseindia.com serves the same paths
    return url.replace('://nsearchives.nseindia.com/', '://archives.nseindia.com/').replace('://nsearchives.nseindia.in/', '://archives.nseindia.com/')

def day(s):
    try:
        return dt.datetime.strptime(s[:11], '%d-%b-%Y').date()
    except (TypeError, ValueError):
        return parse_date(s)

RATINGS_TOOL = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'stock-ratings')
MON3 = {m: i for i, m in enumerate(('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'), 1)}


def rating_date(title, url, path, kind):
    """A rationale's date: India Ratings' dateOfCreation, else the title's "12 Aug [2025]" (no year on screener means
    the latest such date not after today), else a YYYYMMDD in the link (Acuite); None when none is found."""
    if kind == 'json':
        try:
            d = json.load(open(path, encoding='utf-8'))[0].get('dateOfCreation')
            return dt.datetime.strptime(d, '%b %d, %Y').date()
        except (OSError, ValueError, TypeError, IndexError, AttributeError):
            pass
    m = re.search(r'(\d{1,2}) ([A-Za-z]{3})[a-z]*(?: (\d{4}))?', title or '')
    if m and m.group(2).lower() in MON3:
        dd, mm = int(m.group(1)), MON3[m.group(2).lower()]
        try:
            if m.group(3):
                return dt.date(int(m.group(3)), mm, dd)
            d = dt.date(today.year, mm, dd)
            return d if d <= today else dt.date(today.year - 1, mm, dd)
        except ValueError:
            pass
    m = re.search(r'(20\d{2})(\d{2})(\d{2})', url)
    if m:
        try:
            return dt.date(*map(int, m.groups()))
        except ValueError:
            pass
    return None


def rating_text(path, kind):
    """Text of a saved rationale into <path>.txt: PDF through pdf_text.py, HTML without scripts/styles/tags, India
    Ratings JSON as its title, issuer, date and rationale sections."""
    out = path + '.txt'
    if kind == 'pdf':
        pdf_tool = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'pdf', 'pdf_text.py')
        subprocess.run([sys.executable, '-I', pdf_tool, path, '1', '9999', out], capture_output=True)
        return out if os.path.exists(out) else None
    strip = lambda h: re.sub(r'[ \t]+', ' ', re.sub(r'<[^>]+>', ' ', re.sub(r'(?is)<(script|style)\b.*?</\1>', ' ',
                                                    re.sub(r'(?i)<br\s*/?>|</p>|</tr>|</h\d>', '\n', h or '')))).strip()
    if kind == 'json':
        x = json.load(open(path, encoding='utf-8'))[0]
        parts = [x.get('pressReleaseTitle'), x.get('issuerName'), x.get('dateOfCreation')]
        for k in ('overview', 'detailedRationaleOfRatingAction', 'keyRatingDrivers', 'listOfKeyRatingDrivers', 'liquidity',
                  'ratingSensitivities', 'companyProfile', 'keyFinancialsIndicators', 'currentRatings', 'ratingHistory',
                  'anyOtherInformation'):
            if x.get(k):
                parts += [f'== {k}', strip(x[k])]
        txt = '\n'.join(p for p in parts if p)
    else:
        txt = strip(open(path, encoding='utf-8', errors='replace').read())
    open(out, 'w', encoding='utf-8').write(re.sub(r'\n\s*\n+', '\n\n', txt))
    return out


def fetch_ratings(sym, idx):
    """Every rationale in screener's credit-rating list through the global stock-ratings tool, into the quarter folder
    of its date (undated: data/companies/<SYM>/ratings/), with a .txt copy; indexed as type rating_rationale. Returns
    (downloaded, listed, failed, already on file)."""
    lst = (load('credit_ratings') or {}).get('ratings')
    if lst is None:
        return 0, None, [], 0
    sys.path.insert(0, RATINGS_TOOL)
    import get_stock_rating as R
    sess, got, already, failed = None, 0, 0, []
    for r in lst:
        url, title = r.get('url') or '', r.get('title') or ''
        if not url.startswith('http'):
            continue
        if have(idx, url):
            already += 1
            continue
        tmp = os.path.join(FILINGS_DIR, sym, 'ratings')
        sess = sess or R._load_session()
        rec = R.get(url, tmp, skip_existing=True, session=sess)
        if not rec['ok']:
            failed.append(f"{title}: {rec['error']} ({url})")
            m = {'what': f'rating rationale {title}', 'tried': url, 'why': rec['error']}
            if not any(x.get('tried') == url for x in idx['missing']):
                idx['missing'].append(m)
            continue
        d = rating_date(title, url, rec['path'], rec['kind'])
        q = quarter_of(d) if d else 'ratings'
        dest = os.path.join(FILINGS_DIR, sym, q, os.path.basename(rec['path']))
        if os.path.abspath(dest) != os.path.abspath(rec['path']):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            os.replace(rec['path'], dest)
        txt = rating_text(dest, rec['kind'])
        rel = os.path.relpath(dest, os.path.join(FILINGS_DIR, sym)).replace('\\', '/')
        idx['missing'] = [x for x in idx['missing'] if x.get('tried') != url]
        idx['files'].append({'file': rel, 'quarter': q, 'type': 'rating_rationale', 'period': title[:120],
                             'filed_date': d.isoformat() if d else None, 'source': rec['agency'], 'id': os.path.basename(dest),
                             'source_url': url, 'sha256': hashlib.sha256(open(dest, 'rb').read()).hexdigest(),
                             'text_file': os.path.relpath(txt, os.path.join(FILINGS_DIR, sym)).replace('\\', '/') if txt else None,
                             'scanned': None})
        got += 1
    if os.path.isdir(os.path.join(FILINGS_DIR, sym, 'ratings')) and not os.listdir(os.path.join(FILINGS_DIR, sym, 'ratings')):
        os.rmdir(os.path.join(FILINGS_DIR, sym, 'ratings'))
    return got, len(lst), failed, already


idx = load_index(sym)
n, skipped = 0, []
res, calls, gov = [], [], []
if '--ratings-only' in sys.argv[2:]:
    got, listed, failed, already = fetch_ratings(sym, idx)
    if listed is not None:
        save_index(sym, idx)
    else:
        sys.exit(f'{sym}: no scr/credit_ratings.json; run scripts/scr_company.py {sym} --only credit_ratings first')
    print(f'{sym}: rating rationales listed {listed}; downloaded {got}; already on file {already}; failed {len(failed)}')
    for f in failed:
        print('  FAILED', f)
    sys.exit(1 if failed else 0)
anns = exch(sym, 'announcements')
if anns is None:
    sys.exit(f'{sym}: no exchange announcements saved; run scripts/exch_company.py {sym} first')
for a in anns:
    d, url = parse_date(a.get('date')), a.get('url')
    if not d or not str(url).startswith('http'):  # exchange queries (volume/price moves) carry no file
        continue
    cat = a.get('category') or ''
    nc = ' '.join(x for x in (a.get('exchange_category'), a.get('subcategory')) if x)
    head = (a.get('headline') or '') if a.get('exchange') == 'nse' else ' '.join(x for x in (a.get('subject'), a.get('headline')) if x)
    if re.search(r'outcome of board meeting|financial result', nc, re.I) and re.search(r'financial result', head, re.I) \
            and not re.search(r'newspaper|intimation', nc + head, re.I):
        res.append((d, url, 'results', head))
    elif re.search(r'investor presentation|analysts?/institutional investor meet|con\.? ?call|transcript', nc + ' ' + head, re.I):
        if (today - d).days <= 550 and not re.search(r'intimation|schedule', head, re.I) or re.search(r'transcript', head, re.I):
            calls.append((d, url, 'earnings_call', head))
    elif cat in ('sast', 'insider_trading', 'acquisition', 'fund_raise', 'credit_rating', 'buyback') or GOV.search(nc + ' ' + head):
        gov.append((d, url, 'filing:' + (cat or 'other'), head))
for d, url, typ, head in res[:8] + calls + gov[:120]:
    q = reported_quarter(d) if typ in ('results', 'earnings_call') else quarter_of(d)
    ident = url_id(url)
    src = 'bse' if 'bseindia' in url else 'nse' if 'nseindia' in url else 'web'
    kind = typ.split(':')[0]
    n += bool(get(sym, idx, nse(url), q, f'{kind}_{d.isoformat()}_{ident}.pdf', typ, head[:120], d, src, ident, text=True))
docs = load('documents')
for r in docs.get('annual_reports', [])[:3]:
    url, y = r.get('url') or '', r.get('year')
    if not url or not str(y or '').isdigit() or not url.lower().endswith('.pdf'):  # screener gives "Unknown" for some years
        skipped.append(f"annual report {y}: {url or 'no link'}")
        continue
    end, months = year_end(sym, int(y))  # screener's year is the year the financial year ends
    per = period_name(end, months)
    ident = url_id(url)
    n += bool(get(sym, idx, url, q_of(end), f'annual_report_{per}_{ident}.pdf', 'annual_report', per,
                  end, 'bse' if 'bseindia' in url else 'web', ident, text=True))
for r in docs.get('earnings_calls', [])[:6]:
    url, d = r.get('url') or '', parse_date(r.get('quarter'))  # "Aug 2026": the call's month
    if not d or not re.search(r'bseindia|nseindia', url):
        skipped.append(f"transcript {r.get('quarter')}: not an exchange link ({url or 'none'})")
        continue
    ident = url_id(url)
    n += bool(get(sym, idx, nse(url), reported_quarter(d), f'transcript_{d.isoformat()}_{ident}.pdf',
                  'transcript', r.get('quarter'), d, 'bse' if 'bseindia' in url else 'nse', ident, text=True))
got, listed, failed, already = fetch_ratings(sym, idx)
if listed is None:
    skipped.append('rating rationales: no scr/credit_ratings.json (scr_company.py --only credit_ratings)')
idx['last_fetched'] = today.isoformat()
save_index(sym, idx)
print(f'{sym}: announcements -> results {len(res)}, presentations/calls {len(calls)}, governance {len(gov)}; '
      f'rating rationales {listed or 0} listed ({got} new, {already} on file, {len(failed)} failed); files downloaded {n + got}; missing {len(idx["missing"])}; skipped {len(skipped)}')
for s in skipped:
    print('  skipped', s)
for f in failed:
    print('  FAILED rating rationale', f)
