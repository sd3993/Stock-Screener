"""Regulatory orders: NSE's investigation circulars and SEBI's enforcement orders, kept locally as text and searched by name.

Two sources, each with its own data folder:
  nse    NSE circulars of department INVG (SEBI orders, SAT orders and SEBI directions after them, debarments, surveillance
         actions), through the global NSE tool. data/market/nse_invg/: list.json, index.json, <INVGnnnnn>.pdf|zip and .txt.
         Starts Nov 2023.
  sebi   SEBI's enforcement orders listing (WTM/Chairperson orders, adjudication penalties, settlements, ED/CGM orders, court
         orders, Reg 30A), through the global SEBI tool. data/market/sebi_orders/: list.json (every listed order with its
         kind), index.json, <id>.txt. The PDF is read for its text and not kept (list.json has its URL). RTI appeal rows
         ("Appeal No. N filed by X", kind rti_appeal) are listed but not downloaded or searched. SAT orders stopped being
         posted on SEBI's site in Jul 2015: the NSE source carries the recent ones.
  Adjudication penalties and settlements mostly never reach NSE's circulars, and SAT orders are not on SEBI's site, so both
  sources are searched; an order on both gives a hit from each.

Modes (run from the project root):
  fetch    python -I scripts/reg_orders.py fetch [--source nse|sebi|all] [--from YYYY-MM] [--no-list] [--retext]
           Brings each source's local copy up to date: refreshes its list, downloads every listed document not yet on disk and
           extracts its text once (a ZIP's .txt holds each member PDF under a '<!-- member: name -->' marker).
             --source     which source (default all)
             --from       first month to list (default: re-read from the month of the newest listed document, so the last month
                          is read again; sebi re-reads from the start of any window an earlier run left short, and from
                          2023-11 when its list does not reach back that far; first-ever run: 2023-11)
             --no-list    skip the list refresh: download and extract only what the lists already name
             --retext     re-extract the text of every kept file (nse only; SEBI PDFs are not kept)
           Self-healing: list calls and downloads are retried (transport errors, 429 and 5xx, and incomplete listing pages,
           by the shared HTTP session under the NSE and SEBI tools, whose downloads also refuse error pages; the SEBI tool
           re-reads a listing that comes back short of SEBI's own total). What still fails is written to the source's
           index.json ("failed"; for sebi also "short_from", the start of a listing window that stayed short) and retried
           on the next run. A SEBI order that SEBI itself refuses (a 404, or its firewall's 530 "BLOCKED" for any order
           address holding the word "role-") goes to "unavailable" instead: tried again each run, but not a failure for
           the exit code. When only the page's main PDF is refused, another PDF it links (e.g. a corrigendum) is kept and
           its index entry lists the refused one under "refused" (tried again each run). A SEBI
           order page that shows no PDF has its page text saved as its .txt instead. An RTI appeal row listed without its
           link ("Appeal No. N of YYYY filed by X" under all orders) is classed rti_appeal.
           Prints per source the counts, the documents whose PDFs have no text layer (scanned: the search cannot see them; no
           OCR is done) and what failed.
           Exit codes: 0 = everything listed and fetched (but what SEBI refuses), 1 = something still failed (named above;
           the next run retries it),
           2 = usage error.
  search   python -I scripts/reg_orders.py search [NAME ...] [--file names.txt] [--json out.json] [--max-lines N] [--source ...]
           Case-insensitive whole-phrase match of each name over every .txt of the chosen sources (default all; NAME arguments,
           plus one name per line from --file; blank lines and lines starting '#' ignored). Matching ignores case, punctuation,
           '&'/'and' spelling, extra whitespace and line breaks inside a phrase, and reads Pvt/Ltd as Private/Limited; the phrase
           must start and end on a word boundary. Prints per hit: source, document id (INVGnnnnn or SEBI's order id), date,
           kind, subject, name, and the matched line (a match across a line break shows both lines).
           --json writes {"hits": [{source, doc, date, kind, subject, url, name, line}], "no_text_layer": [...]}.
           Exit codes: 0 = at least one hit, 1 = no hits, 2 = usage or data error (no names, no data for a chosen source).
  names    python -I scripts/reg_orders.py names SYM [SYM ...] [--out file.json]
           Builds each company's search names: the company name (data/companies/<SYM>/scr/overview.json, "Ltd" kept as filed) and
           every promoter and promoter-group holder named in its latest filed shareholding-pattern XBRL (wf_lib.shp_holders:
           whichever exchange's copy was filed last, cached and read once; holders in institution categories skipped).
           Needs the shp item (exch_company.py SYM). Prints {sym: [names]}; --out writes it as JSON.
           A company without a saved shp item gets its company name alone and is named on stderr.
           Exit codes: 0 = all built, 1 = some company lacks an XBRL, 2 = usage error.
  run      python -I scripts/reg_orders.py run --names names.json --out runs/<RUN>/gate/reg_orders_R5.json [--source ...]
           Runs the search for a names.json ({sym: [names]}) and writes {sym: {names, hits: [as search]}} plus
           "_no_text_layer": [source:doc ids whose PDFs have no text], "_coverage": {source: {documents, texts, oldest_date,
           newest_date}}. Exit codes as search.

kind (sebi): wtm (Chairperson/Members), adjudication, settlement, settlement_court, ed_cgm, court, special_court, reg30a,
sat, corporatisation, rti_appeal, other (listed only under all orders: recovery notices and the like). nse: circular.
Coverage limits: PDFs without a text layer are not searchable; a name written differently in an order (initials, spelling
variants, a transliteration) is not matched.
"""
import sys

