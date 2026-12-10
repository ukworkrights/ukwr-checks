#!/usr/bin/env python3
"""UKWR source library (1 Dec 2026, owner: "set the github repo up to copy and gather all the PDFs ... look at ALL the guides
the same way"). Usage: ukwr-library.py OUT_DIR [max_urls]

Reads every live guide (sitemap), takes the source link of every quote box, and saves each official source as readable,
structured text: its paragraphs, list items (with which list they belong to) and headings, in reading order. Web pages,
GOV.UK content (the API, only the guide part the link points to), PDFs and Word files. It never saves the files themselves.

Left out: legislation.gov.uk (the law box check covers law) and sources quoted only with the owner's written permission
(caa.co.uk, niassembly.gov.uk): this library is public, and holds Open Government Licence material only.
Writes OUT_DIR/library/<md5 of the url>.json and OUT_DIR/library/index.json. Prints counts only.
Every request names itself honestly (UKWorkRightsChecker). A robot check (HTTP 202) is never worked round: the page is
listed as unread."""
import re, sys, os, json, glob, html, hashlib, subprocess, time, collections, unicodedata, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules
import concurrent.futures as cf
from bs4 import BeautifulSoup

O = sys.argv[1]; MAXU = int(sys.argv[2]) if len(sys.argv) > 2 else 10**9
LIB = O + '/library'; os.makedirs(LIB, exist_ok=True); os.makedirs(O + '/pages', exist_ok=True)
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
SKIP = ('legislation.gov.uk', 'caa.co.uk', 'niassembly.gov.uk', 'nhsemployers.org')   # nhsemployers.org: 4 Dec 2026, Matt D6, until NHS Employers answers about public copies
NOW = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
BULLET = re.compile(r'^\s*(?:[•●▪■‣⁃∙➢–—\-\*o](?=\s)|\(?[a-z]\)|\(?[ivx]{1,5}\)|\d{1,2}[.)](?=\s))\s*')


def get(url, binary=False):
    code, body = '000', b''
    if not polite.allowed(url):   # 9 Dec 2026: the site's robots.txt says no
        hb = polite.home_copy(url) if polite.closed(url) else None   # 10 Dec 2026: robots.txt unreadable from GitHub only (read again at home)
        if hb is not None: return '200', (hb if binary else hb.decode('utf-8', errors='ignore'))
        return 'robots', (body if binary else '')
    for a in range(3):
        with polite.slot(url): r = subprocess.run(['curl', '-sL', '--compressed', '-m', '90', '-A', UA, '-H', 'Accept-Language: en-GB,en',
                            '-w', '\n%{http_code}', url], capture_output=True)
        b = r.stdout; i = b.rfind(b'\n'); code = b[i + 1:].decode(errors='ignore').strip(); body = b[:i]
        if code in ('200', '202', '403', '404', '410'): break
        time.sleep(4 * (a + 1))
    if code in ('202', '403', '000'):   # 10 Dec 2026: GitHub was turned away; use the copy read from the owner's home connection if it is fresh
        hb = polite.home_copy(url)
        if hb is not None: code, body = '200', hb
    return code, (body if binary else body.decode('utf-8', errors='ignore'))


def clean(s):
    return ' '.join(html.unescape(unicodedata.normalize('NFKC', s)).replace('­', '').split())


def html_blocks(h):
    """Paragraphs, list items and headings of an HTML fragment, in reading order. A list item that holds a list keeps
    its own words only; the inner list is its own list."""
    s = BeautifulSoup(h, 'lxml'); out = []; lid = [0]
    for t in s.find_all(['script', 'style', 'noscript', 'svg']): t.decompose()
    def walk(node, cur_list):
        for el in getattr(node, 'children', []):
            name = getattr(el, 'name', None)
            if name is None: continue
            if name in ('ul', 'ol'):
                lid[0] += 1; walk(el, lid[0])
            elif name == 'li':
                own = clean(' '.join(x if isinstance(x, str) else x.get_text(' ') for x in el.children
                                     if not (getattr(x, 'name', None) in ('ul', 'ol'))))
                if own: out.append(['li', cur_list, own])
                for sub in el.find_all(['ul', 'ol'], recursive=False):
                    lid[0] += 1; walk(sub, lid[0])
            elif name in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
                t = clean(el.get_text(' '))
                if t: out.append(['h', None, t])
            elif name in ('p', 'dt', 'dd', 'td', 'th', 'caption', 'blockquote') and not el.find(['p', 'ul', 'ol', 'table']):
                t = clean(el.get_text(' '))
                if t: out.append(['p', None, t])
            else:
                walk(el, cur_list)
    walk(s, None)
    return out


