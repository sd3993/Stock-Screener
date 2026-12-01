"""S6/S8/S10: a company's exchange items (filings, insider trades, shareholding, pledge, actions, ...) through the global
NSE and BSE tools, in their shared row layouts (fields: each tool's --help), saved to data/companies/<SYM>/nse/ and bse/.
  python -I scripts/exch_company.py SYM [SYM ...] [--syms-file list.txt] [--items a,b] [--days 1100] [--quarters 12]
      [--skip-saved] [--nse-only]
Which exchange:
  - an NSE symbol: every NSE item (announcements, insider, shp, pledge, sast, actions, results, annual_reports, rpt) and,
    when listed on BSE too, every item BSE also has (announcements, insider, shp, pledge, actions, results,
    annual_reports); --nse-only skips BSE (e.g. a bulk announcement refresh).
  - a BSE code (a company listed only on BSE): every BSE item.
  - a symbol NSE has nothing for that is missing from NSE's newest saved equity lists (data/market; a delisting, a
    symbol change, a typo) gets a line saying so and whether BSE has it (NSE answers unknown symbols with empty lists);
    when BSE has nothing either, its folder is removed if it holds only those empty files.
Symbols are taken in upper case, once each; a symbols file may start with a byte-order mark.
Comparison (companies on both): the two copies are compared item by item (the global exchange module's compare: rules
  in its docstring) into data/companies/<SYM>/exch_compare.json {compared_at, flags {item: counts}, items {item:
  {compared, counts, differences, nse_only, bse_only}}}; a company with any flag gets a line "compare SYM: ..." and is
  named in the last line. Differences in a filed figure (shareholding, pledge, a trade) mean the exchanges' copies
  disagree: read the filing. One-sided rows are filings or trades only one exchange lists (announcements: only the
  categories sast, insider_trading, acquisition, fund_raise, credit_rating, buyback count; the rest differ in titling).
  wf_lib.exch reads NSE's rows first, BSE's where NSE has none or starts later, and both exchanges' insider trades.
--items limits both exchanges to those items (BSE-only items, e.g. shp_summary, need --qtrid via bse_tool.py directly).
--skip-saved skips items already saved complete. An item still incomplete after the tools' own retries is fetched again
once more after 60 s at the end of the run. Prints one line per company and exchange; exit 0 all complete, 1 some item
still incomplete (named in the last line). Read the saved items with wf_lib.exch(sym, item).
"""
import datetime as dt, json, os, sys, time
if __name__ == '__main__' and {'-h', '--help'} & set(sys.argv[1:]):
    print(__doc__)
    sys.exit(0)
T = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools')
sys.path.insert(0, os.path.join(T, 'nse'))
sys.path.insert(0, os.path.join(T, 'bse'))
import nse_tool, bse_tool  # noqa: E402
from nse_tool import X  # noqa: E402  the shared module (exch_items)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import COMPANIES_DIR  # noqa: E402

def opt(a, name, default=None):
    if name in a:
        i = a.index(name)
        v = a[i + 1]
        del a[i:i + 2]
        return v
    return default


def nse_listed():
    """Symbols in NSE's newest saved mainboard and SME equity lists (data/market), or an empty set when none is saved."""
    import csv, glob
    out = set()
    for pat in ('EQUITY_L_*.csv', 'SME_EQUITY_L_*.csv'):
        files = sorted(glob.glob(os.path.join('data', 'market', pat)))
        if files:
            with open(files[-1], encoding='utf-8-sig') as f:
                out |= {(r.get('SYMBOL') or '').strip().upper() for r in csv.DictReader(f)}
    return out


def run(exchange, syms, items, o, skip, sessions):
    if not syms or not items:
        return {}
    tool = nse_tool if exchange == 'nse' else bse_tool
    resolve = (lambda s, xs: {x: x for x in xs}) if exchange == 'nse' else bse_tool.resolve_codes
    if exchange not in sessions:
        sessions[exchange] = tool.get_session()
    return X.fetch_many(exchange, syms, items, o, COMPANIES_DIR, True, skip, tool.get_session, resolve, tool.fetch_one,
                        session=sessions[exchange])