if __name__ == '__main__' and {'-h', '--help'} & set(sys.argv[1:]):
    print(__doc__)
    sys.exit(0)

import bisect
import datetime as dt
import html as htmlmod
import io
import json
import os
import re
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools')
sys.path.insert(0, os.path.join(TOOLS, 'nse'))
sys.path.insert(0, os.path.join(TOOLS, 'sebi'))
import nse_tool  # noqa: E402  the global NSE tool (circular list and downloads)
import sebi_tool  # noqa: E402  the global SEBI tool: listing, paging and downloads
import wf_lib as W  # noqa: E402

DIRS = {'nse': os.path.join('data', 'market', 'nse_invg'), 'sebi': os.path.join('data', 'market', 'sebi_orders')}
COMPANIES = os.path.join('data', 'companies')
FIRST = (2023, 11)
SEBI_KINDS = {'2': 'wtm', '3': 'settlement', '146': 'settlement_court', '6': 'adjudication', '7': 'court', '77': 'special_court',
              '133': 'ed_cgm', '138': 'reg30a', '1': 'sat', '5': 'corporatisation', '4': 'rti_appeal'}
SKIP_KINDS = {'rti_appeal'}
RTI_TITLE = re.compile(r'Appeal No\.? ?\d+ of \d{4} filed by ', re.I)


def lpath(src):
    return os.path.join(DIRS[src], 'list.json')


def ipath(src):
    return os.path.join(DIRS[src], 'index.json')


def jload(p, default):
    return W.read_json(p) if os.path.exists(p) else default


jsave, write_text = W.write_json, W.write_text


def pdf_text(data_or_path):
    """Text of a PDF, or of every PDF inside a ZIP (member marker lines); returns (text, pdf_count, empty_pdf_count)."""
    import fitz
    b = open(data_or_path, 'rb').read() if isinstance(data_or_path, str) else data_or_path
    docs = []
    if b.startswith(b'%PDF'):
        docs = [(None, b)]
    elif b.startswith(b'PK'):
        z = zipfile.ZipFile(io.BytesIO(b))
        docs = [(n, z.read(n)) for n in z.namelist() if n.lower().endswith('.pdf')]
    out, empty = [], 0
    for name, data in docs:
        try:
            t = ''.join(f'<!-- page {i + 1} -->\n' + p.get_text() for i, p in enumerate(fitz.open(stream=data, filetype='pdf')))
        except Exception as e:
            t = ''
            print(f'warning: {name or "pdf"} unreadable: {e}', file=sys.stderr)
        if len(re.sub(r'<!-- page \d+ -->|\s', '', t)) < 100:
            empty += 1
        out.append((f'<!-- member: {name} -->\n' if name else '') + t)
    return '\n'.join(out), len(docs), empty


