"""S12 and S14 by script: writes agreed analyses and allocation decisions into the Google Sheet through
google_sheets.py (RAW values), reads every written cell back and compares it. Layout: sources/sheet.md.
  python -I scripts/sheet_write.py listing SYM... [--hold SYM...] [--watch SYM...] [--dry-run]   (S12, workflow/s12_listing.md)
  python -I scripts/sheet_write.py allocation [--dry-run]                         (S14, workflow/s13_allocation.md)
listing inputs: each company's agreed analysis (thesis.py's agreed(): the highest recheck<N>.json in its newest
  runs/companies/<SYM>/<YYYY-MM>/ folder), its scr/overview.json (name, NSE/BSE code; run scr_company.py --only overview
  first), the run quarter, runs/verdict_history.csv. Stored price (H): Kite's last traded price, one batch call for every
  company in the call (wf_lib.kite_prices: the NSE symbol with Kite's series suffix, else the BSE code; Kite's equity list
  saved once a day in data/kite/equity_instruments.json; the Kite wrapper retries network errors); a company with
  no Kite price takes screener's current price from its overview. Each company's line names the price and its source;
  Kite's misses print as "KITE: ...". --hold SYM: an S9 "hold": only a verdict-history
  row ("markers held, results <run quarter>"), copied from the company's last row.
listing writes, per company: its Data row (found by ticker in A2:A300, else the first empty row; none: "NO FREE ROW",
  that company skipped, exit 3) in A:T, X:AC, BB, BC and BF:BI (columns in DATA in the script; never U, V, which are S14's):
  A:J and X:AC, BC, BF the identity, figures and notes; BG the moat verdict (None/Narrow/Wide); BH reject_points, one "- " line each; BI revisit_if.trigger plus " (by <by>)"; BB "Y" when rerating_evidence is non-blank, else "N";
  K the status capitalised (List / Watch / Reject / Hold / Exit);
  L visible_until; M years; N eps_end_base; O eps_end_bear; P exit_pe; Q watch.waiting_for plus " (by <due>)" when the
  watch has a due date; R watch.evidence_so_far; S watch.next_check (Q:S blank without a watch); T "Urgent: <event>,
  <event_date>" when exit_call.urgent is true, "Not urgent" when false, blank without an exit_call. Then once for the
  batch: the Data Flags tab (A2:G) rewritten with the listed tickers' old rows replaced by their analyses' data flags,
  sorted by ticker; the pending tab (its name in Data!BA1, A2:E) with each listed company added when its results_used is
  before the run quarter and removed otherwise (its due date: the run quarter's end plus 45 days, 60 when that quarter
  ends the company's financial year); one runs/verdict_history.csv row per company, verdict "<status>, visible
  until <visible_until> (<years>y), <discovery_stage>, non-negotiables <nonneg_overall>", reason the analysis's
  what_changed line ("first listing" for a company with no earlier row). A company that has an earlier verdict-history
  row but a blank what_changed is refused: written nowhere (no Data, flags, pending or history row), printed as
  "NO WHAT-CHANGED LINE: <sym>"; the others are still handled and the script exits 5 (5 wins over 3).
--watch SYM: a company on watch with no analysis yet (a gate WATCH's price or growth watch, or an upcoming theme's watch):
  runs/companies/<SYM>/<YYYY-MM>/watch.json from the newest quarter folder holding one (written by gate_merge.py or
  sectors.py themes). An agreed analysis (recheck<N>.json) in that folder or a later one wins: the watch is skipped,
  printed. No watch.json: exit 1, nothing written. Its Data row (found or placed as above): A:D the identity, E sector,
  F results_used, G analysed_on, H the stored price (as above), K "Watch", Q waiting_for plus " (by <due>)" when due is set, R
  evidence_so_far, S next_check, AA "Analysis pending: price watch, buy below Rs <buy_below>", "Analysis pending:
  growth watch, <CAGR without the drag>% without the drag" or "Analysis pending: theme watch (<theme name>)", AC the watch.json path, every other written column blank (a stale analysis value is
  cleared). Its verdict-history row: verdict "watch (<kind> watch, analysis pending)", reason "first listing" when the
  company has no earlier row, else "<kind> watch from <source>". The what_changed refusal does not apply; watch
  companies get no Data Flags or pending-tab change.
allocation inputs: <run>/allocation/recheck<N>.json (highest N; the S13 format in workflow/s13_allocation.md) and
  <run>/holdings.csv. Writes Holdings F (status) and M (notes, followed by "| Swap candidate: <SYM> (base-case CAGR
  +<gap> pts): <why>" when the holding has a swap) on each holding's row (found by ticker in Z); clears the
  written columns of sold rows (Qty 0: B, C, D, F, M, N, O, P, Q, V, Z; never deletes a row); rewrites the Allocation
  block rows 2-100, columns B, C, D, E, H, I (trim_above, a weight), N, Z (rows past the last position cleared); rewrites
  Data U2:V300 as one block: U top_up.waiting_for and V top_up.next_check on the row of each ticker whose allocation row
  has a top_up, every other row blank (stale top-ups disappear); checks the Holdings data columns C (qty) and D (avg
  cost) against <run>/holdings.csv and reports any difference (exit 4), writing neither.
Safety: every written column is checked against the formula columns listed in sources/sheet.md;
  one in the map stops the script before any write. Writes go per company (Data) and per tab block, each through
  wf_lib.sheet_put, which splits a write into values.batchUpdate calls of at most ~20 KB of command line at range or
  row boundaries (a row is never split). After writing, every written range is read back and compared cell
  by cell (numbers as numbers, text exactly); a difference is rewritten once, then the script fails (exit 4) naming
  the cells. Google login missing or an auth error: exit 2, nothing written after the failing call.
allocation --check [--file F]: the allocation file's arithmetic (F, else the highest <run>/allocation/recheck<N>.json, else
  main.json), no sheet access; run by S13 after deciding and by each S13R recheck. BREACH lines: a target weight not a
  fraction, a target value not weight x portfolio value (the median of value/weight), a missing trim line or a target
  above it, weights plus caps.liquid over 100%, a sector with more than 2 stocks or above its 25% line while it has a Buy
  or Add, bent-rule names (agreed analysis has bent rules or non-negotiables Bent) over 30%, emerging companies (sector
  marked emerging in <run>/sectors.json; participants sit in their main business's sector) over 20%, government-dependent
  rows (each allocation row's "government": true/false, required) over 25%, a caps figure that differs from what the rows
  add to, a holding in <run>/holdings.csv with no decision, a Trim at or below its trim line (current weight from
  holdings.csv), a Full exit whose notes don't say urgent or not urgent. NOTE lines (allowed with a logged reason, or a
  gap): a target above ~7%, a trim line above 15%, a sector over 2 stocks or 25% with no buy or add in it, unallocated
  weight, a company outside sector_of.tsv or without an agreed analysis. Saves check_<file name> beside the file; exit 0
  no breaches, 3 breaches. The allocation write (and its --dry-run) runs the same checks first and refuses (exit 3) on
  any breach, before reading or writing the sheet.
--dry-run: reads the sheet (no writes) and saves the exact write plan (every range and its values, the Sheets API calls they
  split into with each call's body size, plus the read-back
  expectations) to <run>/sheet_plan_<listing|allocation>_<time>.json, and prints a summary. The plan is what a light-tier
  subagent would apply if the script can't run.
"""
import argparse, datetime as dt, glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wf_lib as W
from config import analysis_dirs, company_runs_dir, run_dir, shared_path

