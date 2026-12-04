"""S6/S8: one company's screener.in data into data/companies/<SYM>/scr/, with no model tokens and no login: the
screener-mcp library in public mode reads screener's public company page (every year and quarter on it, not the
library tools' 8-quarter cut). Exchange data (filings, insider trades, shareholding filings, pledge, actions) is not
read here: scripts/exch_company.py. If screener.in can't be reached: sources/screener.md:
  python -I scripts/scr_company.py SYM [SYM ...] [--syms-file list.txt] [--only quarterly,shareholding] [--skip-saved]
Several companies in one run save the start-up time; --skip-saved skips a company whose --only items are all saved already
(statements count as saved when profit_loss.json exists). A fetch may still be running after an
agent restart: before resuming one, check that no scr_company.py python process is still running, or two copies double the request rate.
Writes {fetched_at (IST), via: "screener-public", tool, args, warnings, data} per item, the same envelope as screener_in.py.
--only items: statements, quarterly, shareholding, peers, overview, documents, credit_ratings (default: all).
A failed item (429 cooldown, dropped connection) is fetched again after 90 s and again after 300 s, at the end of the run;
exits 2 only if some item still failed then ("STILL FAILED: ..." names them; the rest are saved).
Public mode by default; --login logs in through the global Screener tool's stored login (sources/screener.md).
"""
import asyncio, datetime as dt, json, os, re, sys
if __name__ == '__main__' and {'-h', '--help'} & set(sys.argv[1:]):
    print(__doc__)
    sys.exit(0)
os.environ.setdefault('SCREENER_MIN_INTERVAL', '1.2')  # fewer 429 cooldowns at the same throughput (throughput: sources/screener.md)
sys.path.insert(0, os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'screener_in'))
import screener_in  # noqa: E402  the global Screener tool: its prepare() sets public mode or the stored login
screener_in.prepare('--login' in sys.argv)  # public mode by default (sources/screener.md)
from screener_mcp.core.company_page import fetch_company_page
from screener_mcp.parsers.company import parse_quarterly_results
from screener_mcp.tools import company_tools as ct
from screener_mcp.tools.documents import get_document_list
from bs4 import BeautifulSoup

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
a = sys.argv[1:]
opt = lambda k: a[a.index(k) + 1] if k in a else None
only = set(opt('--only').split(',')) if opt('--only') else None
_moved = {'nse', 'announcements', 'insider'} & (only or set())
if _moved or '--days' in a or '--full' in a:
    sys.exit(f'scr_company.py: {", ".join(sorted(_moved)) or "--days/--full"} moved to scripts/exch_company.py (exchange items)')
_bad = (only or set()) - {'statements', 'quarterly', 'shareholding', 'peers', 'overview', 'documents', 'credit_ratings'}
if _bad:
    sys.exit(f'scr_company.py: unknown --only items: {", ".join(sorted(_bad))}')
skip_saved = '--skip-saved' in a
vals = {a.index(k) + 1 for k in ('--only', '--syms-file') if k in a}
syms = [x for i, x in enumerate(a) if not x.startswith('--') and i not in vals]
if opt('--syms-file'):
    syms += [l.strip() for l in open(opt('--syms-file'), encoding='utf-8') if l.strip()]
sym = out_dir = None

def _peer_num(v):
    t = v.replace(',', '').replace('%', '').strip()
    try:
        return float(t)
    except ValueError:
        return v or None