# ---------------------------------------------------------------- fetch: nse
def nse_months(start, nse):
    rows = []
    y, m = start
    today = dt.date.today()
    while (y, m) <= (today.year, today.month):
        d0 = dt.date(y, m, 1)
        d1 = (d0.replace(day=28) + dt.timedelta(days=4))
        d1 = d1 - dt.timedelta(days=d1.day)
        try:  # transport, 429 and 5xx retries: the shared HTTP session
            r = nse.get_json('/api/circulars', {'fromDate': d0.strftime('%d-%m-%Y'), 'toDate': d1.strftime('%d-%m-%Y')})
        except Exception as e:
            raise RuntimeError(f'NSE circular list for {y}-{m:02d} could not be fetched ({type(e).__name__})') from e
        inv = [x for x in (r or {}).get('data', []) if x.get('fileDept') == 'INVG']
        print(f'nse {y}-{m:02d}: {len(r.get("data", []))} circulars, {len(inv)} INVG', flush=True)
        rows += inv
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        time.sleep(1)
    return rows


def nse_download(url, path, nse):
    """A circular through the NSE tool's download (file checks and retries: its --help); False when it fails."""
    try:
        nse_tool.download(url, path, session=nse)
        return True
    except nse_tool.DownloadError as e:
        print(f'  nse download failed: {e}', file=sys.stderr)
        return False


def fetch_nse(start, no_list, retext):
    d = DIRS['nse']
    os.makedirs(d, exist_ok=True)
    lst = jload(lpath('nse'), [])
    nse = nse_tool.get_session()
    problems = 0
    if not no_list:
        if start is None:
            newest = max((x['cirDate'] for x in lst), default=None)
            start = (int(newest[:4]), int(newest[4:6])) if newest else FIRST
        try:
            new = nse_months(start, nse)
            by = {x['circFilename']: x for x in lst}
            for x in new:
                by[x['circFilename']] = x
            lst = sorted(by.values(), key=lambda x: (x['cirDate'], x['circFilename']), reverse=True)
            jsave(lpath('nse'), lst)
            print(f'nse list: {len(lst)} circulars')
        except RuntimeError as e:
            print(f'nse list: {e}; the next run re-reads from {start[0]}-{start[1]:02d}', file=sys.stderr)
            problems += 1
    idx = jload(ipath('nse'), {'files': {}, 'failed': {}})
    idx['failed'] = {}
    got = 0
    for x in lst:
        fn = x['circFilename']
        p = os.path.join(d, fn)
        if not os.path.exists(p):
            if not nse_download(x['circFilelink'], p, nse):
                idx['failed'][fn] = x['circFilelink']
                continue
            got += 1
    for x in lst:
        fn = x['circFilename']
        p = os.path.join(d, fn)
        if not os.path.exists(p) or (os.path.exists(p + '.txt') and not retext and fn in idx['files']):
            continue
        t, n, empty = pdf_text(p)
        write_text(p + '.txt', t)
        idx['files'][fn] = {'pdfs': n, 'pdfs_without_text': empty}
    jsave(ipath('nse'), idx)
    nt = sorted(k for k, v in idx['files'].items() if v['pdfs_without_text'])
    print(f'nse: downloaded {got}; files {len(idx["files"])}; failed {len(idx["failed"])}; without a text layer: {len(nt)}')
    for k in nt:
        print('  nse no text layer:', k, idx['files'][k])
    for k, u in idx['failed'].items():
        print('  nse failed:', k, u)
    return problems + len(idx['failed'])


# ---------------------------------------------------------------- fetch: sebi
def page_text(s, url):
    """The order text of a SEBI page that shows no PDF (some orders are published as the page itself)."""
    h = s.get(url).text
    m = re.search(r'<div[^>]+class=[\'"][^\'"]*(?:main_full|page_content)[^\'"]*[\'"][^>]*>(.*)', h, re.S)
    body = m.group(1) if m else h
    body = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', body, flags=re.S)
    t = htmlmod.unescape(re.sub(r'<[^>]+>', '\n', body))
    return re.sub(r'\n\s*\n+', '\n', t).strip()


