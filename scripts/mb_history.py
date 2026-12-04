"""Market-wide history for S4 (workflow/s4_sector_numbers.md): long price and valuation history per company from screener.in's public chart API
(no login, no model tokens; if screener.in can't be reached: sources/screener.md), back to about 2005: price and volume, P/E with the TTM EPS behind it, and market cap to
sales with TTM sales (market cap = the ratio x sales). Saved as data/companies/<SYM>/scr/history.json; a company already
saved is skipped unless --refresh, or --recheck-empty (re-fetches saved companies with a series that has no values, unless the standalone series were
already checked). --workers N fetches N companies at once (default 1); the library's shared pacing and 429 cooldown still apply. Input: symbols, or a CSV with columns sym and (optionally) screener_id (e.g. the file sectors.py syms --history writes).
  python -I scripts/mb_history.py SYM ... | --csv FILE [--refresh | --recheck-empty] [--workers N]
Starts 1.2 s between requests, where screener stopped answering 429 at the same throughput as the library's 0.25 s
(3 Nov 2026), and adds 0.05 s after each cooldown, up to 3 s, in case its limit tightens. Companies that failed are
fetched again after 90 s and again after 300 s; exits 2 only if some still failed then (listed at the end).
Public mode by default; --login logs in through the global Screener tool's stored login (sources/screener.md).
"""
import asyncio, csv, datetime as dt, json, os, sys, time
if __name__ == '__main__' and {'-h', '--help'} & set(sys.argv[1:]):
    print(__doc__)
    sys.exit(0)
os.environ.setdefault('SCREENER_MIN_INTERVAL', '1.2')
sys.path.insert(0, os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'screener_in'))
import screener_in  # noqa: E402  the global Screener tool: its prepare() sets public mode or the stored login
screener_in.prepare('--login' in sys.argv)  # public mode by default (sources/screener.md)
import screener_mcp.client as sc
from screener_mcp.client import get_client
from screener_mcp.core.company_page import fetch_company_page

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
QUERIES = {'price': 'Price-Volume', 'pe': 'Price to Earning-Median PE-EPS',
           'mcap_sales': 'Market Cap to Sales-Median Market Cap to Sales-Sales'}
a = sys.argv[1:]
refresh, recheck = '--refresh' in a, '--recheck-empty' in a
workers = int(a[a.index('--workers') + 1]) if '--workers' in a else 1
if '--csv' in a:
    todo = [(r['sym'], r.get('screener_id') or None) for r in csv.DictReader(open(a[a.index('--csv') + 1], encoding='utf-8'))]
else:
    skip = {a.index('--workers') + 1} if '--workers' in a else set()
    todo = [(s, None) for i, s in enumerate(a) if not s.startswith('--') and i not in skip]

def has_data(ds):  # the chart answers every date, with None where there's no value
    return any(p[1] not in (None, '') for v in ds.values() for p in (v or []) if len(p) > 1)

async def one(client, sym, cid):
    out = os.path.join('data', 'companies', sym, 'scr', 'history.json')
    if os.path.exists(out) and not refresh:
        if not recheck:
            return 'cached'
        old = json.load(open(out, encoding='utf-8'))
        if old.get('standalone_checked') or all(has_data((old['data'].get(k) or {}).get('datasets') or {}) for k in QUERIES):
            return 'cached'
        cid = cid or old['args'].get('company_id')
    if not cid:
        cid = (await fetch_company_page(sym, 'consolidated')).company_id
    series = {}
    for key, q in QUERIES.items():
        for consolidated in (True, False):  # consolidated where the company files it, else standalone
            # standalone = no consolidated parameter at all: any value, even '' or 'false', returns the consolidated series
            params = {'q': q, 'days': 10000, **({'consolidated': 'true'} if consolidated else {})}
            r = await client.get_json(f'/api/company/{cid}/chart/', params=params)
            ds = {d.get('metric') or d.get('label'): d.get('values') for d in (r or {}).get('datasets', [])}
            if has_data(ds):
                series[key] = {'consolidated': consolidated, 'datasets': ds}
                break
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({'fetched_at': dt.datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S'), 'via': 'screener-public',
               'tool': 'chart', 'args': {'symbol': sym, 'company_id': cid, 'days': 10000}, 'standalone_checked': True, 'data': series},
              open(out, 'w', encoding='utf-8'), ensure_ascii=False)
    return 'saved'

async def main():
    client = await get_client()
    n429 = [0]
    cool = client._cool_down
    def counted(sec):  # count 429/503 cooldowns and widen the gap between requests
        n429[0] += 1
        sc._MIN_INTERVAL = min(sc._MIN_INTERVAL + 0.05, 3.0)
        cool(sec)
    client._cool_down = counted
    counts, t0 = {}, time.monotonic()
    batch = list(todo)
    for wait in (0,) + RETRY_WAITS:  # failed companies are fetched again after each pause (429 cooldowns, dropped connections)
        if not batch:
            break
        if wait:
            print(f'retrying {len(batch)} failed companies in {wait} s', flush=True)
            await asyncio.sleep(wait)
        failed, q, done = [], asyncio.Queue(), [0]
        for x in batch:
            q.put_nowait(x)

        async def worker():
            while not q.empty():
                sym, cid = q.get_nowait()
                try:
                    k = await one(client, sym, cid)
                    counts[k] = counts.get(k, 0) + 1
                except Exception as e:  # one company's failure doesn't stop the run
                    failed.append(((sym, cid), f'{sym}: {type(e).__name__}: {e}'[:200]))
                done[0] += 1
                if done[0] % 100 == 0:
                    print(f'{done[0]}/{len(batch)} {counts} failed {len(failed)} cooldowns {n429[0]} gap {sc._MIN_INTERVAL:.2f}s '
                          f'{int(time.monotonic() - t0)}s', flush=True)
        await asyncio.gather(*(worker() for _ in range(workers)))
        batch = [x for x, _ in failed]
    print(f'done {len(todo)}: {counts}; still failed {len(failed)}; cooldowns {n429[0]}; gap {sc._MIN_INTERVAL:.2f}s')
    for _, f in failed[:50]:
        print('  ', f)
    if failed:
        sys.exit(2)

RETRY_WAITS = tuple(int(x) for x in os.environ.get('RETRY_WAITS', '90,300').split(','))  # env: tests only

asyncio.run(main())
