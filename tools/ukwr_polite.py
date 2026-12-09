#!/usr/bin/env python3
"""UKWR polite reading (9 Dec 2026, the owner: "can we please start respecting all their rules").

Every check that reads another organisation's website asks this file first. For each website it:
  1. reads that site's robots.txt once per run (as UKWorkRightsChecker, the name every check sends),
  2. never reads a page the robots.txt says no to (for our name or for every robot, "*"),
  3. reads one page at a time from that site, never side by side,
  4. waits between pages: the site's own Crawl-delay or Request-rate if it gives one, otherwise MIN_GAP seconds.
Pages on our own site and on GitHub are not limited here (they are ours).

robots.txt rules follow RFC 9309 (the robots exclusion standard), as Google reads them:
  - the group for our name wins over the "*" group; the longest matching rule wins; Allow wins a tie;
  - "*" and "$" in paths are understood;
  - robots.txt missing (404, 410 and other 4xx answers): everything may be read;
  - robots.txt not reachable (5xx, timeout): nothing on that site is read this run (it is listed as unread, never as gone).
A page skipped because robots.txt says no is given the status 'robots', so every check lists it as unread.

Use:
    import ukwr_polite as polite
    if not polite.allowed(url): return 'robots', b''
    with polite.slot(url):
        ... read the page ...
    urls = polite.spread(urls)   # mixes the sites, so six readers work on six different sites
"""
import os, re, time, threading, subprocess, urllib.parse, collections

NAME = 'UKWorkRightsChecker'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
MIN_GAP = float(os.environ.get('UKWR_MIN_GAP', '1.0'))   # seconds between two pages from the same site when it sets no Crawl-delay
OURS = ('ukworkrights.co.uk', 'github.com', 'githubusercontent.com', 'api.anthropic.com', 'netlify.app', 'netlify.com')

_big = threading.Lock()
_sites = {}
log = []   # one line per site: what its robots.txt said (for the run log)


def _host(url):
    p = urllib.parse.urlsplit(url)
    return (p.scheme or 'https'), (p.hostname or '').lower(), (':%d' % p.port if p.port else '')


def _ours(host):
    return any(host == d or host.endswith('.' + d) for d in OURS)


def _pattern(path):
    """A robots.txt path as a regular expression ("*" = anything, "$" at the end = the end)."""
    end = path.endswith('$')
    if end: path = path[:-1]
    rx = ''.join('.*' if ch == '*' else re.escape(ch) for ch in path)
    return re.compile('^' + rx + ('$' if end else ''))


def parse(text):
    """robots.txt text -> {agent: {'rules': [(allow, length, regex)], 'delay': seconds or None}}."""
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
                if key == 'disallow' and val == '': continue          # "Disallow:" with nothing = allow everything
                g['rules'].append((key == 'allow', len(val), _pattern(val)))
            elif key == 'crawl-delay':
                try: g['delay'] = max(g['delay'] or 0, float(val))
                except ValueError: pass
            elif key == 'request-rate':                               # e.g. "1/10s" = one page every 10 seconds
                m = re.match(r'(\d+)\s*/\s*(\d+)\s*([smh]?)', val)
                if m and int(m.group(1)) > 0:
                    secs = int(m.group(2)) * {'': 1, 's': 1, 'm': 60, 'h': 3600}[m.group(3)] / int(m.group(1))
                    g['delay'] = max(g['delay'] or 0, secs)
    return groups


def _group(groups):
    mine = [g for a, g in groups.items() if a != '*' and a and a in NAME.lower()]
    if mine:   # every group naming us (longest name first) counts together
        return {'rules': [r for g in mine for r in g['rules']], 'delay': max([g['delay'] or 0 for g in mine]) or None}
    return groups.get('*', {'rules': [], 'delay': None})


def may_read(groups, path):
    """True when the rules let us read this path (longest match wins, Allow wins a tie)."""
    best = None
    for allow, length, rx in _group(groups)['rules']:
        if rx.match(path) and (best is None or length > best[1] or (length == best[1] and allow)):
            best = (allow, length)
    return True if best is None else best[0]


class _Site:
    def __init__(self, base):
        self.lock = threading.Lock()   # one page at a time from this site
        self.next_at = 0.0
        self.groups, self.state, self.gap = {}, 'open', MIN_GAP
        code, text = '000', ''
        for attempt in range(2):
            r = subprocess.run(['curl', '-sL', '--compressed', '-m', '30', '-A', UA, '-w', '\n%{http_code}', base + '/robots.txt'], capture_output=True)
            b = r.stdout; i = b.rfind(b'\n'); code = b[i + 1:].decode(errors='ignore').strip(); text = b[:i].decode('utf-8', 'ignore')
            if r.returncode == 0 and code[:1] in ('2', '4'): break
            time.sleep(10)
        if code[:1] == '2' and not text.lstrip().lower().startswith(('<!doctype', '<html')):
            self.groups = parse(text)
            d = _group(self.groups)['delay']
            if d: self.gap = max(MIN_GAP, d)
            self.state = 'rules'
        elif code[:1] == '4':
            self.state = 'no robots.txt (%s)' % code
        else:
            self.state = 'closed'      # robots.txt could not be read: read nothing from this site this run
        log.append('%s: %s, %.0f s between pages' % (base, self.state if self.state != 'rules' else 'robots.txt read', self.gap))


def _site(url):
    scheme, host, port = _host(url)
    if not host or _ours(host): return None
    base = '%s://%s%s' % (scheme, host, port)
    with _big:
        s = _sites.get(base)
        if s is None:
            s = _sites[base] = _Site(base)
    return s


def allowed(url):
    """False when the site's robots.txt says no to this page (or could not be read this run)."""
    s = _site(url)
    if s is None: return True
    if s.state == 'closed': return False
    if s.state != 'rules': return True
    p = urllib.parse.urlsplit(url)
    path = (p.path or '/') + ('?' + p.query if p.query else '')
    return may_read(s.groups, path)


class slot:
    """with slot(url): ... -- waits for this site's turn, then holds it while the page is read."""
    def __init__(self, url): self.s = _site(url)
    def __enter__(self):
        if self.s is None: return self
        self.s.lock.acquire()
        wait = self.s.next_at - time.monotonic()
        if wait > 0: time.sleep(wait)
        return self
    def __exit__(self, *a):
        if self.s is None: return False
        self.s.next_at = time.monotonic() + self.s.gap
        self.s.lock.release()
        return False


def gap(url):
    s = _site(url)
    return s.gap if s else 0.0


def spread(urls):
    """The same pages, mixed so that pages from one site are spaced out (busiest site first)."""
    by = collections.OrderedDict()
    for u in urls: by.setdefault(_host(u)[1], []).append(u)
    lists = sorted(by.values(), key=len, reverse=True)
    out = []
    for i in range(max([len(l) for l in lists] or [0])):
        for l in lists:
            if i < len(l): out.append(l[i])
    return out


if __name__ == '__main__':
    import sys
    for u in sys.argv[1:]:
        print(u, 'allowed' if allowed(u) else 'NOT allowed (robots.txt)', '| %.0f s between pages' % gap(u))
    print('\n'.join(log))
