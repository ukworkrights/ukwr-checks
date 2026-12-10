#!/usr/bin/env python3
"""Test for the home launcher (10 Dec 2026). No internet: a local server stands in for GitHub; a temporary folder for the PC.
Proves: a new copy that passes its self-test replaces the old one (old kept as .previous); one that fails is never used;
a run-now request runs once, an old or repeated one does not; with no request, poll does nothing."""
import os, sys, json, shutil, tempfile, datetime, threading, subprocess, http.server

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {}
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        b = FILES.get(self.path.split('?')[0])
        if b is None: self.send_response(404); self.end_headers(); return
        self.send_response(200); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass
srv = http.server.HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
home = tempfile.mkdtemp(); hr = os.path.join(home, '.ukwr-home-reader'); os.makedirs(hr)
env = dict(os.environ, HOME=home, USERPROFILE=home, UKWR_LAUNCH_RAW='http://127.0.0.1:%d/' % srv.server_port)
launcher = open(os.path.join(HERE, 'ukwr-home-launcher.py'), 'rb').read()
FILES['/main/tools/ukwr-home-launcher.py'] = launcher
shutil.copy(os.path.join(HERE, 'ukwr-home-launcher.py'), hr)
pad = b'\n' + b'#' * 600 + b'\n'
good = b"import sys\nif '--selftest' in sys.argv: print('ok'); sys.exit(0)\nopen('ran.txt','a').write('v2\\n')\n" + pad
bad = b"import sys\nsys.exit(3)\n" + pad
old = b"import sys\nif '--selftest' in sys.argv: sys.exit(0)\nopen('ran.txt','a').write('v1\\n')\n" + pad
open(os.path.join(hr, 'ukwr-home-reader.py'), 'wb').write(old)
fails = []
def check(what, ok):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok: fails.append(what)
def run(*a): return subprocess.run([sys.executable, os.path.join(hr, 'ukwr-home-launcher.py')] + list(a), env=env, capture_output=True, timeout=120)
def ran(): p = os.path.join(hr, 'ran.txt'); return open(p).read().split() if os.path.exists(p) else []

FILES['/main/tools/ukwr-home-reader.py'] = bad
run('nightly')
check('a copy that fails its self-test is never used (old copy runs)', ran() == ['v1'])
FILES['/main/tools/ukwr-home-reader.py'] = good
run('nightly')
check('a copy that passes replaces the old one and runs', ran() == ['v1', 'v2'])
check('the old copy is kept as .previous', open(os.path.join(hr, 'ukwr-home-reader.py.previous'), 'rb').read() == old)
run('poll')
check('poll with no request runs nothing', ran() == ['v1', 'v2'])
now = datetime.datetime.now(datetime.timezone.utc)
FILES['/home-control/control/run-now.json'] = json.dumps({'id': 'r1', 'at': now.isoformat(), 'by': 'test'}).encode()
run('poll'); run('poll')
check('a run-now request runs once, not twice', ran() == ['v1', 'v2', 'v2'])
FILES['/main/tools/ukwr-home-reader.py'] = b"import sys\nif '--selftest' in sys.argv: sys.exit(0)\nopen('ran.txt','a').write('v3\\n')\nsys.exit(1)\n" + pad
FILES['/home-control/control/run-now.json'] = json.dumps({'id': 'r3', 'at': now.isoformat()}).encode()
run('poll'); run('poll')
check('a request whose run failed is tried again at the next look', ran() == ['v1', 'v2', 'v2', 'v3', 'v3'])
FILES['/main/tools/ukwr-home-reader.py'] = good
open(os.path.join(hr, 'launcher.lock'), 'w').close()
FILES['/home-control/control/run-now.json'] = json.dumps({'id': 'r4', 'at': now.isoformat()}).encode()
run('poll')
check('while another run holds the lock, nothing runs', ran() == ['v1', 'v2', 'v2', 'v3', 'v3'])
os.remove(os.path.join(hr, 'launcher.lock'))
FILES['/main/tools/ukwr-home-launcher.py'] = b'broken' + pad
run('nightly')
check('the launcher never replaces itself', open(os.path.join(hr, 'ukwr-home-launcher.py'), 'rb').read() == launcher)
FILES['/home-control/control/run-now.json'] = json.dumps({'id': 'r2', 'at': (now - datetime.timedelta(days=2)).isoformat()}).encode()
run('poll')
check('a request over a day old is ignored', ran() == ['v1', 'v2', 'v2', 'v3', 'v3', 'v2'])
check('the launcher passes its own self-test', run('--selftest').returncode == 0)
srv.shutdown(); shutil.rmtree(home)
print('home launcher test:', 'PASSED' if not fails else 'FAILED (%d)' % len(fails))
sys.exit(1 if fails else 0)
