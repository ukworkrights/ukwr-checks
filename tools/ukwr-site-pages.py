#!/usr/bin/env python3
"""UKWR site pages check v1 (29 Nov 2026). Runs every day on GitHub, free. It only LOOKS: it never changes the site.
Reads our own pages as a visitor's browser first gets them (the page source) and checks the things the other checks miss.
Usage: ukwr-site-pages.py live|FOLDER OUT_DIR STATUS_DIR
On every sitemap page:
  two_titles     more than one <title> in the head (one inside a script does not count)
  long_title     title over 70 characters
  raw_link_code  markdown link code showing as text: [words](address)
  footer_links   privacy, cookies or terms link missing from the page source (added only by script)
On every guide:
  box_no_source  a quote box with no linked source line
  no_licence     no licence line;   no_disclaimer   no disclaimer
  future_passed  a quote that still says "will ... on <date>" when the date has passed (2 Dec 2026: not when the same sentence
                 says "made before <date>" first; that is a standing rule about which rules apply)
  junk_title     a box title that is a page button or menu label ("Share this page", "Sign in", "Downloads", "Part of" ...),
                 picked up from the official page instead of a heading (2 Dec 2026, owner: fix these and stop them coming back)
  no_adviser_line  a heading about immigration, visas or asylum and no "Find an immigration adviser" line
  differ_order   an "Official sources differ" block (marked <div class="q-sources-differ">) not in the order law, dated newest first, undated
  nation_mix     (count only, never an alert) an all-UK guide with boxes from two nations' bodies under one heading
                 and no nation named in the heading
Once (live only):
  robots         robots.txt names a page (a Disallow line ending .html): it tells anyone reading it where the page is
  redirects      a sitemap address or an internal link that answers 301, 302 or 308 instead of 200
  help_dead      a link in a note line that answers 404 or 410 on this run AND the run before
Reviewed findings (2 Dec 2026, owner): tools/ukwr-site-pages-ok.json lists findings that were looked at and need no change
(the official page still has those exact words). They are left out of "open" and "new" and listed under "reviewed". The key
holds the flagged words, so if the box's words change, it is a new finding again.
A finding is NEW the first day it is seen; the run only counts as "findings" when there is a new one.
Writes OUT_DIR/report.json and OUT_DIR/state.json (kept on the status branch as site-pages/state.json)."""
import sys, os, re, json, html, glob, time, datetime, subprocess, urllib.parse, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules

SRC, O, ST = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(O, exist_ok=True)
SITE = 'https://ukworkrights.co.uk'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0); today = now.date()
MON = 'january february march april may june july august september october november december'.split()

def curl(url, follow=True, head=False):
    args = ['curl', '-s', '--compressed', '-m', '40', '-A', UA, '-w', '\n%{http_code} %{redirect_url}', url]
    if follow: args.insert(1, '-L')
    if head: args[1:1] = ['-r', '0-1023']
    if not polite.allowed(url): return 'robots', b'', ''   # 9 Dec 2026: another site's robots.txt says no (our own site is never limited)
    with polite.slot(url): r = subprocess.run(args, capture_output=True)
    b = r.stdout; i = b.rfind(b'\n')
    tail = b[i + 1:].decode(errors='ignore').split(' ', 1)
    code = tail[0].strip() if r.returncode == 0 or tail[0].strip() not in ('200', '206') else '000'
    return code, b[:i], (tail[1].strip() if len(tail) > 1 else '')

# 1. the pages
pages = {}
if SRC == 'live':
    code, sm, _ = curl(SITE + '/sitemap.xml')
    locs = sorted(set(re.findall(r'<loc>\s*(https://ukworkrights\.co\.uk/[^<\s]*)', sm.decode('utf-8', 'ignore'))))
    if code != '200' or len(locs) < 100: print('STOP: sitemap not read'); sys.exit(1)
    def one(u):
        for a in range(2):
            c, b, _ = curl(u)
            if c == '200': break
            time.sleep(3)
        return u, c, b.decode('utf-8', 'ignore')
    with cf.ThreadPoolExecutor(6) as ex:
        for u, c, s in ex.map(one, locs):
            if c == '200': pages[u] = s
    if len(pages) < len(locs) * 0.95: print('STOP: could not read our own pages'); sys.exit(1)
else:
    for f in sorted(glob.glob(os.path.join(SRC, '*.html'))):
        pages[SITE + '/' + os.path.basename(f)] = open(f, encoding='utf-8', errors='ignore').read()
    locs = sorted(pages)

found = []
def add(kind, page, detail):
    found.append({'key': kind + '|' + (page.rsplit('/', 1)[1] or '/') + '|' + re.sub(r'\W+', '', detail.lower())[:50], 'kind': kind,
                  'page': page.rsplit('/', 1)[1] or '/', 'detail': detail[:260]})
