#!/usr/bin/env python3
"""UKWR home launcher v1 (10 Dec 2026, the owner: "maybe you can add some remote controls ... so you can make changes").

The small, fixed starter that Windows Task Scheduler runs on the owner's PC. It lets every change to the home jobs be made on
GitHub, with nobody at the PC:
  1. UPDATE: it downloads the newest tools/ukwr-home-reader.py from the main branch of the public repo
     ukworkrights/ukwr-checks. main only changes through merges; a change to the home reader or this launcher is on the
     auto-merge protected list, so it always waits for the owner's own Merge. A new copy is used only after it passes its
     self-test (python FILE --selftest); otherwise the last copy that worked is kept. The copy before it is kept as .previous.
     THIS LAUNCHER NEVER REPLACES ITSELF (independent review, 10 Dec 2026): a broken launcher could never fetch its own fix.
     A new launcher is installed only by running the kit's setup again.
  2. RUN: "nightly" (02:30) always runs the home reader. "poll" (every 15 minutes) runs it only when a new run-now request is
     on the home-control branch (control/run-now.json: {"id": "...", "at": "<ISO time>", "by": "..."}), at most a day old,
     each request once. A request can only start a run; it can never carry code.
Logs to home-reader.log in %USERPROFILE%\\.ukwr-home-reader, next to the key. Standard library only.
"""
import os, sys, json, time, shutil, hashlib, datetime, subprocess, urllib.request

VERSION = 'home-launcher v1.1 (10 Dec 2026, after the independent review)'
RAW = os.environ.get('UKWR_LAUNCH_RAW', 'https://raw.githubusercontent.com/ukworkrights/ukwr-checks/')   # changed only by the test
FILES = ('ukwr-home-reader.py',)   # never this launcher (see above)
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
HOME = os.path.join(os.path.expanduser('~'), '.ukwr-home-reader')
os.makedirs(HOME, exist_ok=True)
LOG = os.path.join(HOME, 'home-reader.log')
PY = sys.executable


def say(*a):
    line = '%s [launcher] %s' % (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), ' '.join(str(x) for x in a))
    try:
        with open(LOG, 'a', encoding='utf-8') as f: f.write(line + '\n')
    except OSError: pass
    try: print(line)
    except Exception: pass


def get(url):
    try:
        rq = urllib.request.Request(url + ('&' if '?' in url else '?') + 'r=%d' % time.time(), headers={'User-Agent': UA})
        with urllib.request.urlopen(rq, timeout=60) as r: return r.read()
    except Exception as e:
        say('could not download', url, '-', e); return None


def update():
    """Take the newest copy of each file from main, but only if it passes its self-test."""
    for name in FILES:
        new = get(RAW + 'main/tools/' + name)
        if not new or len(new) < 500: continue
        here = os.path.join(HOME, name)
        old = open(here, 'rb').read() if os.path.exists(here) else b''
        if hashlib.sha256(new).digest() == hashlib.sha256(old).digest(): continue
        cand = here + '.new'
        with open(cand, 'wb') as f: f.write(new)
        try:
            ok = subprocess.run([PY, cand, '--selftest'], capture_output=True, timeout=120, cwd=HOME).returncode == 0
        except Exception as e:
            ok = False; say('self-test could not run:', e)
        if not ok:
            say('NOT updated', name, '(the new copy failed its self-test; keeping the copy that worked)')
            os.remove(cand); continue
        try:
            if old: shutil.copyfile(here, here + '.previous')
            os.replace(cand, here)
            say('updated', name, 'to the newest copy on GitHub (%s)' % hashlib.sha256(new).hexdigest()[:12])
        except OSError as e:   # e.g. antivirus holding the file for a moment: keep the copy that worked and carry on
            say('could not swap in the new', name, '-', e, '- keeping the copy that worked')
            try: os.remove(cand)
            except OSError: pass


def wanted():
    """The id of a new run-now request under a day old, or ''. The id is remembered only after the run succeeds."""
    b = get(RAW + 'home-control/control/run-now.json')
    if not b: return ''
    try: req = json.loads(b.decode('utf-8'))
    except ValueError: say('run-now request is not readable JSON: ignored'); return ''
    rid = str(req.get('id') or '')
    if not rid or rid == seen(): return ''
    try:
        at = datetime.datetime.fromisoformat(str(req.get('at')))
        if at.tzinfo is None: at = at.replace(tzinfo=datetime.timezone.utc)
        if (datetime.datetime.now(datetime.timezone.utc) - at).total_seconds() > 86400:
            say('run-now request', rid, 'is over a day old: ignored'); remember(rid); return ''
    except Exception as e:
        say('run-now request', rid, 'has no readable time (%s): ignored' % e); remember(rid); return ''
    say('run-now request', rid, 'from', req.get('by', '?'))
    return rid


SEEN = os.path.join(HOME, 'last-run-now.txt')
def seen():
    try: return open(SEEN, encoding='utf-8').read().strip()
    except OSError: return ''
def remember(rid):
    with open(SEEN, 'w', encoding='utf-8') as f: f.write(rid)


class Lock:
    """One launcher at a time (the nightly task and the 15-minute task are separate tasks). A lock over 3 hours old is stale."""
    path = os.path.join(HOME, 'launcher.lock')
    def __enter__(self):
        try:
            if time.time() - os.path.getmtime(self.path) > 3 * 3600: os.remove(self.path)
        except OSError: pass
        try: self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError: self.fd = None
        return self.fd is not None
    def __exit__(self, *a):
        if self.fd is not None:
            os.close(self.fd)
            try: os.remove(self.path)
            except OSError: pass


def main():
    if '--selftest' in sys.argv:
        print(VERSION, 'ok'); return 0
    mode = 'poll' if 'poll' in sys.argv else 'nightly'
    rid = wanted() if mode == 'poll' else ''
    if mode == 'poll' and not rid: return 0
    with Lock() as got:
        if not got: say('another run is going: this one stops'); return 0
        say(VERSION, '-', mode)
        update()
        reader = os.path.join(HOME, 'ukwr-home-reader.py')
        if not os.path.exists(reader): say('no home reader script at', reader); return 1
        code = subprocess.run([PY, reader], cwd=HOME).returncode
        if rid and code == 0: remember(rid)   # a failed run is tried again at the next 15-minute look (while under a day old)
        return code


if __name__ == '__main__':
    try: sys.exit(main())
    except Exception as e:
        say('STOPPED:', repr(e)); sys.exit(1)