def peers_in_page(html):
    """screener's peer table as rendered in the company page: the close peers (with screener's key-insight figures, each
    with its source link) and the other similar companies, in get_peer_comparison's row shape plus symbol and group."""
    soup = BeautifulSoup(html, 'lxml')
    t = soup.select_one('#peers-table-placeholder table') or soup.select_one('#peers table')
    out = {'symbol': sym, 'financial_type': 'consolidated', 'columns': [], 'rows': []}
    if not t:
        return out
    trs = t.find_all('tr')
    head = trs[0].find_all('th')
    out['peer_set'] = head[1].get_text(' ', strip=True) if len(head) > 1 else None
    ki = [th for th in head if th.get('data-column-group') == 'key-insights']
    ki_names = [' '.join(x.get_text(' ', strip=True) for x in th.select('.has-tooltip > span:not(.tooltip)')) or th.get_text(' ', strip=True) for th in ki]
    plain = [th for th in head[2:] if th.get('data-column-group') != 'key-insights']
    names = []
    for th in plain:
        short = th.select_one('.nowrap')
        unit = th.select_one('span.ink-600')
        names.append(' '.join(x for x in ((short.get_text(' ', strip=True) if short else th.get_text(' ', strip=True)),
                                           (unit.get_text(' ', strip=True) if unit else '')) if x))
    group = 'close'
    pct = [False] * len(names)
    rows = []
    for tr in trs[1:]:
        if not tr.get('data-row-company-id'):
            continue  # the median row
        tds = tr.find_all('td')
        if any('row-group-label' in (td.get('class') or []) for td in tds):
            group = 'similar'
        a = tds[1].find('a')
        href = a.get('href', '') if a else ''
        m = re.match(r'/company/([^/]+)/', href)
        row = {'Company': (a.get_text(strip=True) if a else tds[1].contents[0].strip() if tds[1].contents else ''),
               'symbol': m.group(1) if m else sym, 'group': group}
        tip = tds[1].select('.tooltip span')
        if tip:
            row['tag'] = tip[0].get_text(' ', strip=True)
            row['note'] = tip[-1].get_text(' ', strip=True) if len(tip) > 1 else None
        kis = [td for td in tds if td.get('data-column-group') == 'key-insights' and 'row-group-label' not in (td.get('class') or [])]
        if kis:
            row['key_insights'] = {}
            for name, td in zip(ki_names, kis):
                src = td.find('a')
                row['key_insights'][name] = {'value': td.get_text(' ', strip=True).split(' ')[0],
                                             'text': td.get_text(' ', strip=True), 'source': src.get('href') if src else None}
        vals = [td.get_text(' ', strip=True) for td in tds[2:] if td.get('data-column-group') != 'key-insights']
        for i, v in enumerate(vals[:len(names)]):
            pct[i] = pct[i] or v.endswith('%')
            row[i] = _peer_num(v)
        rows.append(row)
    cols = ['Company'] + [n + (' %' if pct[i] else '') for i, n in enumerate(names)]
    for r in rows:
        for i in range(len(names)):
            if i in r:
                r[cols[i + 1]] = r.pop(i)
    out['columns'], out['rows'] = cols, rows
    return out