NI = ('nidirect', 'Department for Communities', 'Department of Justice', 'Department for the Economy', 'Northern Ireland', 'Department of Education (NI)', 'Department of Health (NI)', 'Department for Infrastructure')
SC = ('mygov.scot', 'gov.scot', 'Scottish', 'SPSO', 'SPPA')
WA = ('gov.wales', 'Welsh', 'Wales')
def body_nation(label):
    for n, names in (('Northern Ireland', NI), ('Scotland', SC), ('Wales', WA)):
        if any(x in label for x in names): return n
    return ''
def dkey(b):
    k = b.get('kind'); return (0, '') if k == 'law' else ((1, b.get('date', '')) if k == 'dated' else (2, ''))
# 2 Dec 2026: page buttons and menu labels that are never a heading for the words under them
JUNK = re.compile(r'(?i)^(share this page|share|print this page|print|sign in|sign out|log in|downloads?|part of|more in this topic|in this section|on this page|contents|skip to main content|back to top|menu|search|cookies|related content|related links|explore the topic|is this page useful\??|was this page useful\??|report a problem with this page|help us improve gov\.uk|follow us|subscribe|print entire guide|open all|close all|show all sections|hide all sections)$')
OK = {}
try: OK = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ukwr-site-pages-ok.json'), encoding='utf-8')).get('reviewed', {})
except Exception: pass
nation_mix = 0; differ_blocks = 0; help_links = {}; internal = {}
for u, s in pages.items():
    name = u.rsplit('/', 1)[1]
    noscript = re.sub(r'(?is)<script\b.*?</script>', ' ', s)
    head = noscript.split('</head>')[0]
    titles = re.findall(r'(?is)<title[^>]*>(.*?)</title>', head)
    if len(titles) > 1: add('two_titles', u, '%d title tags in the head' % len(titles))
    if titles and len(html.unescape(titles[0]).strip()) > 70: add('long_title', u, '%d characters: %s' % (len(html.unescape(titles[0]).strip()), html.unescape(titles[0]).strip()))
    text = re.sub(r'(?s)<[^>]+>', ' ', re.sub(r'(?is)<(style|noscript|svg|code|pre)\b.*?</\1>', ' ', noscript.split('</head>')[-1]))
    for m in re.finditer(r'\[[^\]\n\[]{2,90}\]\((?:https?://|/|guide-|[a-z0-9-]+\.html)[^)\s]*\)', text): add('raw_link_code', u, m.group(0))
    missing = [x for x in ('privacy', 'cookies', 'terms') if not re.search(r'href=["\'](?:https://ukworkrights\.co\.uk)?/?%s(\.html)?["\']' % x, noscript)]
    if missing and not re.search(r'(?i)<meta[^>]+name="robots"[^>]+noindex', head): add('footer_links', u, 'not in the page source: ' + ', '.join(missing))
    for h in re.findall(r'href=["\']([^"\'#]+)', noscript):
        h = html.unescape(h)
        if h.startswith(('mailto:', 'tel:', 'javascript:', 'data:')) or re.search(r"['+\s{}<>]", h): continue
        full = urllib.parse.urljoin(u, h)
        if full.startswith(SITE + '/') and '/api/' not in full and '/.netlify/' not in full: internal.setdefault(full, name)
    if not name.startswith(('guide-', 'letter-')): continue   # step 8-0 (4 Dec 2026): letter guide pages hold boxes too
    for seg in re.split(r'(?=<div class="q-box)', s)[1:]:    # each box runs to the next box or heading
        seg = re.split(r'<h2\b', seg)[0]
        if '<blockquote' in seg and not re.search(r'<p class="q-src[^"]*">(?:(?!</p>).)*?<a\b[^>]*href="https?://', seg, re.S):
            add('box_no_source', u, ' '.join(html.unescape(re.sub('<[^>]+>', ' ', seg)).split())[:120])
    if 'class="q-licence"' not in s: add('no_licence', u, 'no licence line')
    if 'class="guide-disclaimer"' not in s: add('no_disclaimer', u, 'no disclaimer')
    for bq in re.findall(r'<blockquote class="q-text[^"]*">(.*?)</blockquote>', s, re.S):   # 4 Dec 2026: long boxes read too
        t = ' '.join(html.unescape(re.sub('<[^>]+>', ' ', bq)).split())
        for m in re.finditer(r'(?i)\b(?:will|is due to|are due to|is expected to|are expected to|plans? to|is planned to|is set to)\b[^.;:(]{0,90}?\b(?:on|from|by|in force on|into effect on|into force on)\s+(\d{1,2})(?:st|nd|rd|th)? (%s) (20\d\d)' % '|'.join(MON), t):
            try: d = datetime.date(int(m.group(3)), MON.index(m.group(2).lower()) + 1, int(m.group(1)))
            except ValueError: continue
            # 30 Nov 2026: "will ... from 1 April 2026 until 31 March 2027" (or "to 11.59pm on ...") is a period still running, not a passed future date
            e = re.match(r'(?i)\s*(?:until|to|and ending on|ending on)\s+(?:(?:midnight|noon|\d{1,2}(?:[.:]\d{2})?\s*[ap]\.?m\.?)\s+on\s+)?(\d{1,2})(?:st|nd|rd|th)? (%s) (20\d\d)' % '|'.join(MON), t[m.end():])
            try: running = bool(e) and datetime.date(int(e.group(3)), MON.index(e.group(2).lower()) + 1, int(e.group(1))) >= today
            except ValueError: running = False
            # 2 Dec 2026: "... made before 8 April 2026 will be decided in accordance with the rules in force from 7 April 2026" is a
            # standing rule about which rules apply, not an event still to come: skip when the same sentence says "before" first
            lead = re.split(r'[.;:!?]\s', t[:m.start()])[-1]
            if d < today and not running and not re.search(r'(?i)\b(before|until|up to|prior to|not be affected)\b', m.group(0)) and not re.search(r'(?i)\bbefore\b', lead): add('future_passed', u, m.group(0))
    for tt in re.findall(r'<p class="q-title">(.*?)</p>', s, re.S):
        tt = ' '.join(html.unescape(re.sub('<[^>]+>', ' ', tt)).split())
        if JUNK.match(tt): add('junk_title', u, 'box title "%s" is a page button or menu label, not a heading' % tt)
    heads = [html.unescape(re.sub('<[^>]+>', '', h)) for h in re.findall(r'(?s)<h2[^>]*>(.*?)</h2>', s)]
    if any(re.search(r'(?i)immigration|\bvisas?\b|asylum|leave to remain|recourse to public funds', h) for h in heads) and not re.search(r'(?i)find an immigration advis|regulated immigration advi', s):
        add('no_adviser_line', u, 'a heading covers immigration and the guide has no immigration adviser line')
    for blk in re.findall(r'<div class="q-sources-differ"[^>]*>(.*?)<!-- /q-sources-differ -->', s, re.S):
        differ_blocks += 1
        ks = [dict(re.findall(r'data-(kind|date)="([^"]*)"', t)) for t in re.findall(r'<div class="q-box[^"]*"([^>]*)>', blk)]
        order = [dkey(b) for b in ks]
        good = all(not (a[0] > b[0] or (a[0] == b[0] == 1 and a[1] < b[1])) for a, b in zip(order, order[1:]))
        if not good or any('kind' not in b for b in ks): add('differ_order', u, 'block order: ' + ', '.join((b.get('kind', '?') + (' ' + b['date'] if b.get('date') else '')) for b in ks))
    for m0 in re.finditer(r'<div class="q-differ">', s):          # the older "Official sources say different things" blocks: law first
        i0 = m0.end(); depth = 1; blk = ''
        for t in re.finditer(r'<(/?)div\b', s[i0:]):
            depth += -1 if t.group(1) else 1
            if depth == 0: blk = s[i0:i0 + t.start()]; break
        kinds = ['law' if 'legislation.gov.uk' in (re.search(r'<p class="q-src[^"]*">(.*?)</p>', b, re.S) or [0, ''])[1] else 'other' for b in re.split(r'(?=<div class="q-box)', blk)[1:]]
        if 'law' in kinds and 'other' in kinds[:max(i for i, k in enumerate(kinds) if k == 'law')]:
            add('differ_order', u, 'a law box comes after another source in an "Official sources say different things" block: ' + ', '.join(kinds))
    if not re.search(r'-(gb|england|wales|scotland|northern-ireland|england-wales|uk)\.html$', name):
        for sec in re.split(r'(?=<h2\b)', s)[1:]:
            h2 = re.sub('<[^>]+>', '', (re.search(r'(?s)<h2[^>]*>(.*?)</h2>', sec) or [0, ''])[1])
            nat = {body_nation(re.sub('<[^>]+>', '', l)) for l in re.findall(r'<p class="q-label">(.*?)</p>', sec)}
            if len(nat) > 1 and nat - {''} and not re.search(r'(?i)northern ireland|scotland|wales|england', h2 + ' '.join(re.findall(r'<h3[^>]*>(.*?)</h3>', sec)) + ' '.join(re.findall(r'<p class="q-nation[^"]*">(.*?)</p>', sec))): nation_mix += 1
    for n in re.findall(r'<p class="q-note[^"]*">(.*?)</p>', s, re.S):
        for l in re.findall(r'href="(https?://[^"]+)"', n):
            l = html.unescape(l).split('#')[0]
            if not l.startswith(SITE): help_links.setdefault(l, name)

