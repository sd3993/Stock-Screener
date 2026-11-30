"""BSE APIs for companies NSE doesn't cover: CLI-first via the global BSE tool, with browser fallback.

Primary CLI mode (from project root):
  python -I scripts/bse_fetch.py fetch SYM [SYM ...] [--syms-file list.txt]
      [--items pledge,shp,results,actions,announcements,annual_reports,shp_list,shp_summary,detailed_results]
      [--days 365] [--qtrid 131.00] [--skip-saved]
  A numeric SYM is the BSE scrip code (screener names BSE-only companies by it).
  Writes data/companies/<SYM>/bse/<item>.json as {fetched_at (IST), via: "bse-cli", url, data} (or error).
  Exits 0 on success, 1 on partial/missing symbol or item error, 2 on transport/block error (use browser fallback).

Temporary browser fallback (only if CLI fetch fails):
  1. python -I scripts/bse_fetch.py job SYM [SYM ...] [--items pledge,shp,results,actions,announcements] [--days 365]
  2. browser tab on https://www.bseindia.com/: once per tab, run scripts/bse_fetch.js; then run __bseRun(<job>)
  3. poll JSON.stringify({d: __bse.done, f: __bse.finished, e: __bse.errors.length}) until f is true
  4. collect JSON.stringify({BSEOUT: __bse.job.syms, out: __bse.out, errors: __bse.errors, pad: ' '.repeat(16000)})
     and pass the saved result file to: python -I scripts/bse_fetch.py save <tool-results file>
"""
import datetime as dt
import json
import os
import sys

if __name__ == '__main__' and {'-h', '--help'} & set(sys.argv[1:]):
    print(__doc__)
    sys.exit(0)

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
ITEMS = ['pledge', 'shp', 'results', 'actions', 'announcements']
args = sys.argv[1:]


def opt(name, default=None):
    if name in args:
        i = args.index(name)
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return default


def _save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def cmd_fetch():
    bse_dir = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'bse')
    if bse_dir not in sys.path:
        sys.path.insert(0, bse_dir)
    import bse_tool

    items = (opt('--items') or ','.join(ITEMS)).split(',')
    days = int(opt('--days') or '365')
    qtrid = opt('--qtrid')
    syms_file = opt('--syms-file')
    skip_saved = '--skip-saved' in args
    if skip_saved:
        args.remove('--skip-saved')
    syms = args[1:]
    if syms_file:
        syms += [l.strip() for l in open(syms_file, encoding='utf-8') if l.strip()]
    if not syms or any(i not in bse_tool.ALL_ITEMS for i in items):
        sys.exit('usage: bse_fetch.py fetch SYM [SYM ...] [--syms-file FILE] [--items ' + ','.join(bse_tool.ALL_ITEMS) + ']')

    session = bse_tool.get_session()
    codes = bse_tool.resolve_codes(session, syms)
    now = dt.datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S')
    had_err = False
    for sym in syms:
        out_dir = os.path.join('data', 'companies', sym, 'bse')
        if skip_saved and all(os.path.exists(os.path.join(out_dir, f'{i}.json')) for i in items):
            continue
        code = codes.get(sym)
        if not code:
            print(sym, 'not on BSE list')
            had_err = True
            continue
        got = []
        for item in items:
            try:
                url, data = bse_tool.fetch_item(session, code, item, days=days, qtrid=qtrid)
                _save_json(os.path.join(out_dir, f'{item}.json'), {'fetched_at': now, 'via': 'bse-cli', 'url': url, 'data': data})
                got.append(item)
            except Exception as e:
                had_err = True
                _save_json(os.path.join(out_dir, f'{item}.json'), {'fetched_at': now, 'via': 'bse-cli', 'url': None, 'data': None, 'error': f'{type(e).__name__}: {e}'})
                got.append(f'{item}(error)')
        print(sym, code, ' '.join(got), flush=True)
    sys.exit(1 if had_err else 0)


if args[:1] == ['fetch']:
    try:
        cmd_fetch()
    except SystemExit:
        raise
    except Exception as e:
        print(f'bse_fetch error: {type(e).__name__}: {e}', file=sys.stderr)
        sys.exit(2)
elif args[:1] == ['job'] and len(args) > 1:
    items = (opt('--items') or ','.join(ITEMS)).split(',')
    days = int(opt('--days') or '365')
    if any(i not in ITEMS for i in items):
        sys.exit('items: ' + ','.join(ITEMS))
    today = dt.datetime.now(IST).date()
    print(json.dumps({'syms': args[1:], 'items': items, 'from': (today - dt.timedelta(days=days)).strftime('%Y%m%d'),
                      'to': today.strftime('%Y%m%d')}, separators=(',', ':')))
elif args[:1] == ['save'] and len(args) == 2:
    d = json.load(open(args[1], encoding='utf-8'))
    text = ''.join(x.get('text', '') for x in d) if isinstance(d, list) else str(d)
    v = json.loads(text.split('\n\n(captured at origin')[0].strip())
    if isinstance(v, str):
        v = json.loads(v)
    if 'BSEOUT' not in v:
        sys.exit('not a bse_fetch result (no BSEOUT): nothing saved')
    now = dt.datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S')
    for sym in v['BSEOUT']:
        o = v['out'].get(sym)
        if not o:
            print(sym, 'not fetched (tab stopped early?)'); continue
        if not o.get('code'):
            print(sym, 'not on BSE list'); continue
        out_dir = os.path.join('data', 'companies', sym, 'bse')
        got = []
        for item, r in o.items():
            if item == 'code':
                continue
            env = {'fetched_at': now, 'via': 'bse-browser', 'url': r.get('url'), 'data': r.get('data')}
            if 'error' in r:
                env['error'] = r['error']
            _save_json(os.path.join(out_dir, item + '.json'), env)
            got.append(item + ('(error)' if 'error' in r else ''))
        print(sym, o['code'], ' '.join(got))
    if v.get('errors'):
        print('errors:', '; '.join(v['errors']))
else:
    sys.exit('usage: bse_fetch.py fetch SYM ... | job SYM ... | save <tool-results file>')
