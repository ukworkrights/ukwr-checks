#!/usr/bin/env python3
"""UKWR home reader v1 (10 Dec 2026, the owner: "my PC is almost always on and if I can run something off that I'm more than
happy to keep it on").

Runs once a night on the owner's PC (Windows Task Scheduler), not on GitHub. Some official websites (mygov.scot, gov.scot,
SPSO, INWO, SSSC, Registers of Scotland, england.nhs.uk) answer GitHub's servers with a robot check (202) or a refusal (403),
so those pages go unread. This script reads ONLY those pages, from the home connection, and saves what it read to the
"home-reads" branch of ukworkrights/ukwr-checks. The GitHub checks then use a copy that is under 48 hours old in place of
the page they could not read (tools/ukwr_polite.py, home_copy).

Rules (the same as every UKWR check):
  - it names itself honestly: UKWorkRightsChecker, with a link to our sources page; it never pretends to be a browser;
  - it obeys each site's robots.txt (RFC 9309, the same reading as tools/ukwr_polite.py) and its Crawl-delay;
  - one page at a time, at least 5 seconds between two pages from the same site; never retries a 202, 403 or 429;
  - it reads nothing but the pages the checks could not read (at most 400 a night);
  - it only LOOKS: it cannot change the website, and it writes nowhere but the home-reads branch.

Use:
  python ukwr-home-reader.py --test     read 10 of the blocked pages and show what came back; saves nothing
  python ukwr-home-reader.py            the nightly run: read the blocked pages and save them to the home-reads branch
The GitHub key (fine-grained, ukwr-checks only, Contents: read and write) is read from
%USERPROFILE%\\.ukwr-home-reader\\home-reader-token.txt. The log is home-reader.log in the same folder.
Only the standard Python library is used.
"""
import os, re, sys, json, time, base64, hashlib, datetime, urllib.request, urllib.error, urllib.parse, collections

VERSION = 'home-reader v3 (10 Dec 2026, self-updating through tools/ukwr-home-launcher.py)'
NAME = 'UKWorkRightsChecker'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
REPO = 'ukworkrights/ukwr-checks'
BRANCH = 'home-reads'
RAW = 'https://raw.githubusercontent.com/' + REPO + '/status/'
API = 'https://api.github.com/repos/' + REPO
MIN_GAP = 5.0          # seconds between two pages from the same site (more if the site's robots.txt asks for more)
MAX_PAGES = 400
MAX_BYTES = 15 * 1024 * 1024
TRY = ('202', '403', '000', 'robots')   # turned away on GitHub. 'robots' is included because a site whose robots.txt GitHub could
# not read is closed on GitHub too; this script reads robots.txt again from home and still never reads a page it says no to.
SKIP_HOSTS = ('legislation.gov.uk', 'caa.co.uk', 'niassembly.gov.uk', 'nhsemployers.org', 'sssc.uk.com')
# The home-reads branch is public, like the source library, so only Open Government Licence pages go there: the library's
# SKIP list (tools/ukwr-library.py) plus SSSC (quoted with its permission, and it asked us to keep the amount small).
CHALLENGE = re.compile(rb'(?i)captcha|just a moment|access denied|request unsuccessful|incapsula|are you a robot|verify you are human|cf-chl|attention required')
READ_LIMIT = 90 * 60   # seconds; then save what was read (the scheduled task stops at 2 hours)
HOME = os.path.join(os.path.expanduser('~'), '.ukwr-home-reader')   # not AppData: Microsoft Store Python keeps a private copy of AppData
os.makedirs(HOME, exist_ok=True)
LOG = os.path.join(HOME, 'home-reader.log')


def say(*a):
    line = '%s %s' % (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), ' '.join(str(x) for x in a))
    print(line)
    try:
        with open(LOG, 'a', encoding='utf-8') as f: f.write(line + '\n')
    except OSError: pass