state = {}
try: state = json.load(open(os.path.join(ST, 'site-pages', 'state.json'), encoding='utf-8'))
except Exception: pass
dead_before = set(state.get('dead_once', [])); dead_now = []; unread = 0; redirects = 0
if SRC == 'live':
    code, rb, _ = curl(SITE + '/robots.txt')
    if code == '200':
        for l in re.findall(r'(?im)^\s*Disallow:\s*(\S+\.html?)\s*$', rb.decode('utf-8', 'ignore')): add('robots', SITE + '/robots.txt', 'robots.txt names the page ' + l)
    def hop(l):
        c, _, to = curl(l, follow=False, head=True); return l, c, to
    with cf.ThreadPoolExecutor(6) as ex:
        for l, c, to in ex.map(hop, sorted(set(locs) | set(internal))):
            if c in ('301', '302', '307', '308'):
                redirects += 1; add('redirects', SITE + '/' + (internal.get(l) or 'sitemap.xml'), '%s answers %s to %s' % (l.replace(SITE, ''), c, to.replace(SITE, '')))
    def alive(l):
        time.sleep(0.5); c, _, _ = curl(l, head=True); return l, c
    with cf.ThreadPoolExecutor(4) as ex:
        for l, c in ex.map(alive, sorted(help_links)):
            if c in ('404', '410'):
                dead_now.append(l)
                if l in dead_before: add('help_dead', SITE + '/' + help_links[l], '%s answers %s (two runs running)' % (l, c))
            elif c not in ('200', '206'): unread += 1