def fetch_sebi(start, no_list):
    d = DIRS['sebi']
    os.makedirs(d, exist_ok=True)
    lst = {x['id']: x for x in jload(lpath('sebi'), [])}
    idx = jload(ipath('sebi'), {'files': {}, 'failed': {}})
    s = sebi_tool.session()
    problems = 0
    if not no_list:
        if start is None:
            newest = max((x['date'] for x in lst.values()), default=None)
            start = (int(newest[:4]), int(newest[5:7])) if newest else FIRST
            oldest = min((x['date'] for x in lst.values()), default=None)
            if oldest and (int(oldest[:4]), int(oldest[5:7])) > FIRST:  # an earlier --from left the start unread
                start = FIRST
            if idx.get('short_from'):
                start = min(start, tuple(int(v) for v in idx['short_from'].split('-')[:2]))
        frm = f'{start[0]}-{start[1]:02d}-01'
        to = dt.date.today().isoformat()
        try:
            rows, listings = sebi_tool.list_rows(smids=['0'] + list(SEBI_KINDS), frm=frm, to=to, s=s)
        except Exception as e:
            rows, listings = [], [{'short': True, 'smid': 'all', 'error': str(e)}]
        kind = {r['id']: SEBI_KINDS[r['smid']] for r in rows if r['smid'] != '0'}
        n0 = 0
        for r in rows:  # all-orders rows and per-kind rows; a row only under a kind still counts
            old = lst.get(r['id'], {})
            n0 += not old
            lst[r['id']] = {'id': r['id'], 'date': r['date'], 'title': r['title'], 'url': r['url'],
                            'kind': kind.get(r['id']) or old.get('kind') or 'other'}
    for x in lst.values():  # an RTI appeal row listed without its link (no id to match it to the RTI listing)
        if x['kind'] == 'other' and RTI_TITLE.match(x['title']):
            x['kind'] = 'rti_appeal'
    jsave(lpath('sebi'), sorted(lst.values(), key=lambda x: (x['date'], x['id']), reverse=True))
    if not no_list:
        short = [i for i in listings if i.get('short')]
        if short:
            idx['short_from'] = idx.get('short_from') and min(idx['short_from'], frm) or frm
            for i in short:
                print(f"sebi list: smid {i.get('smid')} short ({i.get('got')} of {i.get('total')}){' ' + i['error'] if i.get('error') else ''}; "
                      f'the next run re-reads from {idx["short_from"]}', file=sys.stderr)
            problems += 1
        else:
            idx.pop('short_from', None)
        print(f'sebi list: {len(lst)} orders ({n0} new) from {frm}')
    idx['failed'], idx['unavailable'] = {}, {}
    got = 0
    todo = [x for x in lst.values() if x['kind'] not in SKIP_KINDS
            and (x['id'] not in idx['files'] or idx['files'][x['id']].get('refused'))]  # a refused main PDF: try again
    for k, x in enumerate(todo, 1):
        p = os.path.join(d, re.sub(r'[^0-9A-Za-z_.-]', '_', x['id'])[-80:])
        try:
            refused = []
            pdf = sebi_tool.download(x['url'], p + '.pdf', s=s, refused=refused)
            t, n, empty = pdf_text(p + '.pdf')
            os.remove(p + '.pdf')
            write_text(p + '.txt', t)
            idx['files'][x['id']] = {'txt': os.path.basename(p) + '.txt', 'pdf': pdf, 'pdfs': n, 'pdfs_without_text': empty}
            if refused:  # the page's main PDF is refused by SEBI: only another PDF it links (e.g. a corrigendum) is kept
                idx['files'][x['id']]['refused'] = [f'{u} (HTTP {c})' for u, c in refused]
                print(f'  sebi {x["id"]}: main PDF refused by SEBI, kept {pdf.rsplit("/", 1)[-1]} instead', file=sys.stderr)
            got += 1
        except sebi_tool.Unavailable as e:  # SEBI refuses it (404, or its firewall's 530): asked again next run, not a failure
            idx['unavailable'][x['id']] = str(e)[:300]
        except ValueError:
            try:
                t = page_text(s, x['url'])
                write_text(p + '.txt', t)
                idx['files'][x['id']] = {'txt': os.path.basename(p) + '.txt', 'pdf': None, 'pdfs': 0,
                                         'pdfs_without_text': 0 if len(t) > 300 else 1, 'page_text': True}
                got += 1
            except Exception as e:
                idx['failed'][x['id']] = f'no PDF; page text failed: {e}'
        except Exception as e:
            idx['failed'][x['id']] = str(e)[:300]
        if k % 25 == 0:
            jsave(ipath('sebi'), idx)
            print(f'sebi: {k}/{len(todo)} done', flush=True)
        time.sleep(0.3)
    jsave(ipath('sebi'), idx)
    nt = sorted(k for k, v in idx['files'].items() if v['pdfs_without_text'])
    print(f'sebi: downloaded {got}; texts {len(idx["files"])}; failed {len(idx["failed"])}; refused by SEBI '
          f'{len(idx["unavailable"])}; without a text layer: {len(nt)}')
    for k in nt[-20:]:
        print('  sebi no text layer:', k, lst.get(k, {}).get('title', '')[:90])
    for k, e in idx['unavailable'].items():
        print('  sebi refused by SEBI:', k, lst.get(k, {}).get('title', '')[:60], '|', e[-40:])
    for k, e in idx['failed'].items():
        print('  sebi failed:', k, e)
    return problems + len(idx['failed'])