DATA_FIRST, DATA_LAST = 2, 300
DATA = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R', 'S', 'T',
        'X', 'Y', 'Z', 'AA', 'AB', 'AC', 'BB', 'BC', 'BF', 'BG', 'BH', 'BI']
TOPUP = ['U', 'V']   # Data top-up columns, written by allocation
VH_FIELDS = ['date', 'quarter_folder', 'sym', 'results_used', 'verdict', 'reason']
HOLD_FIRST, HOLD_LAST = 2, 100
SOLD_CLEAR = ['B', 'C', 'D', 'F', 'M', 'N', 'O', 'P', 'Q', 'V', 'Z']
ALLOC_COLS = ['B', 'C', 'D', 'E', 'H', 'I', 'N', 'Z']
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


class Fail(Exception):
    def __init__(self, msg, code):
        super().__init__(msg)
        self.code = code


def formula_cols(path=os.path.join('sources', 'sheet.md')):
    """{tab: set of column letters} from the "Formula columns" line of sources/sheet.md, e.g. "Data AD:AZ, BA, BD; ..."."""
    txt = open(path, encoding='utf-8').read()
    m = re.search(r'\*\*Formula columns \(never written\):\*\*\s*(.+)', txt)
    if not m:
        raise Fail(f'{path}: no "Formula columns (never written):" line to check the column map against', 1)
    out = {}
    for part in m.group(1).split(';'):
        part = part.strip().rstrip('.')
        if not part:
            continue
        tab, cols = part.split(' ', 1)
        s = set()
        for c in cols.split(','):
            c = c.strip()
            if ':' in c:
                a, b = c.split(':')
                s |= {W.col_letters(i) for i in range(W.col_index(a), W.col_index(b) + 1)}
            elif c:
                s.add(c)
        out[tab] = s
    return out


def check_map(tab, cols, fc):
    bad = sorted(set(cols) & fc.get(tab, set()), key=W.col_index)
    if bad:
        raise Fail(f'REFUSED: the {tab} column map includes formula columns {bad} (formula columns: sources/sheet.md)', 1)


def num_or_blank(x):
    return '' if x is None else x