found = list({f_['key']: f_ for f_ in found}.values())   # one finding per key (two boxes with the same words and link count once)
reviewed = [dict(f_, reviewed=OK[f_['key']]) for f_ in found if f_['key'] in OK]
found = [f_ for f_ in found if f_['key'] not in OK]
seen = state.get('open', {}); keep = {}; new = []
for f_ in found:
    f_['first_seen'] = seen.get(f_['key'], today.isoformat()); keep[f_['key']] = f_['first_seen']
    if f_['key'] not in seen: new.append(f_)
json.dump({'open': keep, 'dead_once': dead_now, 'at': now.isoformat()}, open(O + '/state.json', 'w'), ensure_ascii=False)
kinds = {}
for f_ in found: kinds[f_['kind']] = kinds.get(f_['kind'], 0) + 1
rep = {'at': now.isoformat(), 'pages': len(pages), 'guides': sum(1 for u in pages if u.rsplit('/', 1)[1].startswith('guide-')), 'kinds': kinds,
       'nation_mix_sections': nation_mix, 'differ_blocks_marked': differ_blocks, 'help_links': len(help_links), 'help_unread': unread,
       'help_dead_once': len(dead_now), 'internal_links': len(internal), 'redirects': redirects,
       'open': len(keep), 'new_count': len(new), 'new': new[:300], 'found': found[:1500], 'baseline': not state,
       'reviewed_count': len(reviewed), 'reviewed': reviewed[:300]}
# 10 Dec 2026 (single source plan step 4): the check says what it found. Its result, why and counts (moved here from
# ukwr-status-write.py, same rules) and its notice block (the issue's words, moved here from ukwr-notify.py, same words)
# go into report.json; the reporters only pass them on (tools/ukwr_notice.py).
import ukwr_notice


def verdict_for(job, rep, now):
    result, why = 'ok', ''
    counts = {'pages': rep['pages'], 'guides': rep['guides'], 'open': rep['open'], 'changed': rep['new_count'], 'kinds': rep['kinds'],
              'nation_mix_sections': rep['nation_mix_sections'], 'help_links': rep['help_links'], 'help_unread': rep['help_unread'], 'baseline': rep['baseline']}
    if rep['pages'] < 100: result = 'check looks broken'; why = 'fewer than 100 pages read'
    elif rep['baseline']: result = 'baseline'
    elif rep['new_count']: result = 'findings'
    return result, why, counts


def notice_for(job, rep):
    return ukwr_notice.make('{changed} new faults on our own pages',
        ['{pages} pages read. New: {changed}. Open in all: {open}. By kind: {kinds:json}.'],
        mark={'first': ['new']})


ukwr_notice.attach(rep, 'site-pages', notice_for, verdict_for)
json.dump(rep, open(O + '/report.json', 'w'), ensure_ascii=False, indent=1)
print('site pages: pages', len(pages), 'new', len(new), 'open', len(keep), 'reviewed', len(reviewed), kinds, 'nation mix sections', nation_mix, 'help links', len(help_links), 'not read', unread, 'dead once', len(dead_now))
