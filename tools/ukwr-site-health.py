#!/usr/bin/env python3
"""UKWR site health (28 Nov 2026). Checks our own live site from GitHub, free. It only reads public pages.
Usage: ukwr-site-health.py MODE OUT_DIR STATUS_DIR
MODE up     every 30 minutes: the homepage, the guides page, two guides from today's sitemap and ukwr-build.json answer 200 with real content.
            down = a page failed in this run AND in the run before (one blip is not a finding).
MODE links  daily: every page in the sitemap answers 200, and so does every internal link and PDF on those pages.
MODE seo    weekly: every sitemap page has a title, a meta description, a canonical address that is its own address,
            no noindex, and one h1; and the security certificate has more than 21 days left.
Writes OUT_DIR/report.json. Prints one line."""
import sys, os, re, json, ssl, socket, html, time, datetime, subprocess, urllib.parse, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules

MODE, O, ST = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(O, exist_ok=True)
SITE = 'https://ukworkrights.co.uk'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)

def get(url, body=True, tries=2):
    code, data = '000', b''
    if not polite.allowed(url): return 'robots', b''   # 9 Dec 2026: another site's robots.txt says no (our own site is never limited)
    for a in range(tries):
        args = ['curl', '-sL', '--compressed', '-m', '40', '-A', UA, '-w', '\n%{http_code}', url]
        if not body: args[1:1] = ['-r', '0-2047']
        with polite.slot(url): r = subprocess.run(args, capture_output=True)
        b = r.stdout; i = b.rfind(b'\n'); code = b[i + 1:].decode(errors='ignore').strip(); data = b[:i]
        if r.returncode != 0 and code in ('200', '206'): code = '000'
        if code in ('200', '206', '404', '410'): break
        time.sleep(5)
    return code, data

def sitemap():
    code, sm = get(SITE + '/sitemap.xml')
    if code != '200': return None
    return sorted(set(re.findall(r'<loc>\s*(https://ukworkrights\.co\.uk/[^<\s]*)', sm.decode('utf-8', 'ignore'))))

rep = {'mode': MODE, 'at': now.isoformat()}