def data_row(a, ov, run_q, price=None):
    """The Data row's written cells {column: value} for one agreed analysis; H is price (Kite's), else screener's."""
    w, x = a.get('watch') or {}, a.get('exit_call')
    st = str(a.get('status') or '')
    exitc = '' if not x else (f"Urgent: {x.get('event') or ''}, {x.get('event_date') or ''}" if x.get('urgent') is True
                              else 'Not urgent' if x.get('urgent') is False else '')
    wait = (f"{w.get('waiting_for') or ''}" + (f" (by {w['due']})" if w.get('due') else '')) if w else ''
    nse, bse = (ov or {}).get('nse_code'), (ov or {}).get('bse_code')
    code = nse or bse or a['sym']
    kill = ' '.join(x for x in (str(a.get('kill_condition') or ''), f"Review: {a['review_date']}" if a.get('review_date') else '') if x)
    return {
        'A': a['sym'], 'B': f'NSE:{nse}' if nse else f'BOM:{bse}' if bse else f'NSE:{a["sym"]}',
        'C': f'https://www.screener.in/company/{code}/consolidated/', 'D': (ov or {}).get('name') or a.get('name') or '',
        'E': a.get('sector') or '', 'F': a.get('results_used') or '', 'G': a.get('analysed_on') or '',
        'H': num_or_blank(price if price is not None else (ov or {}).get('current_price')),'I': num_or_blank(a.get('eps_ttm_normalised')),
        'J': num_or_blank(a.get('eps_y1_base')),
        'K': st[:1].upper() + st[1:], 'L': a.get('visible_until') or '', 'M': num_or_blank(a.get('years')),
        'N': num_or_blank(a.get('eps_end_base')), 'O': num_or_blank(a.get('eps_end_bear')), 'P': num_or_blank(a.get('exit_pe')),
        'Q': wait, 'R': w.get('evidence_so_far') or '', 'S': w.get('next_check') or '', 'T': exitc,
        'X': a.get('evidence_quality') or '',
        'Y': a.get('nonneg_overall') or '', 'Z': '; '.join(map(str, a.get('bent_rules') or [])), 'AA': a.get('thesis') or '',
        'AB': kill, 'AC': a.get('_file', ''), 'BB': 'Y' if str(a.get('rerating_evidence') or '').strip() else 'N',
        'BC': ', '.join(map(str, a.get('nonneg_failed') or [])), 'BF': a.get('discovery_stage') or '',
        'BG': str((a.get('moat') or {}).get('verdict') or '').capitalize(),
        'BH': '\n'.join(f'- {p}' for p in (a.get('reject_points') or [])), 'BI': revisit(a.get('revisit_if'))}


def money(x):
    v = W.fnum(x)
    return '' if v is None else f'{v:,.0f}' if v.is_integer() else f'{v:,.2f}'


def watch_row(w, ov, run_q, path, price=None):
    """The Data row's written cells for a watch.json (no analysis yet): identity, sector, results_used, analysed_on,
    stored price, K "Watch", Q:S from its watch, AA the pending note, AC its path; every other written column blank."""
    kind = w.get('kind') or ''
    note = (f"Analysis pending: price watch, buy below Rs {money(w.get('buy_below'))}" if kind == 'price' and money(w.get('buy_below'))
            else 'Analysis pending: price watch' if kind == 'price'
            else (f"Analysis pending: growth watch, {W.fnum(w.get('cagr_without_drag')) * 100:.1f}% without the drag"
                  if W.fnum(w.get('cagr_without_drag')) is not None else 'Analysis pending: growth watch') if kind == 'growth'
            else f"Analysis pending: theme watch ({(w.get('theme') or {}).get('name') or ''})")
    cells = data_row({'sym': w['sym'], 'name': w.get('name'), 'sector': w.get('sector'), 'results_used': w.get('results_used'),
                      'analysed_on': w.get('analysed_on'), 'status': 'watch', 'watch': w.get('watch') or {},
                      'thesis': note, '_file': path}, ov, run_q, price)
    cells['BB'] = ''  # data_row's "N" means "no re-rating evidence", an analysis's finding; a watch has none yet
    return cells


def load_watch(sym):
    """(watch, path, '') from the company's newest runs/companies/<SYM>/<YYYY-MM>/ folder holding a watch.json, or
    (None, None, why); why starts with 'analysis' when an agreed analysis (recheck<N>.json) in that folder or a later
    one wins."""
    dirs = analysis_dirs(sym)
    wd = [d for d in dirs if os.path.exists(os.path.join(d, 'watch.json'))]
    if not wd:
        return None, None, f'no watch.json in {company_runs_dir(sym)}/<YYYY-MM>/'
    later = dirs[dirs.index(wd[-1]):]
    ag = [d for d in later if any(re.match(r'recheck\d+\.json$', os.path.basename(f)) for f in glob.glob(os.path.join(d, 'recheck*.json')))]
    if ag:
        return None, None, f'analysis: the agreed analysis in {ag[-1]} wins over {os.path.join(wd[-1], "watch.json")}'
    p = os.path.join(wd[-1], 'watch.json')
    try:
        w = W.read_json(p)
    except ValueError as e:
        return None, None, f'{p}: not JSON ({e})'
    w.setdefault('sym', sym)
    return w, p.replace('\\', '/'), ''


def revisit(r):
    """Data BI: the revisit trigger, with ' (by <date>)' when dated."""
    r = r or {}
    return ' '.join(x for x in (str(r.get('trigger') or ''), f"(by {r['by']})" if r.get('by') else '') if x)


def row_ranges(tab, row, cells):
    """Contiguous column runs of {col: value} on one row -> [(range, [[values]])]."""
    cols = sorted(cells, key=W.col_index)
    out, run = [], []
    for c in cols:
        if run and W.col_index(c) != W.col_index(run[-1]) + 1:
            out.append(run)
            run = []
        run.append(c)
    if run:
        out.append(run)
    q = W.quote_tab(tab)
    return [(f'{q}!{r[0]}{row}:{r[-1]}{row}', [[cells[c] for c in r]]) for r in out]


def same(a, b):
    """A written value against its read-back (RAW: text stays text, numbers numbers, booleans booleans)."""
    if a in ('', None) and b in ('', None):
        return True
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9 * max(1, abs(a))
    return type(a) is type(b) and a == b