def sources(args):
    v = optval(args, '--source') or 'all'
    if v not in ('nse', 'sebi', 'all'):
        print(f'error: --source must be nse, sebi or all, not {v!r}', file=sys.stderr)
        raise SystemExit(2)
    return ['nse', 'sebi'] if v == 'all' else [v]


def cmd_fetch(args):
    start = None
    if '--from' in args:
        y, m = optval(args, '--from').split('-')
        start = (int(y), int(m))
    problems = 0
    for src in sources(args):
        if src == 'nse':
            problems += fetch_nse(start, '--no-list' in args, '--retext' in args)
        else:
            problems += fetch_sebi(start, '--no-list' in args)
    return 1 if problems else 0


# ---------------------------------------------------------------- search
def norm(s):
    s = s.lower().replace('&amp;', '&').replace('&', ' and ')
    s = re.sub(r'[^0-9a-z]+', ' ', s)
    s = re.sub(r'\bpvt\b', 'private', s)
    s = re.sub(r'\bltd\b', 'limited', s)
    return re.sub(r'\s+', ' ', s).strip()


def documents(src):
    """(meta, txt path) for each local document of a source; meta = {source, doc, date, kind, subject, url}."""
    d = DIRS[src]
    if src == 'nse':
        for x in jload(lpath('nse'), []):
            c = x['cirDate']
            yield ({'source': 'nse', 'doc': x['circFilename'].rsplit('.', 1)[0], 'date': f'{c[:4]}-{c[4:6]}-{c[6:]}',
                    'kind': 'circular', 'subject': x['sub'], 'url': x['circFilelink']},
                   os.path.join(d, x['circFilename'] + '.txt'))
    else:
        files = jload(ipath('sebi'), {'files': {}})['files']
        for x in jload(lpath('sebi'), []):
            f = files.get(x['id'])
            if f:
                yield ({'source': 'sebi', 'doc': x['id'], 'date': x['date'], 'kind': x['kind'], 'subject': x['title'],
                        'url': x['url']}, os.path.join(d, f['txt']))


def corpus(srcs):
    docs, cov = [], {}
    for src in srcs:
        metas = list(documents(src))
        if not metas:
            raise SystemExit(f'error: no {src} data in {DIRS[src]}; run fetch first')
        n = 0
        for meta, p in metas:
            if not os.path.exists(p):
                continue
            n += 1
            lines = open(p, encoding='utf-8').read().split('\n')
            buf, starts, pos = [], [], 0
            for nl in (norm(l) for l in lines):
                starts.append(pos)
                buf.append(nl)
                pos += len(nl) + 1
            docs.append((meta, lines, ' '.join(buf), starts))
        dates = [m['date'] for m, _ in metas]
        cov[src] = {'documents': len(metas), 'texts': n, 'oldest_date': min(dates), 'newest_date': max(dates)}
    return docs, cov


def search(names, docs):
    hits = []
    for meta, lines, text, starts in docs:
        for name in names:
            q = norm(name)
            if not q or q not in text:  # cheap prefilter before the word-boundary regex
                continue
            for m in re.finditer(r'(?<![0-9a-z])' + re.escape(q) + r'(?![0-9a-z])', text):
                i = bisect.bisect_right(starts, m.start()) - 1
                j = bisect.bisect_right(starts, m.end() - 1) - 1
                line = ' / '.join(l.strip() for l in lines[i:j + 1] if l.strip())
                hits.append(dict(meta, name=name, line=line[:400]))
    seen, out = set(), []
    for h in hits:  # one row per document, name and line
        k = (h['source'], h['doc'], h['name'], h['line'])
        if k not in seen:
            seen.add(k)
            out.append(h)
    return out


