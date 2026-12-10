#!/usr/bin/env python3
"""UKWR build marker (30 Nov 2026, owner's answers D1-D6). Keeps status/building.json on the "status" branch of this public
repo while a Claude build is running, so a second build never starts on top of it (the 30 Nov clashes: #86/#87 both v806,
and a task's v807 against a chat's v807). The admin Checks tab reads the same file and shows "Claude is building this".

Every Claude build uses it: the scheduled tasks AND chat builds (D2). Run from a clone of this repo's main:
  python3 tools/ukwr-building.py start --by WHO --build vNNN [--job JOB] [--mark MARK] [--issue N] [--branch B]
        Put the marker on. WHO is short and plain: "chat", "build from finding task", "after publish task" ...
        --issue = the ukwr-checks alert issue the build is for (the Checks tab swaps that row for "Claude is building this").
        Exit 0 = marker on, go ahead. Exit 2 = another build has a fresh marker (its line is printed). Exit 1 = not saved.
  python3 tools/ukwr-building.py wait  (same options as start)
        D3: look every 5 minutes for up to 45 minutes, then put the marker on (exit 0). Still busy after 45 minutes: exit 2;
        leave a note on the finding and stop (the backup wake in the loose ends sweep wakes it again later).
  python3 tools/ukwr-building.py done [--build vNNN]
        Take the marker off: straight after the preview pull request opens, or when the build gives up. With --build, only
        a marker for that build is taken off. Exit 0 = off (or there was none).
  python3 tools/ukwr-building.py check
        Print the marker. Exit 0 = none, 2 = fresh marker, 3 = stale marker (D4: older than 3 hours; start takes it over).
  python3 tools/ukwr-building.py next
        Print the next free build number (the rule is next_build(), also used by the site's after-publish action): one more
        than the highest of main's ukwr-build.json, every vNNN in every open site pull request title, the build each open
        branch carries, and a fresh marker. Needs read access to the site repo.
Needs a token in GH_TOKEN or GITHUB_TOKEN (push access to this repo), or a logged-in gh. One file only; never touches main.
Only one marker can be put on at a time: GitHub refuses to create the file when it is already there."""
import sys, os, json, base64, datetime, subprocess, time, re, urllib.request, urllib.error

REPO = 'ukworkrights/ukwr-checks'
SITE = 'ukworkrights/ukworkrights-site'
PATH = 'status/building.json'
STALE_HOURS = 3          # D4
WAIT_MINUTES = 45        # D3
LOOK_EVERY = 300         # D3: every 5 minutes