# ---- robots.txt, read exactly as tools/ukwr_polite.py reads it (copied word for word: parse, _pattern, _group, may_read) ----
def _pattern(path):
    end = path.endswith('$')
    if end: path = path[:-1]
    rx = ''.join('.*' if ch == '*' else re.escape(ch) for ch in path)
    return re.compile('^' + rx + ('$' if end else ''))


def parse(text):
    groups, cur, last_was_agent = {}, [], False
    for raw in text.splitlines():
        line = raw.split('#', 1)[0].strip()
        if ':' not in line: continue
        key, val = [x.strip() for x in line.split(':', 1)]
        key = key.lower()
        if key == 'user-agent':
            if not last_was_agent: cur = []
            agent = val.lower()
            cur.append(agent); groups.setdefault(agent, {'rules': [], 'delay': None})
            last_was_agent = True
            continue
        last_was_agent = False
        if not cur: continue
        for a in cur:
            g = groups[a]
            if key in ('allow', 'disallow'):
                if key == 'disallow' and val == '': continue
                g['rules'].append((key == 'allow', len(val), _pattern(val)))
            elif key == 'crawl-delay':
                try: g['delay'] = max(g['delay'] or 0, float(val))
                except ValueError: pass
            elif key == 'request-rate':
                m = re.match(r'(\d+)\s*/\s*(\d+)\s*([smh]?)', val)
                if m and int(m.group(1)) > 0:
                    secs = int(m.group(2)) * {'': 1, 's': 1, 'm': 60, 'h': 3600}[m.group(3)] / int(m.group(1))
                    g['delay'] = max(g['delay'] or 0, secs)
    return groups


def _group(groups):
    mine = [g for a, g in groups.items() if a != '*' and a and a in NAME.lower()]
    if mine:
        return {'rules': [r for g in mine for r in g['rules']], 'delay': max([g['delay'] or 0 for g in mine]) or None}
    return groups.get('*', {'rules': [], 'delay': None})


def may_read(groups, path):
    best = None
    for allow, length, rx in _group(groups)['rules']:
        if rx.match(path) and (best is None or length > best[1] or (length == best[1] and allow)):
            best = (allow, length)
    return True if best is None else best[0]
# ---- end of the copy ----


def fetch(url, timeout=60, token=None, data=None, method=None, accept=None, want_headers=False):
    """(code as text, body bytes, content type). Never raises."""
    h = {'User-Agent': UA, 'Accept-Language': 'en-GB,en'}
    if accept: h['Accept'] = accept
    if token: h['Authorization'] = 'Bearer ' + token; h['X-GitHub-Api-Version'] = '2022-11-28'
    if data is not None: h['Content-Type'] = 'application/json'; data = json.dumps(data).encode()
    rq = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            body = r.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES: return 'big', b'', ''
            if r.headers.get('Content-Encoding', '') not in ('', 'identity'): return 'encoded', b'', ''
            return str(r.status), body, r.headers.get('Content-Type', '')
    except urllib.error.HTTPError as e:
        try: body = e.read(200000)
        except Exception: body = b''
        return str(e.code), body, (e.headers.get('Retry-After', '') if e.code in (403, 429) and token else e.headers.get('Content-Type', '')) if e.headers else ''
    except Exception as e:
        return '000', str(e).encode(), ''


class Sites:
    def __init__(self):
        self.s = {}

    def get(self, url):
        p = urllib.parse.urlsplit(url); base = '%s://%s' % (p.scheme, p.netloc.lower())
        if base not in self.s:
            code, body, _ = fetch(base + '/robots.txt', timeout=30)
            text = body.decode('utf-8', 'ignore')
            if code.startswith('2') and not text.lstrip().lower().startswith(('<!doctype', '<html')):
                g = parse(text); d = _group(g)['delay']; st = {'state': 'rules', 'groups': g, 'gap': max(MIN_GAP, d or 0)}
            elif code.startswith('4'):
                st = {'state': 'none', 'groups': {}, 'gap': MIN_GAP}
            else:
                st = {'state': 'closed', 'groups': {}, 'gap': MIN_GAP}   # robots.txt not readable: read nothing from this site
            st['next'] = 0.0
            self.s[base] = st
            say('robots.txt', base, '->', st['state'], '(%s), %.0f s between pages' % (code, st['gap']))
        return self.s[base]

    def allowed(self, url):
        st = self.get(url)
        if st['state'] == 'closed': return False
        if st['state'] != 'rules': return True
        p = urllib.parse.urlsplit(url)
        return may_read(st['groups'], (p.path or '/') + ('?' + p.query if p.query else ''))

    def wait(self, url):
        st = self.get(url); w = st['next'] - time.monotonic()
        if w > 0: time.sleep(w)

    def done(self, url):
        st = self.get(url); st['next'] = time.monotonic() + st['gap']


