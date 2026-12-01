"""Fetches exchange filing PDFs (NSE or BSE) into data/companies/<SYM>/, extracts their text and prints the lines that
match a keyword pattern: for a filing company_docs.py didn't download, read for one question.

usage (from the project root): python -I scripts/filing_pdf.py SYM "regex" LINK [LINK ...]   (env MAXL = lines per file, default 40)

LINK: a filing's full link from either exchange (an `url` in the company's nse/ or bse/ announcements, as wf_lib.exch
gives it), or a bare BSE attachment name (<id>.pdf, read as BSE's AttachHis link). Each is saved as
data/companies/<SYM>/<file name> unless already there (2,000 bytes or more), downloaded through that exchange's global
tool (wf_lib.exch_download): BSE links try AttachLive too (a same-day filing) and keep only a real PDF; NSE archive links
go through the NSE tool's session. A link that can't be fetched prints "===== <file> not downloaded: <why>" and the rest
go on. Text comes from pdf_text.py (pages 1-50), saved as <file>.txt beside it; "(no text extracted)" when there is
none (a scan). Matching ignores case; up to MAXL matching lines per file are printed, each cut at 220 characters.
Exit 0; 2 on a usage error.
"""
import os, re, subprocess, sys
if __name__ == '__main__' and {'-h', '--help'} & set(sys.argv[1:]):
    print(__doc__)
    sys.exit(0)
if len(sys.argv) < 4:
    print('usage: python -I scripts/filing_pdf.py SYM "regex" LINK [LINK ...]   (--help for more)', file=sys.stderr)
    sys.exit(2)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wf_lib as W  # noqa: E402

BSE_ATTACH = 'https://www.bseindia.com/xml-data/corpfiling/AttachHis/'
sym, pat, links = sys.argv[1], re.compile(sys.argv[2], re.I), sys.argv[3:]
d = os.path.join(W.COMPANIES_DIR, sym)
maxl = int(os.environ.get('MAXL', 40))
pdf_tool = os.path.join(os.path.expanduser('~'), '.common-ai', 'tools', 'pdf', 'pdf_text.py')
for link in links:
    url = link if link.startswith('http') else BSE_ATTACH + link
    f = re.sub(r'[^\w.-]', '_', url.split('Pname=')[-1] if 'Pname=' in url else url.rstrip('/').rsplit('/', 1)[-1])
    p = os.path.join(d, f)
    if not os.path.exists(p) or os.path.getsize(p) < 2000:
        try:
            W.exch_download(url, p)
        except Exception as e:
            print('=====', f, 'not downloaded:', str(e) or type(e).__name__)
            continue
    txt = os.path.splitext(p)[0] + '.txt'
    if not os.path.exists(txt):
        subprocess.run([sys.executable, '-I', pdf_tool, p, '1', '50', txt], capture_output=True)
    print('=====', f, os.path.getsize(p))
    if not os.path.exists(txt):
        print('  (no text extracted)')
        continue
    lines = [l.strip() for l in open(txt, encoding='utf-8', errors='replace') if l.strip()]
    for l in [l for l in lines if pat.search(l)][:maxl]:
        print('  ' + l[:220])
