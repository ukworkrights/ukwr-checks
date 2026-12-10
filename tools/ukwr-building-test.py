#!/usr/bin/env python3
"""Test for tools/ukwr-building.py (30 Nov 2026). No network: GitHub is replaced by a small fake that behaves like the
contents API (create without sha refused when the file exists, sha must match). Run: python3 tools/ukwr-building-test.py"""
import importlib.util, json, base64, os, sys, io, contextlib, datetime

spec = importlib.util.spec_from_file_location('b', os.path.join(os.path.dirname(__file__), 'ukwr-building.py'))
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)

class Fake:
    def __init__(self): self.file = None; self.n = 0; self.site_build = 'v809'; self.prs = []
    def __call__(self, method, path, data=None, repo=b.REPO):
        if repo == b.SITE:
            if path.startswith('/contents/ukwr-build.json'):
                return 200, {'content': base64.b64encode(json.dumps({'build': self.site_build}).encode()).decode()}
            if path.startswith('/pulls'): return 200, self.prs
        if method == 'GET':
            if not self.file: return 404, None
            return 200, {'content': base64.b64encode(self.file[0].encode()).decode(), 'sha': self.file[1]}
        if method == 'PUT':
            if self.file and data.get('sha') != self.file[1]: return 409, None
            if not self.file and data.get('sha'): return 422, None
            if self.file is None and 'sha' not in data and getattr(self, 'race', False):
                self.race = False; self.file = (json.dumps({'by': 'other', 'build': 'v900', 'started': b.iso(b.now())}), 'x'); return 422, None
            self.n += 1; self.file = (base64.b64decode(data['content']).decode(), 's%d' % self.n); return (201 if 'sha' not in data else 200), {}
        if method == 'DELETE':
            if not self.file or data.get('sha') != self.file[1]: return 409, None
            self.file = None; return 200, {}
        return 500, None

ok = fail = 0
def t(name, cond):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print('FAIL', name)
def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out): r = b.main(['x'] + list(args))
    return r, out.getvalue()

f = Fake(); b.api = f
r, o = run('check'); t('no marker: check 0', r == 0)
r, o = run('start', '--by', 'chat', '--build', 'v810', '--issue', '#12', '--job', 'page-watch'); t('start 0', r == 0)
m = json.loads(f.file[0]); t('marker fields', m['by'] == 'chat' and m['build'] == 'v810' and m['issue'] == 12 and m['job'] == 'page-watch' and m['started'].endswith('Z'))
r, o = run('start', '--by', 'build from finding task', '--build', 'v811'); t('second start busy 2', r == 2 and 'v810 by chat' in o)
t('marker unchanged', json.loads(f.file[0])['build'] == 'v810')
r, o = run('check'); t('check fresh 2', r == 2)
r, o = run('next'); t('next counts the marker', o.strip() == 'v811')
f.prs = [{'title': 'v812: something'}, {'title': 'HELD: do not merge - v743: parking'}]
r, o = run('next'); t('next counts open PRs, not held', o.strip() == 'v813')
f.prs = [{'title': 'HELD: v815 draft, not finished'}]
r, o = run('next'); t('next counts a HELD preview too: it still holds its number (step 10, 10 Dec 2026)', o.strip() == 'v816')
nb = b.next_build
t('next_build: main, titles, branch builds, numbers given out this run', nb('v952', [{'title': 'v953 + v955: x', 'branch_build': 'v954'}], None, ['v956']) == 'v957')
t('next_build: a stale marker is ignored, a fresh one counts',
  nb('v952', [], {'build': 'v990', 'started': b.iso(b.now() - datetime.timedelta(hours=4))}) == 'v953'
  and nb('v952', [], {'build': 'v990', 'started': b.iso(b.now())}) == 'v991')
f.prs = [{'title': 'v944 + v946 + v947: waiting changes (15)'}]
r, o = run('next'); t('next reads every number in a title (stack PR #310, 10 Dec 2026)', o.strip() == 'v948')
f.prs = [{'title': 'waiting changes (2)', 'head': {'sha': 'abc'}}]; keep = f.site_build
real = f.__call__
def headed(method, path, data=None, repo=b.REPO):
    if repo == b.SITE and path.startswith('/contents/ukwr-build.json?ref=abc'):
        return 200, {'content': base64.b64encode(json.dumps({'build': 'v950'}).encode()).decode()}
    return real(method, path, data, repo)
b.api = headed
r, o = run('next'); t('next reads the build an open branch carries', o.strip() == 'v951')
b.api = f
f.prs = []
r, o = run('done', '--build', 'v999'); t('done other build leaves it', r == 0 and f.file is not None)
r, o = run('done', '--build', 'v810'); t('done 0 and off', r == 0 and f.file is None)
r, o = run('done'); t('done with none 0', r == 0 and 'no marker' in o)
# stale (D4: 3 hours)
old = b.iso(b.now() - datetime.timedelta(hours=3, minutes=1))
f.file = (json.dumps({'by': 'chat', 'build': 'v810', 'started': old}), 'old')
r, o = run('check'); t('stale check 3', r == 3)
r, o = run('next'); t('next ignores stale marker', o.strip() == 'v810')
r, o = run('start', '--by', 'task', '--build', 'v810'); t('stale taken over', r == 0 and 'took over' in o and json.loads(f.file[0]).get('took_over'))
f.file = (json.dumps({'by': 'chat', 'build': 'v810', 'started': b.iso(b.now() - datetime.timedelta(hours=2, minutes=59))}), 'y')
r, o = run('start', '--by', 'task', '--build', 'v811'); t('2h59 still busy', r == 2)
# race: someone creates between our read and our create
f.file = None; f.race = True
r, o = run('start', '--by', 'task', '--build', 'v811'); t('race refused busy', r == 2 and 'v900' in o)
# wait (D3): busy then free after 2 looks
f.file = (json.dumps({'by': 'chat', 'build': 'v810', 'started': b.iso(b.now())}), 'z'); looks = []
def sl(s):
    looks.append(s)
    if len(looks) == 2: f.file = None
out = io.StringIO()
with contextlib.redirect_stdout(out): r = b.wait({'by': 'task', 'build': 'v811'}, sleep=sl)
t('wait took it after 2 looks of 5 min', r == 0 and looks == [300, 300])
f.file = (json.dumps({'by': 'chat', 'build': 'v810', 'started': b.iso(b.now())}), 'z'); looks = []
with contextlib.redirect_stdout(io.StringIO()): r = b.wait({'by': 'task', 'build': 'v811'}, sleep=lambda s: looks.append(s))
t('wait gives up after 45 min', r == 2 and sum(looks) == 45 * 60)
r, o = run('start', '--by', 'chat', '--build', '810'); t('bad build refused', r == 1)
print('ukwr-building test: %d passed, %d failed' % (ok, fail))
sys.exit(1 if fail else 0)
