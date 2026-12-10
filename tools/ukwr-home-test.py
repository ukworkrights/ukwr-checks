#!/usr/bin/env python3
"""Test for the home reads (10 Dec 2026). No internet: a small local server stands in for the home-reads branch.
Proves: a fresh, intact copy is used; a stale copy, a copy with the wrong checksum, a page not in the index and a missing
index are not; the home reader reads robots.txt exactly as ukwr_polite does; and the home reader only picks pages that were
turned away (202, 403, 000), never robots-blocked ones."""
import os, sys, json, time, hashlib, datetime, threading, http.server, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = FILES.get(self.path.split('?')[0])
        if b is None: self.send_response(404); self.end_headers(); return
        self.send_response(200); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass


srv = http.server.HTTPServer(('127.0.0.1', 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ['UKWR_HOME_RAW'] = 'http://127.0.0.1:%d/' % srv.server_port
sys.path.insert(0, HERE)
import ukwr_polite as polite

fails = []
def check(what, ok):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok: fails.append(what)

now = datetime.datetime.now(datetime.timezone.utc)
page = b'<html><body>Official words</body></html>' * 20
def entry(f, body, hours_ago, sha=None):
    return {'file': f, 'code': '200', 'at': (now - datetime.timedelta(hours=hours_ago)).isoformat(), 'bytes': len(body),
            'sha256': sha or hashlib.sha256(body).hexdigest()}
FILES['/pages/a.bin'] = page; FILES['/pages/b.bin'] = page; FILES['/pages/c.bin'] = page
FILES['/index.json'] = json.dumps({'pages': {
    'https://www.mygov.scot/fresh': entry('pages/a.bin', page, 3),
    'https://www.mygov.scot/stale': entry('pages/b.bin', page, 60),
    'https://www.mygov.scot/badsum': entry('pages/c.bin', page, 3, sha='0' * 64),
}}).encode()

check('fresh copy is used', polite.home_copy('https://www.mygov.scot/fresh') == page)
check('copy over 48 hours old is not used', polite.home_copy('https://www.mygov.scot/stale') is None)
check('copy with the wrong checksum is not used', polite.home_copy('https://www.mygov.scot/badsum') is None)
check('page not in the index is not used', polite.home_copy('https://www.mygov.scot/other') is None)
check('home_used lists only the page used', polite.home_used == ['https://www.mygov.scot/fresh'])
polite._home['index'] = None; FILES.pop('/index.json')
check('no index (branch missing) means no copy, no error', polite.home_copy('https://www.mygov.scot/fresh') is None)

spec = importlib.util.spec_from_file_location('hr', os.path.join(HERE, 'ukwr-home-reader.py'))
hr = importlib.util.module_from_spec(spec); spec.loader.exec_module(hr)
samples = ["User-agent: *\nDisallow: /*.pdf\nDisallow: /search/\nCrawl-delay: 10\n",
           "User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nAllow: /a/b\nDisallow: /a\n",
           "User-agent: UKWorkRightsChecker\nDisallow: /private\n\nUser-agent: *\nDisallow: /\n"]
paths = ['/', '/x.pdf', '/search/q', '/a', '/a/b', '/a/bc', '/private/x', '/articles/y']
same = all(hr.may_read(hr.parse(t), p) == polite.may_read(polite.parse(t), p) for t in samples for p in paths)
check('home reader reads robots.txt exactly as ukwr_polite does', same)
check('NI-style robots.txt blocks PDFs for the home reader', not hr.may_read(hr.parse(samples[0]), '/sites/default/files/x.pdf'))

FILES['/page-watch/report-latest.json'] = json.dumps({'unread': [
    {'url': 'https://www.mygov.scot/p1', 'status': '202'}, {'url': 'https://www.spso.org.uk/p2', 'status': '403'},
    {'url': 'https://www.nidirect.gov.uk/f.pdf', 'status': 'robots'}, {'url': 'https://www.gov.uk/x', 'status': 'empty'}]}).encode()
FILES['/quote-check/report-latest.json'] = json.dumps({'unread': [
    {'url': 'https://www.gov.scot/p3', 'why': 'HTTP 202'}, {'url': 'https://www.mygov.scot/p1', 'why': 'HTTP 202'},
    {'url': 'https://www.economy-ni.gov.uk/f.pdf', 'why': 'HTTP robots'}]}).encode()
hr.RAW = os.environ['UKWR_HOME_RAW']
picked = [u for u, _ in hr.blocked_list()]
check('home reader picks turned-away pages once each, and robots ones for its own robots.txt check (never empty/error)',
      picked == ['https://www.mygov.scot/p1', 'https://www.spso.org.uk/p2', 'https://www.nidirect.gov.uk/f.pdf', 'https://www.gov.scot/p3', 'https://www.economy-ni.gov.uk/f.pdf'])

FILES['/index.json'] = json.dumps({'pages': {'https://www.mygov.scot/future': entry('pages/a.bin', page, -5)}}).encode()
polite._home['index'] = None
check('copy dated in the future (wrong clock) is not used', polite.home_copy('https://www.mygov.scot/future') is None)
check('a robot-check page sent as 200 is spotted', bool(hr.CHALLENGE.search(b'<title>Just a moment...</title>')))
check('a normal official page is not mistaken for a robot check', not hr.CHALLENGE.search(page))
FILES['/page-watch/report-latest.json'] = json.dumps({'unread': [
    {'url': 'https://www.sssc.uk.com/p', 'status': '403'}, {'url': 'https://www.caa.co.uk/p', 'status': '202'},
    {'url': 'https://www.mygov.scot/p9', 'status': '202'}]}).encode()
FILES['/quote-check/report-latest.json'] = b'{"unread": []}'
check('permission-only sites (SSSC, CAA) are never read or saved', [u for u, _ in hr.blocked_list()] == ['https://www.mygov.scot/p9'])
s2 = polite._Site.__new__(polite._Site); s2.state = 'closed'
polite._sites['https://closed.example'] = s2
check('closed() is true only for a site whose robots.txt GitHub could not read',
      polite.closed('https://closed.example/x') and not polite.closed('https://ukworkrights.co.uk/x'))
srv.shutdown()
print('home reads test:', 'PASSED' if not fails else 'FAILED (%d)' % len(fails))
sys.exit(1 if fails else 0)