def token():
    t = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    if t: return t
    try: return subprocess.run(['gh', 'auth', 'token'], capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception: return ''

def api(method, path, data=None, repo=REPO):
    """GitHub REST call. Returns (status, json or None). Tests replace this function."""
    # 10 Dec 2026 (single source plan step 4): through the one GitHub helper, tools/ukwr_gh.py. A refused (401, 403) or failed
    # (0) call on the status branch's files still falls back to git, as before.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_gh
    st, j = ukwr_gh.call(method, path, data, repo=repo, token=token())
    if st in (401, 403, 0) and repo == REPO and path.startswith('/contents/'): return git_contents(method, path, data)
    return st, j

def git_contents(method, path, data=None):
    """30 Nov 2026: cloud sessions (chats and scheduled tasks) are refused the contents API (403), so the marker fell back to
    nothing. Same answers as the API, done with a shallow clone of the status branch: GET 200/404, PUT 201 (422 when the
    file is there and no sha was given, 409 when the push is refused), DELETE 200 (409 when refused)."""
    import tempfile, shutil
    rel = path.split('?')[0].replace('/contents/', '', 1)
    d = tempfile.mkdtemp(prefix='ukwr-marker-')
    try:
        r = subprocess.run(['git', 'clone', '-q', '--depth', '1', '--branch', 'status', '--single-branch',
                            'https://github.com/%s.git' % REPO, d], capture_output=True, text=True, timeout=180)
        if r.returncode: return 0, None
        f = os.path.join(d, rel)
        # the API's "sha" for a file is its git blob id, so compare blob ids (a read through the API then a write through git works)
        head = subprocess.run(['git', '-C', d, 'rev-parse', 'HEAD:' + rel], capture_output=True, text=True).stdout.strip() if os.path.exists(f) else ''
        if method == 'GET':
            if not os.path.exists(f): return 404, None
            return 200, {'content': base64.b64encode(open(f, 'rb').read()).decode(), 'sha': head}
        g = ['git', '-C', d, '-c', 'user.name=UKWR', '-c', 'user.email=ukworkrights@gmail.com']
        if method == 'PUT':
            if os.path.exists(f) and not data.get('sha'): return 422, None
            if data.get('sha') and data['sha'] != head: return 409, None
            os.makedirs(os.path.dirname(f), exist_ok=True)
            open(f, 'wb').write(base64.b64decode(data['content']))
            subprocess.run(g + ['add', rel], check=True, capture_output=True, timeout=30)
        elif method == 'DELETE':
            if not os.path.exists(f): return 404, None
            if data.get('sha') and data['sha'] != head: return 409, None
            subprocess.run(g + ['rm', '-q', rel], check=True, capture_output=True, timeout=30)
        else: return 400, None
        subprocess.run(g + ['commit', '-q', '-m', data.get('message', 'build marker')], check=True, capture_output=True, timeout=30)
        r = subprocess.run(g + ['push', '-q', 'origin', 'HEAD:status'], capture_output=True, text=True, timeout=180)
        return (201 if method == 'PUT' else 200) if r.returncode == 0 else 409, {}
    except Exception:
        return 0, None
    finally:
        shutil.rmtree(d, ignore_errors=True)

def now(): return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
def iso(d): return d.isoformat().replace('+00:00', 'Z')
def parse(s): return datetime.datetime.fromisoformat(str(s).replace('Z', '+00:00'))

def read():
    """(marker or None, sha or None). Raises on anything but found / not found."""
    st, j = api('GET', '/contents/%s?ref=status' % PATH)
    if st == 404: return None, None
    if st != 200 or not j: raise RuntimeError('could not read the marker (%s)' % st)
    return json.loads(base64.b64decode(j['content']).decode('utf-8')), j['sha']

def age_hours(m):
    try: return (now() - parse(m['started'])).total_seconds() / 3600
    except Exception: return STALE_HOURS + 1      # a marker we can't read the time of counts as stale
def stale(m): return age_hours(m) >= STALE_HOURS
def line(m):
    return '%s by %s, started %s (%.1f hours ago)%s' % (m.get('build', '?'), m.get('by', '?'), m.get('started', '?'), age_hours(m),
                                                       ' STALE' if stale(m) else '')

def opts(argv):
    o = {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a.startswith('--') and i + 1 < len(argv): o[a[2:]] = argv[i + 1]; i += 2
        else: raise SystemExit('unknown argument: ' + a)
    return o

def put(m, sha, msg):
    data = {'message': msg, 'branch': 'status', 'content': base64.b64encode(json.dumps(m, indent=1).encode()).decode()}
    if sha: data['sha'] = sha
    return api('PUT', '/contents/' + PATH, data)

def start(o):
    if not o.get('by') or not re.fullmatch(r'v\d{3,4}', o.get('build', '')):
        print('start needs --by WHO and --build vNNN'); return 1
    m = {'by': o['by'][:60], 'build': o['build'], 'started': iso(now())}
    for k in ('job', 'mark', 'branch'):
        if o.get(k): m[k] = o[k][:80]
    if o.get('issue'):
        try: m['issue'] = int(str(o['issue']).lstrip('#'))
        except ValueError: print('--issue must be a number'); return 1
    try: old, sha = read()
    except RuntimeError as e: print('marker not saved:', e); return 1
    if old and not stale(old):
        print('BUSY: another build is running: ' + line(old)); return 2
    if old: m['took_over'] = line(old)
    st, j = put(m, sha if old else None, 'build marker on: %s by %s' % (m['build'], m['by']))
    if st in (200, 201):
        print('marker on: %s by %s%s' % (m['build'], m['by'], ' (took over a stale marker)' if old else '')); return 0
    if st in (409, 422):      # someone else put one on (or changed it) a moment ago
        try: new, _ = read()
        except RuntimeError: new = None
        print('BUSY: another build put its marker on first' + (': ' + line(new) if new else '')); return 2
    print('marker not saved (%s)' % st); return 1

def wait(o, sleep=time.sleep):
    tries = WAIT_MINUTES * 60 // LOOK_EVERY + 1
    for n in range(tries):
        r = start(o)
        if r != 2: return r
        if n < tries - 1: sleep(LOOK_EVERY)
    print('still busy after %d minutes: leave a note on the finding and stop (the backup wake tries again later)' % WAIT_MINUTES)
    return 2

def done(o):
    for _ in range(3):
        try: old, sha = read()
        except RuntimeError as e: print('marker not taken off:', e); return 1
        if not old: print('no marker on'); return 0
        if o.get('build') and old.get('build') != o['build']:
            print('marker is for another build, left on: ' + line(old)); return 0
        st, _ = api('DELETE', '/contents/' + PATH, {'message': 'build marker off: %s' % old.get('build'), 'branch': 'status', 'sha': sha})
        if st in (200, 204): print('marker off: ' + old.get('build', '?')); return 0
        if st not in (409, 422): break
    print('marker not taken off (%s)' % st); return 1

def check(o):
    try: m, _ = read()
    except RuntimeError as e: print(e); return 1
    if not m: print('no build running'); return 0
    print(('stale marker: ' if stale(m) else 'build running: ') + line(m))
    return 3 if stale(m) else 2

def next_build(main_build, prs, marker=None, taken=()):
    """THE rule for the next free build number (single source plan step 10, 10 Dec 2026; the site's after-publish action calls
    it too, with the data it reads itself, instead of keeping its own copy). One more than the highest of: main's build,
    EVERY vNNN in every open site pull request title (the stack PR #310 was titled "v944 + v946 + v947"), the build each
    open branch carries (its ukwr-build.json), a fresh build marker, and numbers the caller has already given out this run.
    prs: [{'title': ..., 'branch_build': 'vNNN' or ''}]. A HELD preview counts too: it still holds its number (step 10;
    before, this command left held previews out and the after-publish action counted them)."""
    num = lambda x: int(re.sub(r'\D', '', str(x or '')) or 0)
    nums = [num(main_build)] + [num(t) for t in taken]
    for p in prs or []:
        nums += [int(x) for x in re.findall(r'\bv(\d{3,4})\b', p.get('title') or '')]
        nums.append(num(p.get('branch_build')))
    if marker and not stale(marker): nums.append(num(marker.get('build', 'v0')))
    return 'v%d' % (max(nums) + 1)


def nxt(o):
    st, j = api('GET', '/contents/ukwr-build.json?ref=main', repo=SITE)
    if st != 200 or not j: print('could not read main\'s ukwr-build.json (%s)' % st); return 1
    main_build = json.loads(base64.b64decode(j['content']))['build']
    st, prs = api('GET', '/pulls?state=open&per_page=100', repo=SITE)
    if st != 200: print('could not list open pull requests (%s)' % st); return 1
    rows = []
    for p in prs or []:
        bb = ''
        sha = (p.get('head') or {}).get('sha')
        if sha:   # the build the branch itself carries, in case the title was not renamed
            st2, j2 = api('GET', '/contents/ukwr-build.json?ref=' + sha, repo=SITE)
            try:
                if st2 == 200 and j2: bb = json.loads(base64.b64decode(j2['content']))['build']
            except Exception: pass
        rows.append({'title': p.get('title') or '', 'branch_build': bb})
    try: m, _ = read()
    except RuntimeError: m = None
    print(next_build(main_build, rows, m)); return 0

def main(argv):
    if len(argv) < 2 or argv[1] not in ('start', 'wait', 'done', 'check', 'next'): print(__doc__); return 1
    o = opts(argv[2:])
    return {'start': start, 'wait': wait, 'done': done, 'check': check, 'next': nxt}[argv[1]](o)

if __name__ == '__main__':
    sys.exit(main(sys.argv))