def readback(plan):
    """Cells in plan whose sheet value differs: [(range, i, j, expected, got)]."""
    got = W.sheet_get([r for r, _ in plan])
    bad = []
    for (rng, vals), g in zip(plan, got):
        for i, row in enumerate(vals):
            for j, v in enumerate(row):
                gv = g[i][j] if i < len(g) and j < len(g[i]) else ''
                if not same(v, gv):
                    bad.append((rng, i, j, v, gv))
    return bad


def apply(plan, dry, kind, run, extra=None):
    """Write the plan in one batch, read back, rewrite once, fail on a second difference; or save it (--dry-run)."""
    if dry:
        p = os.path.join(run, f'sheet_plan_{kind}_{dt.datetime.now(IST):%Y%m%d_%H%M%S}.json')
        calls = [{'ranges': [r for r, _ in c], 'body_chars': len(json.dumps(
            {'valueInputOption': 'RAW', 'data': [{'range': r, 'values': v} for r, v in c]}))} for c in W.put_chunks(plan)]
        W.write_json(p, {'kind': kind, 'value_input_option': 'RAW', 'writes': [{'range': r, 'values': v} for r, v in plan],
                         'api_calls': calls,
                         'read_back': 'read every range with valueRenderOption UNFORMATTED_VALUE and compare cell by cell',
                         **(extra or {})})
        return p
    W.sheet_put(plan)
    bad = readback(plan)
    if bad:
        redo = {r for r, *_ in bad}
        W.sheet_put([x for x in plan if x[0] in redo])
        bad = readback(plan)
        if bad:
            raise Fail('READ-BACK MISMATCH after one rewrite: ' + '; '.join(f'{r} [{i},{j}] wrote {v!r} got {g!r}' for r, i, j, v, g in bad[:10]), 4)
    return None