if MODE == 'up':
    # 29 Nov 2026: the two guides come from today's sitemap (the old fixed addresses did not exist, so it tested 3 pages, not 5)
    pages = [SITE + '/', SITE + '/guides.html', SITE + '/ukwr-build.json']
    sm_ = sitemap()
    gs = [u for u in (sm_ or []) if '/guide-' in u]
    pages[2:2] = [gs[0], gs[len(gs) // 2]] if len(gs) > 1 else [SITE + '/sitemap.xml']   # no sitemap: test the sitemap itself (it fails, so a down site still shows as down)
    res = []
    for u in pages:
        t = time.time(); code, b = get(u, tries=1); ms = int((time.time() - t) * 1000)
        ok = code == '200' and (len(b) > 2000 or u.endswith('.json'))
        if u.endswith('.json') and ok:
            try: rep['liveBuild'] = json.loads(b).get('build', '')
            except Exception: ok = False
        res.append({'url': u, 'status': code, 'ms': ms, 'ok': ok})
    failed = [r for r in res if not r['ok']]   # the guides come from today's sitemap, so a 404 is a real fault
    prev = {}
    try: prev = json.load(open(os.path.join(ST, 'status', 'site-up.json'), encoding='utf-8')).get('counts', {})
    except Exception: pass
    rep.update(pages=res, failed=[r['url'] for r in failed], failedBefore=prev.get('failed_now', 0),
               down=bool(failed) and prev.get('failed_now', 0) > 0, slowestMs=max(r['ms'] for r in res))

elif MODE == 'links':
    pages = sitemap()
    if pages is None: print('STOP: sitemap not read'); sys.exit(1)
    def page(u):
        code, b = get(u)
        links = set()
        if code == '200':
            for h in re.findall(r'href=["\']([^"\'#]+)', b.decode('utf-8', 'ignore')):   # 29 Nov 2026: live links can be single-quoted
                h = html.unescape(h)
                if h.startswith(('mailto:', 'tel:', 'javascript:', 'data:')): continue
                if re.search(r"['+\s{}<>]", h): continue   # text inside page scripts, not a real link
                full = urllib.parse.urljoin(u, h).split('#')[0]
                if full.startswith(SITE + '/') and '/api/' not in full: links.add(full)
        return u, code, links
    with cf.ThreadPoolExecutor(8) as ex: got = list(ex.map(page, pages))
    bad_pages = [{'url': u, 'status': c} for u, c, _ in got if c != '200']
    where = {}
    for u, c, ls in got:
        for l in ls: where.setdefault(l, []).append(u)
    # the guide PDFs are linked by ukwr-chrome.js, not in the page HTML: one per guide in its list, plus the topic PDFs
    code, js = get(SITE + '/ukwr-chrome.js')
    js = js.decode('utf-8', 'ignore') if code == '200' else ''
    m = re.search(r'UKWR_FREE_PDF_SINGLE\s*=\s*(\{.*?\});', js)
    singles = set(json.loads(m.group(1))) if m else set()
    for u in pages:
        g = re.match(r'https://ukworkrights\.co\.uk/guide-([a-z0-9-]+)\.html$', u)
        if g and g.group(1) in singles: where.setdefault(SITE + '/guide-pdfs/guides/UKWR-' + g.group(1) + '.pdf', []).append(u)
    for t in set(re.findall(r'/?guide-pdfs/(UKWR-[A-Za-z0-9-]+\.pdf)', ''.join(b.decode('utf-8', 'ignore') for b in [get(SITE + '/guides.html')[1]]) + js)):
        where.setdefault(SITE + '/guide-pdfs/' + t, []).append(SITE + '/guides.html')
    rep_singles = len(singles)
    todo = sorted(set(where) - set(pages))
    def head(l):
        code, _ = get(l, body=False)
        return l, code
    with cf.ThreadPoolExecutor(8) as ex: chk = list(ex.map(head, todo))
    broken = [{'url': l, 'status': c, 'on': sorted(where[l])[:5], 'onCount': len(where[l])} for l, c in chk if c not in ('200', '206')]
    pdfs = [l for l in todo if l.lower().endswith('.pdf')]
    rep.update(pages=len(pages), pagesBad=bad_pages, linksChecked=len(todo) - len(pdfs), pdfsChecked=len(pdfs), pdfList=rep_singles,
               broken=broken, brokenPdfs=[b for b in broken if b['url'].lower().endswith('.pdf')])

elif MODE == 'seo':
    pages = sitemap()
    if pages is None: print('STOP: sitemap not read'); sys.exit(1)
    def look(u):
        code, b = get(u)
        if code != '200': return {'url': u, 'problems': ['answers ' + code]}
        s = b.decode('utf-8', 'ignore'); p = []
        head = s.split('</head>')[0]
        t = re.search(r'<title[^>]*>(.*?)</title>', head, re.S)
        if not t or not t.group(1).strip(): p.append('no title')
        d = re.search(r'<meta[^>]+name=["\']description["\'][^>]*content=["\']([^"\']*)', head, re.I) or re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*name=["\']description', head, re.I)
        if not d or not d.group(1).strip(): p.append('no meta description')
        c = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]*href=["\']([^"\']+)', head, re.I) or re.search(r'<link[^>]+href=["\']([^"\']+)["\'][^>]*rel=["\']canonical', head, re.I)
        norm = lambda x: x.rstrip('/').replace('.html', '')
        if not c: p.append('no canonical')
        elif norm(html.unescape(c.group(1))) != norm(u): p.append('canonical points elsewhere: ' + c.group(1)[:120])
        if re.search(r'<meta[^>]+name=["\']robots["\'][^>]*noindex', head, re.I): p.append('noindex')
        h1 = len(re.findall(r'<h1[\s>]', s, re.I))
        if h1 != 1: p.append('%d h1 headings' % h1)
        return {'url': u, 'problems': p}
    with cf.ThreadPoolExecutor(8) as ex: res = list(ex.map(look, pages))
    issues = [r for r in res if r['problems']]
    days = None
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection(('ukworkrights.co.uk', 443), timeout=20) as sock:
            with ctx.wrap_socket(sock, server_hostname='ukworkrights.co.uk') as ss:
                exp = datetime.datetime.strptime(ss.getpeercert()['notAfter'], '%b %d %H:%M:%S %Y %Z').replace(tzinfo=datetime.timezone.utc)
                days = (exp - now).days
    except Exception as e:
        rep['certError'] = str(e)[:120]
    rep.update(pages=len(pages), issues=issues[:200], issueCount=len(issues), certDaysLeft=days)
else:
    print('unknown mode'); sys.exit(2)

# 10 Dec 2026 (single source plan step 4): the check says what it found. Its result, why and counts (moved here from
# ukwr-status-write.py, same rules) and its notice block (the issue's words and what the findings mark is made from, moved
# here from ukwr-notify.py, same words) go into report.json; the reporters only pass them on (tools/ukwr_notice.py).
import ukwr_notice


def verdict_for(job, rep, now):
    result, why = 'ok', ''
    if job == 'site-up':
        counts = {'pages': len(rep['pages']), 'failed_now': len(rep['failed']), 'slowest_ms': rep['slowestMs'], 'live_build': rep.get('liveBuild', ''), 'pages_tested': len(rep['pages'])}
        if rep['down']:      # checked first: when the site is down its sitemap is down too (review 29 Nov 2026)
            result = 'findings'; why = 'down twice in a row: ' + ', '.join(rep['failed'])[:200]
        elif len(rep['pages']) < 4:
            result = 'check looks broken'; why = 'only %d pages tested' % len(rep['pages'])
    elif job == 'site-links':
        counts = {'pages': rep['pages'], 'pages_bad': len(rep['pagesBad']), 'links_checked': rep['linksChecked'], 'pdfs_checked': rep['pdfsChecked'],
                  'broken': len(rep['broken']), 'broken_pdfs': len(rep['brokenPdfs']), 'changed': len(rep['pagesBad']) + len(rep['broken'])}
        if rep['pages'] < 100:
            result = 'check looks broken'; why = 'fewer than 100 pages in the sitemap'
        elif rep['pagesBad'] or rep['broken']:
            result = 'findings'
    else:
        counts = {'pages': rep['pages'], 'issues': rep['issueCount'], 'cert_days_left': rep.get('certDaysLeft'), 'changed': rep['issueCount']}
        if rep.get('certDaysLeft') is not None and rep['certDaysLeft'] < 21:
            result = 'findings'; why = 'security certificate has %s days left' % rep['certDaysLeft']
        elif rep['issueCount']:
            result = 'findings'
    return result, why, counts


def notice_for(job, rep):
    if job == 'site-up':
        return ukwr_notice.make('the site did not answer twice in a row', ['{row:why}'], when='minute')
    if job == 'site-links':
        return ukwr_notice.make('{changed} broken links or pages',
            ['{pages} sitemap pages, {links_checked} internal links and {pdfs_checked} PDFs checked. {pages_bad} pages and {broken} links do not answer ({broken_pdfs} PDFs).'],
            mark={'first': ['broken', 'pagesBad']})
    return ukwr_notice.make('{issues} pages with problems',
        ['{pages} pages checked for title, description, canonical, noindex and one h1. Certificate days left: {cert_days_left|None}.'],
        mark={'first': ['issues']})


ukwr_notice.attach(rep, {'up': 'site-up', 'links': 'site-links', 'seo': 'site-seo'}.get(MODE, MODE), notice_for, verdict_for)
json.dump(rep, open(os.path.join(O, 'report.json'), 'w'), ensure_ascii=False, indent=1)
print('site health', MODE, json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in rep.items() if k not in ('at', 'mode')})[:400])