def no_text(srcs):
    out = []
    for src in srcs:
        for k, v in jload(ipath(src), {'files': {}})['files'].items():
            if v['pdfs_without_text']:
                out.append(f'{src}:{k.rsplit(".", 1)[0] if src == "nse" else k}')
    return sorted(out)


def read_names(path):
    return [l.strip() for l in open(path, encoding='utf-8') if l.strip() and not l.lstrip().startswith('#')]


def optval(args, flag):
    return args[args.index(flag) + 1] if flag in args else None


def positional(args, flags_with_value):
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif a in flags_with_value:
            skip = True
        elif not a.startswith('--'):
            out.append(a)
    return out


def cmd_search(args):
    names = positional(args, {'--file', '--json', '--max-lines', '--source'})
    if optval(args, '--file'):
        names += read_names(optval(args, '--file'))
    if not names:
        print('error: no names (give NAME arguments or --file)', file=sys.stderr)
        return 2
    srcs = sources(args)
    docs, cov = corpus(srcs)
    hits = search(names, docs)
    cap = int(optval(args, '--max-lines') or 1000)
    sys.stdout.reconfigure(encoding='utf-8')
    for h in hits[:cap]:
        print(f'{h["source"]} | {h["doc"]} | {h["date"]} | {h["kind"]} | {h["subject"]} | {h["name"]} | {h["line"]}')
    print(f'{len(hits)} hit(s) over {len(docs)} texts ' + ', '.join(f'{k}: {v["documents"]} listed' for k, v in cov.items()),
          file=sys.stderr)
    if optval(args, '--json'):
        jsave(optval(args, '--json'), {'hits': hits, 'no_text_layer': no_text(srcs)})
    return 0 if hits else 1


def cmd_run(args):
    nm, out = optval(args, '--names'), optval(args, '--out')
    if not nm or not out:
        print('error: run needs --names and --out', file=sys.stderr)
        return 2
    names = jload(nm, None)
    if not names:
        print('error: names file empty or missing', file=sys.stderr)
        return 2
    srcs = sources(args)
    docs, cov = corpus(srcs)
    res, total = {}, 0
    for sym, ns in names.items():
        h = search(ns, docs)
        total += len(h)
        res[sym] = {'names': ns, 'hits': h}
        print(f'{sym}: {len(ns)} names, {len(h)} hits ' +
              ', '.join(f'{s} {sum(x["source"] == s for x in h)}' for s in srcs))
    res['_no_text_layer'] = no_text(srcs)
    res['_coverage'] = cov
    jsave(out, res)
    return 0 if total else 1


# ---------------------------------------------------------------- names
def cmd_names(args):
    syms = positional(args, {'--out', '--file'})
    if not syms:
        print('error: no symbols', file=sys.stderr)
        return 2
    res, bad = {}, []
    for s in syms:
        held, _, err = W.shp_holders(s)  # promoter-group holders from the latest filed SHP, either exchange's copy
        ov = (jload(os.path.join(COMPANIES, s, 'scr', 'overview.json'), {}).get('data') or {})
        names = [ov['name']] if ov.get('name') else []
        names += [n for n in held if n not in names]
        if err:
            print(f'{s}: {err}', file=sys.stderr)
            bad.append(s)  # the company name alone is returned
        res[s] = names
    if optval(args, '--out'):
        jsave(optval(args, '--out'), res)
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if bad:
        print('no shareholding-pattern XBRL for: ' + ', '.join(bad), file=sys.stderr)
    return 1 if bad else 0


if __name__ == '__main__':
    modes = {'fetch': cmd_fetch, 'search': cmd_search, 'names': cmd_names, 'run': cmd_run}
    if len(sys.argv) < 2 or sys.argv[1] not in modes:
        print(__doc__)
        sys.exit(2)
    sys.exit(modes[sys.argv[1]](sys.argv[2:]) or 0)