def cmd_listing(a):
    run = run_dir()
    rq = re.sub(r'_full$', '', os.path.basename(os.path.normpath(run)))
    fc = formula_cols()
    check_map('Data', DATA, fc)
    check_map('Data Flags', list('ABCDEFG'), fc)
    import thesis as TH
    ana, skipped = {}, []
    for s in a.syms:
        fn, why = TH.agreed(s)
        if not fn:
            skipped.append(f'{s}: {why}')
            continue
        d = W.read_json(fn)
        d['_file'] = fn.replace('\\', '/')
        d.setdefault('sym', s)
        ana[s] = d
    if skipped:
        raise Fail('no agreed analysis: ' + '; '.join(skipped), 1)
    watches, wnotes, wmiss = {}, [], []
    for s in a.watch or []:
        if s in ana:
            wnotes.append(f'{s}: watch skipped (listed from its agreed analysis in this call)')
            continue
        w, p, why = load_watch(s)
        if why.startswith('analysis'):
            wnotes.append(f'{s}: watch skipped ({why[len("analysis: "):]})')
        elif not w:
            wmiss.append(f'{s}: {why}')
        else:
            watches[s] = (w, p)
    if wmiss:
        raise Fail('no watch to list: ' + '; '.join(wmiss), 1)
    vh_path = shared_path('verdict_history.csv')
    vh = W.read_csv(vh_path) if os.path.exists(vh_path) else []
    today = dt.date.today().isoformat()
    vh_rows = []
    for s in a.hold or []:
        prev = [r for r in vh if r['sym'] == s]
        if not prev:
            raise Fail(f'--hold {s}: no earlier verdict-history row to carry forward', 1)
        vh_rows.append({'date': today, 'quarter_folder': os.path.basename(os.path.normpath(run)), 'sym': s,
                        'results_used': prev[-1]['results_used'], 'verdict': prev[-1]['verdict'], 'reason': f'markers held, results {rq}'})
    plans, report = [], list(wnotes)
    # a company listed before needs the analysis's what_changed line: without it, it is written nowhere
    refused = [s for s in ana if any(x['sym'] == s for x in vh) and not str(ana[s].get('what_changed') or '').strip()]
    for s in refused:
        ana.pop(s)
        report.append(f'NO WHAT-CHANGED LINE: {s} (listed before; its agreed analysis has no what_changed); not written')
    if ana or watches:
        tick, ba1, flags = W.sheet_get(['Data!A2:A300', 'Data!BA1', "'Data Flags'!A2:G500"])
        if ana:
            pend_name = ba1[0][0] if ba1 and ba1[0] else ''
            if not re.match(r'^Pending .* results$', str(pend_name)):
                raise Fail(f'Data!BA1 holds {pend_name!r}, not a pending tab name: run run.py setup --sheet-only', 1)
            pq = W.quote_tab(pend_name)
            pend, = W.sheet_get([f'{pq}!A2:E500'])
        rows = {str(r[0]): DATA_FIRST + i for i, r in enumerate(tick) if r and str(r[0]).strip()}
        used = set(rows.values())
        free = [r for r in range(DATA_FIRST, DATA_LAST + 1) if r not in used]
        nofree = []
        ovs = {s: W.scr(s, 'overview') for s in list(ana) + list(watches)}
        kp, kwarn = W.kite_prices(list(ovs), {s: (o or {}).get('bse_code') for s, o in ovs.items()})
        report += [f'KITE: {x}' for x in kwarn]

        def price(s):
            if s in kp:
                return kp[s]['price'], f"Kite {kp[s]['key']}"
            sp = W.fnum((ovs[s] or {}).get('current_price'))
            return sp, ("screener's (no Kite price)" if sp is not None else 'none (no Kite or screener price)')
        for s, an in ana.items():
            ov = ovs[s]
            if ov is None:
                report.append(f'{s}: no scr/overview.json: name and code missing (run scr_company.py --only overview)')
            r = rows.get(s)
            if r is None:
                if not free:
                    report.append(f'NO FREE ROW for {s} (Data rows {DATA_FIRST}-{DATA_LAST} full); not written')
                    nofree.append(s)
                    continue
                r = free.pop(0)
            pv, src = price(s)
            plans.append((s, row_ranges('Data', r, data_row(an, ov, rq, pv))))
            report.append(f'{s}: Data row {r}, price {pv} from {src}')
            verdict = (f"{an.get('status')}, visible until {an.get('visible_until')} ({an.get('years')}y), "
                       f"{an.get('discovery_stage')}, non-negotiables {an.get('nonneg_overall')}")
            reason = str(an.get('what_changed') or '').strip() or 'first listing'   # refused above when an earlier row exists
            vh_rows.append({'date': today, 'quarter_folder': os.path.basename(os.path.normpath(run)), 'sym': s,
                            'results_used': an.get('results_used'), 'verdict': verdict, 'reason': reason})
        for s, (w, wp) in watches.items():  # a watch: its Data row and a verdict-history row; no flags, no pending row
            ov = ovs[s]
            if ov is None:
                report.append(f'{s}: no scr/overview.json: name and code missing (run scr_company.py --only overview)')
            r = rows.get(s)
            if r is None:
                if not free:
                    report.append(f'NO FREE ROW for {s} (Data rows {DATA_FIRST}-{DATA_LAST} full); not written')
                    nofree.append(s)
                    continue
                r = free.pop(0)
            pv, src = price(s)
            plans.append((s, row_ranges('Data', r, watch_row(w, ov, rq, wp, pv))))
            kind = w.get('kind') or ''
            report.append(f'{s}: Data row {r} ({kind} watch from {wp}), price {pv} from {src}')
            vh_rows.append({'date': today, 'quarter_folder': os.path.basename(os.path.normpath(run)), 'sym': s,
                            'results_used': w.get('results_used'), 'verdict': f'watch ({kind} watch, analysis pending)',
                            'reason': f"{kind} watch from {w.get('source') or wp}" if any(x['sym'] == s for x in vh) else 'first listing'})
        for s in nofree:  # not listed: its flags, pending row and verdict wait for a free row
            ana.pop(s, None)
            watches.pop(s, None)
    if ana:
        # Data Flags: drop the listed tickers' rows, add theirs, sort by ticker, rewrite A2:G (blank rows past the end)
        keep = [r + [''] * (7 - len(r)) for r in flags if r and str(r[0]) not in ana]
        for s, an in ana.items():
            for i, f in enumerate(an.get('data_flags') or [], 1):
                keep.append([s, i, f.get('item', ''), f.get('what_disagreed', ''), str(f.get('values_seen', '')),
                             str(f.get('value_used_and_why', '')), f.get('type', '')])
        keep.sort(key=lambda r: (str(r[0]), W.fnum(r[1]) or 0))
        n_old = len(flags)
        block = keep + [[''] * 7] * max(0, n_old - len(keep))
        tab_plan = []
        if block:
            tab_plan.append((f"'Data Flags'!A2:G{len(block) + 1}", block))
        # pending tab
        pend_rows = [r + [''] * (5 - len(r)) for r in pend if r and str(r[0]) not in ana]
        for s, an in ana.items():
            ru = an.get('results_used') or ''
            try:
                behind = W.q_index(ru) < W.q_index(rq)
            except ValueError:
                behind = True
            if behind:
                end = W.q_end(rq)
                due = end + dt.timedelta(days=60 if W.is_year_end_quarter(s, rq) else 45)
                pend_rows.append([s, (W.scr(s, 'overview') or {}).get('name') or an.get('name', ''), ru, due.isoformat(),
                                  f'analysed on {ru} results; re-run after {rq} results'])
        pend_rows.sort(key=lambda r: str(r[0]))
        pblock = pend_rows + [[''] * 5] * max(0, len(pend) - len(pend_rows))
        if pblock:
            tab_plan.append((f'{pq}!A2:E{len(pblock) + 1}', pblock))
        report.append(f'data flags rows {len(keep)} (was {n_old}); pending rows {len(pend_rows)} (was {len(pend)})')
        plans.append(('_tabs', tab_plan))
    saved = []
    for s, plan in plans:
        if plan:
            p = apply(plan, a.dry_run, f'listing_{s}', run)
            if p:
                saved.append(p)
    if a.dry_run:
        p = os.path.join(run, f'sheet_plan_listing_verdicts_{dt.datetime.now(IST):%Y%m%d_%H%M%S}.json')
        W.write_json(p, {'append_to': vh_path, 'rows': vh_rows})
        saved.append(p)
    elif vh_rows:
        W.append_csv(vh_path, VH_FIELDS, vh_rows)
    for x in report:
        print(x)
    print(f'{len(ana)} listed, {len(watches)} watch rows, {len(a.hold or [])} hold rows; ' + (f'DRY RUN, plans: {saved}' if a.dry_run else
                                                                    f'written and read back; {len(vh_rows)} verdict-history rows'))
    return 5 if refused else 3 if any(x.startswith('NO FREE ROW') for x in report) else 0