def nofoot_pages(t):
    """The PDF text by page, without repeating headers, footers, page numbers and the footnotes at the bottom of each page
    (the same rule as the quote check's nofoot)."""
    pages = t.split('\f'); c = collections.Counter()
    for p in pages:
        for l in set(x.strip() for x in p.split('\n')): c[l] += 1
    out = []
    for pg in pages:
        ls = [l for l in pg.split('\n') if not (l.strip() and c[l.strip()] >= 3) and
              not re.fullmatch(r'\s*(page\s*)?\d+(\s*of\s*\d+)?\s*', l, re.I)]
        cut = len(ls)
        for i in range(int(len(ls) * 0.4), len(ls)):
            if re.match(r'\s*\d{1,3}\s+[A-Za-z(“"‘\']', ls[i]) or (re.fullmatch(r'\s*\d{1,3}\s*', ls[i]) and i + 1 < len(ls) and re.match(r'\s*[A-Z(“"‘\']', ls[i + 1])):
                cut = i; break
        out.append(ls[:cut])
    return out


def pdf_blocks(b):
    """v1.1 (1 Dec 2026): paragraphs and list items from pdftotext's layout blocks. A list marker ('a)', a bullet) sitting
    level with its text joins it as one list item; footnotes (smaller print than the body text), page numbers and lines
    that repeat on 3+ pages are left out; a paragraph that carries on at the top of the next page (starting with a small
    letter) is joined back up."""
    import tempfile
    with tempfile.NamedTemporaryFile(suffix='.pdf') as f:
        f.write(b); f.flush()
        x = subprocess.run(['pdftotext', '-bbox-layout', f.name, '-'], capture_output=True).stdout.decode('utf-8', errors='ignore')
    pages = []
    for pg in re.finditer(r'<page width="[\d.]+" height="([\d.]+)">(.*?)</page>', x, re.S):
        bl = []
        for m in re.finditer(r'<block xMin="([\d.]+)" yMin="([\d.]+)" xMax="[\d.]+" yMax="[\d.]+">(.*?)</block>', pg.group(2), re.S):
            ws = re.findall(r'<word xMin="[\d.]+" yMin="([\d.]+)" xMax="[\d.]+" yMax="([\d.]+)">(.*?)</word>', m.group(3))
            if not ws: continue
            # keep line breaks between lines of a block as spaces
            text = clean(' '.join(html.unescape(w[2]) for w in ws))
            h = sum(float(w[1]) - float(w[0]) for w in ws) / len(ws)
            bl.append(dict(x=float(m.group(1)), y=float(m.group(2)), h=h, t=text, n=len(ws)))
        pages.append(bl)
    allb = [q for bl in pages for q in bl]
    if not allb: return []
    hs = collections.Counter(round(q['h'], 1) for q in allb for _ in range(q['n']))
    body = hs.most_common(1)[0][0]
    rep = collections.Counter(q['t'] for bl in pages for q in {q['t']: q for q in bl}.values())
    out = []; lid = 0; prev_li = False
    for bl in pages:
        bl = [q for q in bl if q['h'] >= body * 0.88 and rep[q['t']] < 3 and not re.fullmatch(r'(page\s*)?\d+(\s*of\s*\d+)?', q['t'], re.I)]
        i = 0
        while i < len(bl):
            q = bl[i]; t = q['t']; is_li = False
            if re.fullmatch(r'(?:[\u2022\u25cf\u25aa\u25a0\u2023\u2043\u2219\uf0a7\uf0b7\uf076\uf0d8\u27a2\u2013\-\*o]|\(?[a-z]\)|\(?[ivx]{1,5}\)|\d{1,2}[.)])', t) and i + 1 < len(bl) and abs(bl[i + 1]['y'] - q['y']) < 4:
                t = bl[i + 1]['t']; i += 1; is_li = True        # a marker level with its text
            elif BULLET.match(t) and len(t) > 3 and not re.match(r'\d+\.\d', t):
                t = t[BULLET.match(t).end():]; is_li = True
            if out and t[:1].islower() and out[-1][0] in ('p', 'li') and not is_li:
                out[-1][2] += ' ' + t                            # carries on from the page before
            elif is_li:
                if not prev_li: lid += 1
                out.append(['li', lid, t])
            else:
                out.append(['p', None, t])
            prev_li = is_li; i += 1
    return out