def blocked_list():
    """The pages the GitHub checks could not read, newest reports first, robots-blocked pages left out."""
    found = collections.OrderedDict()
    # 19 Dec 2026: the email look's matches first (a page an official update email linked today), then the page watch and quote check
    for name in ('inbox-look/report-latest.json', 'page-watch/report-latest.json', 'quote-check/report-latest.json'):
        code, body, _ = fetch(RAW + name + '?r=%d' % time.time(), timeout=60)
        if code != '200': say('could not read', name, code); continue
        try: rep = json.loads(body.decode('utf-8'))
        except ValueError: say('could not read', name, '(not JSON)'); continue
        for x in rep.get('unread') or []:
            u = (x.get('url') or '').strip()
            st = str(x.get('status') or (x.get('why') or '').replace('HTTP', '')).strip()
            host = urllib.parse.urlsplit(u).netloc.lower()
            if any(host == d or host.endswith('.' + d) for d in SKIP_HOSTS): continue
            if u.startswith('https://') and st in TRY: found.setdefault(u, st)
    return list(found.items())


def spread(urls):
    by = collections.OrderedDict()
    for u in urls: by.setdefault(urllib.parse.urlsplit(u).netloc, []).append(u)
    out = []
    for i in range(max([len(v) for v in by.values()] or [0])):
        for v in by.values():
            if i < len(v): out.append(v[i])
    return out


def read_all(urls):
    sites, got, tried = Sites(), {}, {}
    start = time.monotonic()
    for n, u in enumerate(urls, 1):
        if time.monotonic() - start > READ_LIMIT:
            say('time limit reached: saving the %d pages read so far' % len(got)); break
        if not sites.allowed(u):
            tried[u] = {'code': 'robots'}; say('%3d robots.txt says no:' % n, u); continue
        sites.wait(u)
        code, body, ctype = fetch(u)
        sites.done(u)
        tried[u] = {'code': code, 'bytes': len(body)}
        ok = code == '200' and len(body) > 200 and not CHALLENGE.search(body[:30000])
        if code == '200' and not ok: tried[u]['code'] = 'challenge'   # a robot check or refusal page sent as 200: never saved
        say('%3d %s %7d bytes %s' % (n, code, len(body), u))
        if ok: got[u] = (body, ctype)
    return got, tried