def main():
    a = sys.argv[1:]
    f = opt(a, '--syms-file')
    sel = opt(a, '--items')
    o = {'days': int(opt(a, '--days') or 1100), 'quarters': int(opt(a, '--quarters') or 12), 'qtrid': None}
    skip, nse_only = '--skip-saved' in a, '--nse-only' in a
    syms = [x for x in a if not x.startswith('--')] + ([l.strip() for l in open(f, encoding='utf-8-sig') if l.strip()] if f else [])
    syms = list(dict.fromkeys(s.strip().upper() for s in syms if s.strip()))  # NSE symbols are upper case; no repeats
    if not syms:
        sys.exit(__doc__)
    nse_syms = [s for s in syms if not s.isdigit()]
    bse_only = [s for s in syms if s.isdigit()]
    pick = lambda items: [i for i in items if not sel or i in sel.split(',')]
    sessions = {}
    res = {}

    def merge(r, ex):
        for s, items in r.items():
            for i, v in items.items():
                res[(s, ex, i)] = v

    merge(run('nse', nse_syms, pick(X.COMMON_ITEMS), o, skip, sessions), 'nse')
    if not nse_only:  # a company on both exchanges: every item BSE also has, so the two copies can be compared
        merge(run('bse', nse_syms, pick(bse_tool.SHARED_ITEMS), o, skip, sessions), 'bse')
    merge(run('bse', bse_only, pick(bse_tool.SHARED_ITEMS), o, skip, sessions), 'bse')
    listed = nse_listed()
    for s in nse_syms:  # NSE answers an unknown symbol with empty lists, which would read as a company with no filings
        if listed and s not in listed and not any(load_rows(s, 'nse', i) for i in X.COMMON_ITEMS):
            on_bse = any(load_rows(s, 'bse', i) for i in bse_tool.SHARED_ITEMS)
            print(f'{s}: NSE has nothing for this symbol and its saved equity lists (data/market) lack it: a delisting, '
                  f'a symbol change or a typo; BSE: {"listed" if on_bse else "nothing either"}', flush=True)
            if not on_bse:
                drop_empty_folder(s)
    again = [(s, ex, i) for (s, ex, i), v in res.items() if v == 'incomplete']
    if again:  # one more pass for what the tools' own retries left incomplete
        print(f'{len(again)} items incomplete; fetching them again in 60 s', flush=True)
        time.sleep(60)
        for ex in ('nse', 'bse'):
            for s in sorted({s for s, e, _ in again if e == ex}):
                merge(run(ex, [s], [i for s2, e, i in again if s2 == s and e == ex], o, False, sessions), ex)
    flagged = []
    for s in nse_syms:
        line = compare_company(s)
        if line:
            flagged.append(s)
            print(line, flush=True)
    bad = sorted(f'{s} {ex} {i}' for (s, ex, i), v in res.items() if v == 'incomplete')
    print(f'done {len(syms)} companies; incomplete: {", ".join(bad) or "none"}; '
          f'NSE/BSE differences flagged for: {", ".join(flagged) or "none"}')
    return 1 if bad else 0


def drop_empty_folder(sym):
    """Removes data/companies/<SYM>/ when it holds only this script's empty exchange files (an unknown symbol)."""
    import shutil
    d = os.path.join(COMPANIES_DIR, sym)
    for root, dirs, files in os.walk(d):
        rel = os.path.relpath(root, d)
        if rel not in ('.', 'nse', 'bse') or (rel == '.' and files):
            return
        for fn in files:
            if not fn.endswith('.json') or load_rows(sym, rel, fn[:-5]):
                return
    shutil.rmtree(d)
    print(f'{sym}: removed its empty folder', flush=True)


def load_rows(sym, ex, item):
    try:
        with open(os.path.join(COMPANIES_DIR, sym, ex, item + '.json'), encoding='utf-8') as f:
            env = json.load(f)
        return None if env.get('incomplete') else (env.get('data') or {}).get('rows')
    except (OSError, ValueError):
        return None


def compare_company(sym):
    """Compares the saved NSE and BSE copies (exch_items.compare) into data/companies/<SYM>/exch_compare.json; returns a
    line naming each item with differences or one-sided rows, or '' when everything compared agrees."""
    nse = {i: load_rows(sym, 'nse', i) for i in X.COMMON_ITEMS}
    bse = {i: load_rows(sym, 'bse', i) for i in X.COMMON_ITEMS}
    if not any(bse.values()) or not any(nse.values()):
        return ''
    res = X.compare(nse, bse)
    flags = {k: v['counts'] for k, v in res.items() if any(v['counts'].values())}
    X.save_json(os.path.join(COMPANIES_DIR, sym, 'exch_compare.json'),
                {'compared_at': dt.datetime.now(X.IST).strftime('%Y-%m-%d %H:%M:%S'), 'flags': flags, 'items': res})
    return (f'compare {sym}: ' + '; '.join(f'{k} ' + ', '.join(f'{n} {w}' for w, n in c.items() if n) for k, c in flags.items())
            if flags else '')


if __name__ == '__main__':
    sys.exit(main())