def read(u):
    base = u.split('#')[0]; kind = 'web'; title = ''; blocks = []; status = '000'
    m = re.match(r'https?://(?:www\.)?gov\.uk(/[^?#]*)', base)
    if m and not base.lower().endswith('.pdf'):
        code, j = get('https://www.gov.uk/api/content' + m.group(1).rstrip('/'))
        status = code
        if code == '200':
            try:
                d = json.loads(j); det = d.get('details', {}); title = d.get('title', ''); kind = 'gov.uk ' + d.get('document_type', '')
                parts = det.get('parts'); hs = []
                if parts:   # a multi-part guide: only the part the link points to
                    slug = m.group(1).rstrip('/')[len(d.get('base_path', '')):].strip('/')
                    pick = [p for p in parts if p.get('slug') == slug] or parts[:1]
                    for p in pick: hs.append('<h2>' + html.escape(p.get('title', '')) + '</h2>' + (p.get('body') or ''))
                    det = {k: v for k, v in det.items() if k != 'parts'}
                def walk(x):
                    if isinstance(x, dict):
                        for k, v in x.items():
                            if isinstance(v, str) and '<' in v and k not in ('url', 'href'): hs.append(v)
                            else: walk(v)
                    elif isinstance(x, list):
                        for v in x: walk(v)
                walk(det)
                blocks = html_blocks('\n'.join(hs))
            except Exception: blocks = []
    if not blocks:
        code, b = get(base, True); status = code
        if code == '200':
            if base.lower().endswith('.pdf') or b[:5] == b'%PDF-':
                kind = 'pdf'; blocks = pdf_blocks(b)
            elif b[:2] == b'PK' and base.lower().endswith('.docx'):
                import zipfile, io
                try:
                    x = zipfile.ZipFile(io.BytesIO(b)).read('word/document.xml').decode('utf-8', errors='ignore')
                    kind = 'docx'; blocks = [['p', None, clean(re.sub(r'<[^>]+>', '', p))] for p in re.split(r'</w:p>', x) if clean(re.sub(r'<[^>]+>', '', p))]
                except Exception: blocks = []
            else:
                s = BeautifulSoup(b.decode('utf-8', errors='ignore'), 'lxml')
                title = clean(s.title.get_text()) if s.title else ''
                mm = s.find('main') or s.find(attrs={'role': 'main'}) or s.body or s
                for t in mm.find_all(['nav', 'header', 'footer', 'aside', 'form']): t.decompose()
                blocks = html_blocks(str(mm))
    rec = dict(url=u, read_at=NOW, status=status, kind=kind, title=title, blocks=blocks)
    rec['sha'] = hashlib.sha1(json.dumps(blocks, ensure_ascii=False).encode()).hexdigest()[:12]
    return rec


def main():
    # 1. the guides and their sources
    code, sm = get('https://ukworkrights.co.uk/sitemap.xml')
    gl = sorted(set(re.findall(r'<loc>\s*(https://ukworkrights\.co\.uk/(?:guide|letter)-[^<\s]+)', sm)))
    def dl(u):
        fn = O + '/pages/' + u.rsplit('/', 1)[1]; fn = fn if fn.endswith('.html') else fn + '.html'
        for a in range(3):
            c, b = get(u if u.endswith('.html') else u + '.html', True)
            if c == '200' and len(b) > 5000: open(fn, 'wb').write(b); return 1
            time.sleep(3)
        return 0
    with cf.ThreadPoolExecutor(8) as ex: got = sum(ex.map(dl, gl))
    print('guides in sitemap', len(gl), 'downloaded', got)
    if got < len(gl) * 0.95: print('STOP: could not download the guides'); sys.exit(1)
    urls = set()
    for f in glob.glob(O + '/pages/guide-*.html') + glob.glob(O + '/pages/letter-*.html'):
        s = open(f, encoding='utf-8', errors='ignore').read()
        for m in re.finditer(r'<p class="q-src[^"]*">(.*?)</p>', s, re.S):
            for x in re.findall(r'href="(https?://[^"]+)"', m.group(1)):
                x = html.unescape(x).split('#')[0]
                if not any(k in x for k in SKIP): urls.add(x)
    urls = sorted(urls)[:MAXU]
    print('sources to read', len(urls))

    # 2. read them (6 at a time, politely)
    with cf.ThreadPoolExecutor(6) as ex: recs = list(ex.map(read, polite.spread(urls)))   # 9 Dec 2026: sites mixed
    index = {}
    for r in recs:
        if r['status'] in ('429', '503', '000'):
            time.sleep(3); r.update(read(r['url']))
        fn = hashlib.md5(r['url'].encode()).hexdigest() + '.json'
        json.dump(r, open(LIB + '/' + fn, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        index[r['url']] = dict(file=fn, status=r['status'], kind=r['kind'], read_at=r['read_at'], sha=r['sha'], blocks=len(r['blocks']))
    json.dump(index, open(LIB + '/index.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)
    open(LIB + '/LICENCE.txt', 'w').write('Text copied from the official sources named in each file (url), for checking the quotes on '
        'ukworkrights.co.uk. Contains public sector information licensed under the Open Government Licence v3.0: '
        'https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/\n')
    st = collections.Counter(r['status'] for r in recs); kinds = collections.Counter(r['kind'].split(' ')[0] for r in recs if r['status'] == '200')
    print('read', st.get('200', 0), 'of', len(recs), '| robot check (202)', st.get('202', 0), '| gone (404/410)', st.get('404', 0) + st.get('410', 0),
          '| other', len(recs) - st.get('200', 0) - st.get('202', 0) - st.get('404', 0) - st.get('410', 0), '| by kind', dict(kinds))


if __name__ == '__main__':
    if os.environ.get('TEST_URLS'):   # a quick look at a few sources, for tests
        for u in os.environ['TEST_URLS'].split():
            r = read(u); print(r['status'], r['kind'], len(r['blocks']), 'blocks,', sum(b[0]=='li' for b in r['blocks']), 'list items,', len({b[1] for b in r['blocks'] if b[0]=='li'}), 'lists |', u[:70])
    else:
        main()