def save(token, got, tried):
    """One commit on the home-reads branch holding tonight's pages (old nights are not kept)."""
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    tree, pages = [], {}
    for u, (body, ctype) in got.items():
        key = hashlib.sha1(u.encode()).hexdigest()
        blob = {'content': base64.b64encode(body).decode(), 'encoding': 'base64'}
        code, b, ra = fetch(API + '/git/blobs', token=token, method='POST', data=blob)
        if code in ('403', '429'):   # GitHub's limit on writes: wait as it asks (at most a minute), then try once more
            time.sleep(min(60, int(ra) if str(ra).isdigit() else 60))
            code, b, _ = fetch(API + '/git/blobs', token=token, method='POST', data=blob)
        time.sleep(1)   # about 60 writes a minute, under GitHub's limit
        if code != '201': say('could not save', u, code, b[:200]); continue
        tree.append({'path': 'pages/' + key + '.bin', 'mode': '100644', 'type': 'blob', 'sha': json.loads(b)['sha']})
        pages[u] = {'file': 'pages/' + key + '.bin', 'code': '200', 'at': now, 'bytes': len(body), 'type': ctype,
                    'sha256': hashlib.sha256(body).hexdigest()}
    index = {'by': VERSION, 'ran_at': now, 'tried': len(tried), 'read': len(pages), 'pages': pages,
             'not_read': {u: t for u, t in tried.items() if u not in pages}}
    tree.append({'path': 'index.json', 'mode': '100644', 'type': 'blob',
                 'content': json.dumps(index, ensure_ascii=False, indent=1)})
    tree.append({'path': 'README.md', 'mode': '100644', 'type': 'blob', 'content':
                 '# Home reads\n\nPages the GitHub checks could not read, read once a night from the owner\'s home connection '
                 'by tools/ukwr-home-reader.py (honest name UKWorkRightsChecker, robots.txt obeyed). Only the newest night is kept. '
                 'The checks use a page here only when it is under 48 hours old (tools/ukwr_polite.py, home_copy).\n'})
    code, b, _ = fetch(API + '/git/trees', token=token, method='POST', data={'tree': tree})
    if code != '201': say('could not save the tree', code, b[:300]); return False
    code, b, _ = fetch(API + '/git/commits', token=token, method='POST',
                       data={'message': 'Home reads %s: %d of %d pages read' % (now[:16], len(pages), len(tried)),
                             'tree': json.loads(b)['sha'], 'parents': []})
    if code != '201': say('could not save the commit', code, b[:300]); return False
    sha = json.loads(b)['sha']
    code, b, _ = fetch(API + '/git/refs/heads/' + BRANCH, token=token, method='PATCH', data={'sha': sha, 'force': True})
    if code == '404' or code == '422':
        code, b, _ = fetch(API + '/git/refs', token=token, method='POST', data={'ref': 'refs/heads/' + BRANCH, 'sha': sha})
    if code not in ('200', '201'): say('could not move the home-reads branch', code, b[:300]); return False
    say('saved %d pages to the %s branch' % (len(pages), BRANCH))
    return True


def main():
    if '--selftest' in sys.argv:   # the launcher runs this before it uses a new copy from GitHub
        print(VERSION, 'ok'); return 0
    test = '--test' in sys.argv
    say('UKWR', VERSION, '- test run, nothing is saved' if test else '- nightly run')
    todo = blocked_list()
    if not todo:
        say('nothing to read: the checks read every page they were allowed to (or their reports could not be read)'); return 0
    if test: urls = spread([u for u, st in todo if st != 'robots'])[:10]   # the test tries pages GitHub was turned away from
    else: urls = spread([u for u, _ in todo])[:MAX_PAGES]
    say('pages GitHub could not read: %d; reading %d now' % (len(todo), len(urls)))
    got, tried = read_all(urls)
    by = collections.Counter(t['code'] for t in tried.values())
    say('RESULT: %d of %d read from home. Answers: %s' % (len(got), len(tried), dict(by)))
    if test:
        hosts = collections.defaultdict(lambda: [0, 0])
        for u, t in tried.items():
            h = urllib.parse.urlsplit(u).netloc; hosts[h][1] += 1; hosts[h][0] += u in got
        for h, (a, b) in sorted(hosts.items()): say('   %-28s %d of %d read' % (h, a, b))
        say('Good news if most were read: the nightly run will fill those gaps.' if got else
            'None were read from home either: tell Claude, and we go with the emails instead.')
        return 0
    token_file = os.path.join(HOME, 'home-reader-token.txt')
    try: token = open(token_file, encoding='utf-8').read().strip()
    except OSError: say('no GitHub key at', token_file, '- nothing saved'); return 1
    return 0 if save(token, got, tried) else 1


if __name__ == '__main__':
    try: sys.exit(main())
    except Exception as e:
        say('STOPPED:', repr(e)); sys.exit(1)