CAPS = {'stock_target': 0.07, 'stock_trim': 0.15, 'sector_stocks': 2, 'sector_trim': 0.25, 'government': 0.25,
        'bent_rule': 0.30, 'emerging': 0.20}   # /principles/investing_rules.md: position size and count; allocation and rebalancing
TOL = 0.005


def alloc_file(run, given=None):
    """The allocation file to use: given, else the highest allocation/recheck<N>.json, else allocation/main.json."""
    if given:
        return given
    files = sorted(((int(m.group(1)), f) for f in glob.glob(os.path.join(run, 'allocation', 'recheck*.json'))
                    if (m := re.search(r'recheck(\d+)\.json$', f))))
    if files:
        return files[-1][1]
    p = os.path.join(run, 'allocation', 'main.json')
    return p if os.path.exists(p) else None


def check_allocation(run, path):
    """Arithmetic of an S13 allocation file against the caps in /principles/investing_rules.md: (breaches, notes, computed).
    A breach is a rule the numbers break; a note is allowed only with a logged reason (a target above ~7%, a trim line
    above 15%, a sector above 2 stocks or its 25% line with no buy or add in it) or a gap in the inputs."""
    d = W.read_json(path)
    alloc = [x for x in (d.get('allocation') or []) if str(x.get('action') or '').lower() != 'exit']
    breaches, notes = [], []
    secs = {r['sym']: r.get('sector') or '' for r in W.read_csv(os.path.join(run, 'sector_of.tsv'), '\t')} \
        if os.path.exists(os.path.join(run, 'sector_of.tsv')) else {}
    sj = os.path.join(run, 'sectors.json')
    emerging_ids = {s.get('id') for s in (W.read_json(sj).get('sectors') or []) if s.get('emerging')} if os.path.exists(sj) else set()
    import thesis as TH
    wt = lambda x: W.fnum(x.get('target_weight')) or 0.0
    # math: weights, values, trim lines
    ratios = sorted(W.fnum(x.get('target_value')) / wt(x) for x in alloc if wt(x) > 0 and W.fnum(x.get('target_value')))
    pv = ratios[len(ratios) // 2] if ratios else None
    for x in alloc:
        s, w, tl = x.get('sym'), wt(x), W.fnum(x.get('trim_above'))
        if not 0 <= w <= 1:
            breaches.append(f'{s}: target_weight {w} is not a fraction between 0 and 1')
        if pv and W.fnum(x.get('target_value')) is not None and abs(W.fnum(x['target_value']) - w * pv) > 0.01 * max(w * pv, 1):
            breaches.append(f"{s}: target_value {x['target_value']} is not target_weight x portfolio ({w} x {pv:,.0f} = {w * pv:,.0f})")
        if tl is None:
            breaches.append(f'{s}: no trim_above')
        elif w > tl + 1e-9:
            breaches.append(f'{s}: target_weight {w:.3f} above its trim line {tl:.3f}')
        elif tl > CAPS['stock_trim'] + 1e-9:
            notes.append(f'{s}: trim line {tl:.3f} above 15%: needs a logged higher target')
        if w > CAPS['stock_target'] + 1e-9:
            notes.append(f'{s}: target {w:.3f} above ~7%: needs a reason the analysis and evidence strongly justify')
    total = sum(wt(x) for x in alloc) + (W.fnum((d.get('caps') or {}).get('liquid')) or 0)
    if total > 1 + TOL:
        breaches.append(f'target weights plus liquid add to {total:.3f}, over 100%')
    elif total < 1 - TOL:
        notes.append(f'target weights plus liquid add to {total:.3f}: {1 - total:.3f} unallocated')
    # sectors
    by_sec = {}
    for x in alloc:
        sec = secs.get(x.get('sym'))
        if not sec:
            notes.append(f"{x.get('sym')}: not in the run's sector_of.tsv: its sector caps are not checked")
            continue
        by_sec.setdefault(sec, []).append(x)
    for sec, xs in by_sec.items():
        share, buying = sum(wt(x) for x in xs), [x['sym'] for x in xs if str(x.get('action') or '').lower() in ('buy', 'add')]
        syms = ', '.join(x['sym'] for x in xs)
        if len(xs) > CAPS['sector_stocks']:
            (breaches if buying else notes).append(
                f'sector {sec}: {len(xs)} stocks ({syms})' + (f'; buy/add in it: {", ".join(buying)}' if buying
                                                               else '; extra holdings to flag for the user, not to exit'))
        if share > CAPS['sector_trim'] + TOL:
            (breaches if buying else notes).append(
                f'sector {sec}: {share:.3f} over its 25% trim line ({syms})' + (f'; buy/add in it: {", ".join(buying)}' if buying
                                                                               else '; needs a logged reason, else trim the weakest'))
    # groups
    def bent(sym):
        fn, _ = TH.agreed(sym)
        try:
            an = W.read_json(fn) if fn else None
        except (OSError, ValueError):
            an = None
        if an is None:
            return None
        return bool(an.get('bent_rules')) or str(an.get('nonneg_overall') or '').lower() == 'bent'
    groups = {'bent_rule': [], 'emerging': [], 'government': []}
    for x in alloc:
        s = x.get('sym')
        b = bent(s)
        if b is None:
            notes.append(f'{s}: no agreed analysis: its bent-rule status is not checked')
        elif b:
            groups['bent_rule'].append(x)
        if secs.get(s) in emerging_ids:
            groups['emerging'].append(x)
        if 'government' not in x:
            breaches.append(f'{s}: no "government" flag (true when government-dependent: /principles/investing_rules.md)')
        elif x['government'] is True:
            groups['government'].append(x)
    computed = {k: round(sum(wt(x) for x in v), 4) for k, v in groups.items()}
    for k, v in computed.items():
        if v > CAPS[k] + TOL:
            breaches.append(f"{k} names add to {v:.3f}, over {CAPS[k]:.2f} ({', '.join(x['sym'] for x in groups[k])})")
    big = max(alloc, key=wt, default=None)
    top_sec = max(by_sec.items(), key=lambda kv: sum(wt(x) for x in kv[1]), default=(None, []))
    computed.update({'largest_stock': round(wt(big), 4) if big else 0, 'largest_sector': {'sector': top_sec[0],
                     'share': round(sum(wt(x) for x in top_sec[1]), 4)}, 'total_with_liquid': round(total, 4)})
    stated = d.get('caps') or {}
    for k in ('bent_rule', 'emerging', 'government', 'largest_stock'):
        sv = W.fnum(stated.get(k))
        if sv is None or abs(sv - computed[k]) > TOL:
            breaches.append(f'caps.{k} states {stated.get(k)}, the rows add to {computed[k]}')
    ls = stated.get('largest_sector') or {}
    if ls.get('sector') != computed['largest_sector']['sector'] or abs((W.fnum(ls.get('share')) or 0) - computed['largest_sector']['share']) > TOL:
        breaches.append(f"caps.largest_sector states {ls}, the rows give {computed['largest_sector']}")
    # holdings: every holding decided; a trim only above its trim line; every full exit states its urgency
    hp = os.path.join(run, 'holdings.csv')
    held = {h['sym']: (W.fnum(h.get('qty')) or 0) * (W.fnum(h.get('last_price')) or 0)
            for h in (W.read_csv(hp) if os.path.exists(hp) else []) if (W.fnum(h.get('qty')) or 0) > 0}
    hv = sum(held.values())
    dec = {h.get('sym'): h for h in d.get('holdings') or []}
    trims = {x.get('sym'): x for x in d.get('allocation') or []}
    for s in held:
        if s not in dec:
            breaches.append(f'{s}: held (holdings.csv) but no holdings decision')
    for s, h in dec.items():
        st = str(h.get('status') or '').lower()
        if st == 'trim':
            cur, tl = (held.get(s, 0) / hv if hv else None), W.fnum((trims.get(s) or {}).get('trim_above'))
            if cur is not None and tl is not None and cur <= tl + 1e-9:
                breaches.append(f'{s}: Trim at a current weight {cur:.3f}, not above its trim line {tl:.3f}')
        if st == 'full exit' and 'urgent' not in str(h.get('notes') or '').lower():
            breaches.append(f'{s}: Full exit whose notes do not state urgent or not urgent')
    if not hp or not held:
        notes.append(f'no holdings in {hp}: holdings checks skipped')
    return breaches, notes, computed


def cmd_allocation_check(a):
    run = run_dir()
    path = alloc_file(run, a.file)
    if not path or not os.path.exists(path):
        raise Fail(f'no allocation file ({a.file or os.path.join(run, "allocation", "recheck<N>.json or main.json")})', 1)
    breaches, notes, computed = check_allocation(run, path)
    out = os.path.join(os.path.dirname(path), 'check_' + os.path.basename(path))
    W.write_json(out, {'file': path.replace('\\', '/'), 'checked_at': dt.datetime.now(IST).strftime('%Y-%m-%d %H:%M'),
                       'breaches': breaches, 'notes': notes, 'computed': computed, 'caps': CAPS})
    for b in breaches:
        print('BREACH', b)
    for n in notes:
        print('NOTE', n)
    print(f'{path}: {len(breaches)} breaches, {len(notes)} notes; computed {json.dumps(computed)}; saved {out}')
    return 3 if breaches else 0


def cmd_allocation(a):
    run = run_dir()
    if a.check:
        return cmd_allocation_check(a)
    fc = formula_cols()
    check_map('Holdings', ['F', 'M'] + SOLD_CLEAR, fc)
    check_map('Allocation', ALLOC_COLS, fc)
    check_map('Data', TOPUP, fc)
    files = sorted(((int(m.group(1)), f) for f in glob.glob(os.path.join(run, 'allocation', 'recheck*.json'))
                    if (m := re.search(r'recheck(\d+)\.json$', f))))
    if not files:
        raise Fail(f'no {os.path.join(run, "allocation", "recheck<N>.json")}: the allocation rechecks come first', 1)
    breaches, _, _ = check_allocation(run, files[-1][1])
    if breaches:
        raise Fail(f'REFUSED: {files[-1][1]} breaks the allocation checks (sheet_write.py allocation --check lists them): '
                   + '; '.join(breaches[:5]), 3)
    d = W.read_json(files[-1][1])
    hold_dec, alloc = d.get('holdings') or [], d.get('allocation') or []
    if len(alloc) > HOLD_LAST - 1:
        raise Fail(f'{len(alloc)} allocation rows: more than rows 2-{HOLD_LAST}', 1)
    v, tick = W.sheet_get([f'Holdings!A{HOLD_FIRST}:Z{HOLD_LAST}', f'Data!A{DATA_FIRST}:A{DATA_LAST}'])
    rows = {}
    for i, r in enumerate(v):
        z = r[25] if len(r) > 25 else ''
        if z:
            rows[str(z)] = (HOLD_FIRST + i, r[2] if len(r) > 2 else '')
    plan, notes = [], []
    for h in hold_dec:
        hit = rows.get(h['sym'])
        if not hit:
            notes.append(f'holding {h["sym"]} not on the Holdings tab (run kite_holdings.py): not written')
            continue
        r = hit[0]
        note = h.get('notes', '')
        sw = h.get('swap')
        if sw:
            note = (f'{note} | Swap candidate: {sw["with"]} (base-case CAGR +{sw["cagr_gap"]:.0f} pts): '
                    f'{sw.get("why", "")}').strip(' |:')
        plan += [(f'Holdings!F{r}', [[h.get('status', '')]]), (f'Holdings!M{r}', [[note]])]
    decided = {h['sym'] for h in hold_dec}
    for sym, (r, qty) in rows.items():
        if qty in (0, '0') and sym not in decided:
            plan += [(f'Holdings!{c}{r}', [['']]) for c in SOLD_CLEAR]
            notes.append(f'sold {sym}: row {r} cleared')
    for i in range(HOLD_LAST - 1):
        r = HOLD_FIRST + i
        x = alloc[i] if i < len(alloc) else {}
        cells = {'B': x.get('name', ''), 'C': x.get('action', ''), 'D': num_or_blank(x.get('target_weight')) if x else '',
                 'E': num_or_blank(x.get('target_value')) if x else '', 'H': num_or_blank(x.get('buy_below')) if x else '',
                 'I': num_or_blank(x.get('trim_above')) if x else '', 'N': x.get('notes', ''), 'Z': x.get('sym', '')}
        plan += row_ranges('Allocation', r, cells)
    # Data U:V (top-up) for rows 2-300 in one write: a top_up on the ticker's row, every other row blank
    tops = {str(x.get('sym')): x['top_up'] for x in alloc if x.get('top_up')}
    data_rows = {str(row[0]): DATA_FIRST + i for i, row in enumerate(tick) if row and str(row[0]).strip()}
    uv = [['', ''] for _ in range(DATA_LAST - DATA_FIRST + 1)]
    for s, t in tops.items():
        if s not in data_rows:
            notes.append(f'top-up for {s}: no Data row (list it in S12 first); not written')
            continue
        uv[data_rows[s] - DATA_FIRST] = [t.get('waiting_for') or '', t.get('next_check') or '']
    plan.append((f'Data!{TOPUP[0]}{DATA_FIRST}:{TOPUP[-1]}{DATA_LAST}', uv))
    notes.append(f'Data U:V top-ups: {sum(1 for r in uv if r != ["", ""])} rows set, the rest blank')
    # the Holdings data columns (kite_holdings.py's) against <run>/holdings.csv: reported, never written here
    hp = os.path.join(run, 'holdings.csv')
    mism = []
    for h in (W.read_csv(hp) if os.path.exists(hp) else []):
        hit = rows.get(h['sym'])
        sv = v[hit[0] - HOLD_FIRST] if hit else []
        q, c = (sv[2] if len(sv) > 2 else None), (sv[3] if len(sv) > 3 else None)
        if not hit or W.fnum(q) != W.fnum(h['qty']) or abs((W.fnum(c) or 0) - (W.fnum(h['avg_cost']) or 0)) > 1e-6:
            mism.append(f"{h['sym']}: sheet qty {q} avg {c}, holdings.csv {h['qty']} {h['avg_cost']}")
    p = apply(plan, a.dry_run, 'allocation', run, {'source': files[-1][1]})
    for n in notes:
        print(n)
    for m in mism:
        print('HOLDINGS DIFFER (run kite_holdings.py, then this again): ' + m)
    print(f'{len(hold_dec)} holdings, {len(alloc)} allocation rows from {files[-1][1]}; ' + (f'DRY RUN, plan: {p}' if p else 'written and read back'))
    return 4 if mism else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True, help='the mode; <mode> --help for its own help')
    p = sp.add_parser('listing', help='agreed analyses into the Data tab and related tabs (S12)', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('syms', nargs='*', help='companies to list (give SYMs, --hold SYMs, --watch SYMs or several)')
    p.add_argument('--hold', nargs='*', default=[], help='S9 "hold" companies: only a verdict-history row')
    p.add_argument('--watch', nargs='*', default=[], help='companies with a watch.json and no agreed analysis yet: a Watch row')
    p.add_argument('--dry-run', action='store_true', help='read the sheet, save the write plan, write nothing')
    p = sp.add_parser('allocation', help='allocation decisions into the Holdings and Allocation tabs (S14)', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--dry-run', action='store_true', help='read the sheet, save the write plan, write nothing')
    p.add_argument('--check', action='store_true', help='check an allocation file\'s arithmetic against the caps; writes nothing to the sheet')
    p.add_argument('--file', help='with --check: the allocation file (default: the highest recheck<N>.json, else main.json)')
    a = ap.parse_args()
    if a.cmd == 'listing' and not (a.syms or a.hold or a.watch):
        W.fail('give the companies to list, or --hold SYM... or --watch SYM...')
    try:
        return cmd_listing(a) if a.cmd == 'listing' else cmd_allocation(a)
    except Fail as e:
        print(str(e), file=sys.stderr)
        return e.code
    except W.sheets_mod().SheetError as e:
        print(f'SHEET ERROR (nothing written after this call): {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