def save(name, tool, args, data, warnings=None):
    env = {'fetched_at': dt.datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S'), 'via': 'screener-public', 'tool': tool,
           'args': args, 'warnings': warnings or [], 'data': data}
    json.dump(env, open(os.path.join(out_dir, name + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

def result(r):
    return r.data, list(r.warnings or []) + ([r.reason] if getattr(r, 'reason', None) else [])

async def main():
    os.makedirs(out_dir, exist_ok=True)
    done, failed = [], []

    async def item(name, fn):
        if only and name not in only:
            return
        try:
            await fn()
            done.append(name)
        except Exception as e:  # one failed item doesn't stop the rest
            failed.append(f'{name}: {type(e).__name__}: {e}'[:300])

    pages = {}

    async def page(ft):
        if ft not in pages:
            pages[ft] = await fetch_company_page(sym, ft)
        return pages[ft]

    async def statements():
        for ft in ('consolidated', 'standalone'):
            p = await page(ft)
            if p.financial_type != ft:  # no consolidated page: the site served standalone
                continue
            for st in ('profit_loss', 'balance_sheet', 'cash_flow', 'ratios'):
                data, missing, warns, reason = await ct.statement_data(p, st, years=12)
                save(st if ft == 'consolidated' else f'{st}_standalone', 'get_financials',
                     {'symbol': sym, 'statement': st, 'financial_type': ft, 'years': 12}, data,
                     list(warns or []) + ([reason] if reason else []))

    async def quarterly():
        for ft in ('consolidated', 'standalone'):
            p = await page(ft)
            if p.financial_type != ft:
                continue
            t = parse_quarterly_results(p.html)
            q = t.get('years', [])
            data = {'symbol': sym, 'financial_type': ft, 'units': '₹ Cr (OPM % and EPS as labelled)', 'quarters': q,
                    'rows': ct._table_rows(t.get('rows', []), 'label', len(q)) if q else []}
            save('quarterly' if ft == 'consolidated' else 'quarterly_standalone', 'get_quarterly_results',
                 {'symbol': sym, 'financial_type': ft, 'all_quarters': True}, data)

    async def shareholding():
        data, missing, reason = ct.shareholding_data(await page('standalone'), n=99)
        save('shareholding', 'get_shareholding_pattern', {'symbol': sym, 'all_quarters': True}, data, [reason] if reason else [])

    async def peers():
        p = await page('consolidated')
        try:
            data, missing, reason = await ct.peers_data(p)
            if data.get('rows'):
                save('peers', 'get_peer_comparison', {'symbol': sym}, data, [reason] if reason else [])
                return
            why = reason or 'no rows'
        except Exception as e:  # the old peer endpoint answers 405 since screener put the table in the page (Nov 2026)
            why = f'{type(e).__name__}: {str(e)[:120]}'
        data = peers_in_page(p.html)
        save('peers', 'company_page', {'symbol': sym, 'section': 'peers'}, data,
             [f'peer endpoint failed ({why}); read the peer table in the company page'] + ([] if data['rows'] else ['no peer rows in the page']))
        # a page with no peer table (some small companies) is an answer, saved with its warning, not a failure

    async def overview():
        data, warns = result(await ct.get_company_overview(sym))
        save('overview', 'get_company_overview', {'symbol': sym}, data, warns)

    async def documents():
        data, warns = result(await get_document_list(sym))
        save('documents', 'get_document_list', {'symbol': sym}, data, warns)

    async def credit_ratings():  # the rating agencies' rationale letters listed on screener's company page
        soup = BeautifulSoup((await page('consolidated')).html, 'lxml')
        box = soup.find('div', class_='credit-ratings')
        links = [{'title': ' '.join(a.get_text(' ', strip=True).split()), 'url': a.get('href')}
                 for a in (box.find_all('a') if box else []) if a.get('href', '').startswith('http')]
        save('credit_ratings', 'company_page', {'symbol': sym, 'section': 'credit-ratings'}, {'symbol': sym, 'ratings': links})

    for name, fn in (('statements', statements), ('quarterly', quarterly), ('shareholding', shareholding), ('peers', peers), ('overview', overview),
                     ('documents', documents), ('credit_ratings', credit_ratings)):
        await item(name, fn)
    print(f'{sym}: saved {", ".join(done) or "nothing"} in {out_dir}' + (f'; FAILED: {"; ".join(failed)}' if failed else ''), flush=True)
    return [f.split(':')[0] for f in failed]

ITEMS = ['statements', 'quarterly', 'shareholding', 'peers', 'overview', 'documents', 'credit_ratings']
SAVED_AS = {'statements': ('profit_loss', 'profit_loss_standalone'), 'quarterly': ('quarterly', 'quarterly_standalone')}  # items saved under other names (standalone-only companies have only the _standalone files)

def saved(n):
    return any(os.path.exists(os.path.join(out_dir, f + '.json')) for f in SAVED_AS.get(n, (n,)))

RETRY_WAITS = tuple(int(x) for x in os.environ.get('RETRY_WAITS', '90,300').split(','))  # env: tests only  # failed items are fetched again after these pauses (429 cooldowns, dropped connections)


async def run_all():
    global sym, out_dir, only
    todo = {}
    for sym in syms:
        out_dir = os.path.join('data', 'companies', sym, 'scr')
        if skip_saved and only and all(saved(n) for n in only):
            continue
        try:
            bad = await main()
        except Exception as e:  # one company's failure doesn't stop the batch
            print(f'{sym}: FAILED: {type(e).__name__}: {e}'[:300], flush=True)
            bad = list(only or ITEMS)
        if bad:
            todo[sym] = bad
    for wait in RETRY_WAITS:
        if not todo:
            break
        print(f'retrying {sum(map(len, todo.values()))} failed items of {len(todo)} companies in {wait} s', flush=True)
        await asyncio.sleep(wait)
        again = {}
        for sym, items in todo.items():
            out_dir, only = os.path.join('data', 'companies', sym, 'scr'), set(items)
            try:
                bad = await main()
            except Exception as e:
                print(f'{sym}: FAILED: {type(e).__name__}: {e}'[:300], flush=True)
                bad = items
            if bad:
                again[sym] = bad
        todo = again
    if todo:
        print('STILL FAILED: ' + '; '.join(f'{s} {",".join(i)}' for s, i in todo.items()), flush=True)
        sys.exit(2)

asyncio.run(run_all())
