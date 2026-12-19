#!/usr/bin/env python3
"""UKWR auto-merge: the GitHub half (v902, 6 Dec 2026, the owner's picks of 6 Dec 2026 12:15 and 12:58).

ONE copy (single source plan step 8, 10 Dec 2026). This file lives only in ukworkrights/ukwr-checks. The site repo's
workflow checks out this public repo's main and runs this file inside the site's own checkout (the working folder), so
GITHUB_REPOSITORY says which repo it works on. THE rules (protected files, HELD, URGENT, Undo, the 18:00 publish, the
gates) are in tools/ukwr-auto-merge-rules.json beside this file; the Netlify watcher reads the site's copy of that file.
Before step 8 the same rules were typed in 3 places (this file in each repo and the watcher) and had already drifted.

It is run only by .github/workflows/ukwr-auto-merge.yml (in either repo), which the Netlify watcher starts (netlify/lib/ukwr-auto-merge.js) when the owner's
auto-merge switch is on, no check is failed or late, and a pull request's gate is green; since v911 GitHub also starts it itself
in the site repo when Netlify reports a publish gate as passed (mode sweep, below). This job checks everything again
from GitHub's own answers before it merges; if any rule fails it stops, merges nothing and the run ends red (the Checks tab
then shows "Auto-merge did not merge #N").

  --mode merge --pr N --sha SHA
      Merges pull request N only if ALL of these hold:
        open, not a draft, into main, from a branch of this repo, opened by the owner's account, not HELD;
        its newest commit is still SHA (nothing was pushed after the watcher looked);
        its gate is green on that commit: the site repo = Netlify's deploy preview status (the publish gate);
        the checks repo = the "smoke" check;
        it does not touch netlify.toml, the gate, or the auto-merge files (those always wait for the owner);
        GitHub says it can be merged (no conflict).
      Site repo: then starts the after-publish action for that pull request (a merge made by an action does not start it).
  --mode undo --pr N
      Takes a merged pull request back (the owner's Undo on the admin Checks tab; the watcher switches auto-merge off first).
      Site repo: a new build (the next number) whose only change is the reverse of pull request N, opened as a pull request,
      merged once its gate is green, then the after-publish action. Checks repo: the reverse commit goes straight onto main.
  --mode sweep        (v911, 6 Dec 2026, the owner: "can we try and do it properly then?")
      Run when GitHub itself starts the job, the moment Netlify reports a deploy preview's publish gate as passed. It first asks
      the site (STATE_URL) whether the owner's switch is on and whether any check is failed or late. Switch off, a check failed
      or late, or the site cannot say: nothing is merged, the run summary says why, and the run ends GREEN (a red run would show
      as a failed job). Otherwise every open pull request into main is checked by the same rules as mode merge, oldest first,
      and the FIRST that passes is merged (one merge a run: after publish brings the other previews up to date, their gates run
      again, and each new green gate starts the next run). Red only if GitHub refuses a merge that passed every rule.
  --dry-run   prints the verdict and changes nothing.

It never edits a page, never pushes to main in the site repo unless GitHub refuses to let an action open the undo pull request
(then the undo commit goes onto main, where Netlify's gate still runs before anything is published), and never force-pushes.
Standard library only. Needs GITHUB_TOKEN and GITHUB_REPOSITORY (the workflow gives both).
"""
import argparse, datetime, json, os, re, subprocess, sys, time, urllib.error, urllib.request

API = 'https://api.github.com'
RULES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ukwr-auto-merge-rules.json')


def load_rules(path=RULES_FILE):
    """THE rules file, checked for every field this job needs. A missing or broken file stops the job (nothing merges)."""
    with open(path, encoding='utf-8') as f: r = json.load(f)
    if not isinstance(r, dict) or not isinstance(r.get('owner'), str) or not isinstance(r.get('repos'), dict) or not r['repos']:
        raise SystemExit('the auto-merge rules file has no owner or repos: nothing merges')
    for name, c in r['repos'].items():
        if not isinstance(c, dict) or c.get('kind') not in ('site', 'checks') or not isinstance(c.get('protected'), list) or not c['protected'] \
                or not isinstance(c.get('held'), list) or not isinstance(c.get('evening_publish'), bool):
            raise SystemExit('the auto-merge rules for %s are not complete: nothing merges' % name)
    for k in ('held_title', 'urgent_title', 'undo_title'):
        if not isinstance(r.get(k), dict) or not isinstance(r[k].get('pattern'), str): raise SystemExit('the auto-merge rules have no %s: nothing merges' % k)
    if not isinstance(r.get('publish_hour'), int) or not 0 <= r['publish_hour'] <= 23 or not isinstance(r.get('max_files'), int) or not isinstance(r.get('publish_zone'), str):
        raise SystemExit('the auto-merge rules have no publish hour or file limit: nothing merges')
    g = r.get('gates') or {}
    if not (g.get('site') or {}).get('status_context') or not (g.get('checks') or {}).get('check_run') or not (g.get('checks') or {}).get('app'):
        raise SystemExit('the auto-merge rules have no gates: nothing merges')
    return r


def rx(rule):
    return re.compile(rule['pattern'], re.I if rule.get('ignore_case') else 0)


RULES = load_rules()
OWNER = RULES['owner']
CFG = {name: {'kind': c['kind'], 'held': list(c['held']), 'protected': list(c['protected']), 'evening': c['evening_publish']} for name, c in RULES['repos'].items()}
HELD_RX = rx(RULES['held_title'])
# v932 (8 Dec 2026, the owner: "let's try and set it up so they just stack all day and 1 deployment goes out at like 6pm"):
# every site publish costs Netlify credits, so a site pull request merges itself only from 18:00 London (until midnight).
# URGENT in the title (a law or dated line that starts today) and the owner's Undo go straight out. Checks repo: no wait.
PUBLISH_HOUR = RULES['publish_hour']
# 19 Dec 2026 (the owner: "one at 8am and the other at 8pm"): two publishes a day, each in its own hour (08:00 and 20:00 London).
PUBLISH_HOURS = sorted(set(RULES.get('publish_hours') or [])) or None
URGENT_RX = rx(RULES['urgent_title'])
UNDO_RX = rx(RULES['undo_title'])


def evening_wait(repo, pr, now):
    """'' = it may go now. Otherwise why a site pull request waits for the evening publish. now None = no time rule. Pure."""
    if now is None or not (CFG.get(repo) or {}).get('evening'): return ''
    t = str(pr.get('title') or '')
    if URGENT_RX.search(t) or UNDO_RX.search(t): return ''
    if PUBLISH_HOURS:
        if now.hour in PUBLISH_HOURS: return ''
        return ('it waits for the next publish (%s London),' % ' or '.join('%02d:00' % h for h in PUBLISH_HOURS)) + ' so the changes go out together; URGENT in its title sends it now'
    if now.hour >= PUBLISH_HOUR: return ''
    return ('it waits for the %02d:00 publish (London),' % PUBLISH_HOUR) + ' so the day\'s changes go out as one deploy; URGENT in its title sends it now'
NETLIFY_RX = re.compile(RULES['gates']['site']['status_context'])
SMOKE_NAME, SMOKE_APP = RULES['gates']['checks']['check_run'], RULES['gates']['checks']['app']
# v911: where the sweep asks for the owner's switch and the failed or late checks. No key: it answers on/off and row names only.
STATE_URL = 'https://ukworkrights.co.uk/.netlify/functions/ukwr-auto-state'
STATE_TRIES, STATE_WAIT = 3, 240   # asked up to 3 times, 4 minutes apart, while the site has no look newer than 25 minutes
MAX_FILES = RULES['max_files']   # GitHub lists at most 3,000 files of a pull request: a bigger one cannot be checked, so it waits for the owner


def api(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None, headers={
        'Authorization': 'Bearer ' + os.environ.get('GITHUB_TOKEN', ''), 'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'ukwr-auto-merge', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode() or 'null'
            return r.status, json.loads(raw)
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors='replace')
        try: return e.code, json.loads(raw)
        except ValueError: return e.code, {'message': raw[:300]}


def gate(kind, statuses, check_runs):
    """green | red | waiting, from GitHub's answers for one commit."""
    if kind == 'site':
        rows = sorted([s for s in (statuses or []) if NETLIFY_RX.match(str(s.get('context') or ''))], key=lambda s: str(s.get('updated_at') or ''), reverse=True)
        if not rows: return 'waiting'
        st = rows[0].get('state')
        return 'green' if st == 'success' else 'red' if st in ('failure', 'error') else 'waiting'
    rows = sorted([c for c in (check_runs or []) if c.get('name') == SMOKE_NAME and (c.get('app') or {}).get('slug') == SMOKE_APP], key=lambda c: str(c.get('started_at') or ''), reverse=True)
    if not rows or rows[0].get('status') != 'completed': return 'waiting'
    return 'green' if rows[0].get('conclusion') == 'success' else 'red'


def verdict(repo, pr, files, statuses, check_runs, sha, now=None):
    """Every reason this pull request must NOT be merged by the job. An empty list means it may merge. Pure."""
    cfg = CFG.get(repo)
    if not cfg: return ['this repo is not one auto-merge works in']
    why = []
    if pr.get('state') != 'open' or pr.get('merged'): why.append('it is not open')
    if pr.get('draft'): why.append('it is a draft')
    if (pr.get('base') or {}).get('ref') != 'main': why.append('it does not go into main')
    if ((pr.get('head') or {}).get('repo') or {}).get('full_name') != repo: why.append('it comes from a copy of the repo, not from the repo itself')
    if (pr.get('user') or {}).get('login') != OWNER: why.append("it was not opened by the owner's account")
    if pr.get('number') in cfg['held'] or HELD_RX.search(str(pr.get('title') or '')): why.append('it is marked HELD')
    head = (pr.get('head') or {}).get('sha') or ''
    if not sha or head != sha: why.append('its newest commit is not the one the watcher saw (%s, now %s)' % (str(sha)[:7] or 'none', head[:7] or 'none'))
    if files is None: why.append('it changes more files than GitHub will list (%d), so it cannot be checked' % MAX_FILES)
    else:
        hit = sorted({n for f in files for n in (f.get('filename'), f.get('previous_filename')) if n and n in cfg['protected']})
        if hit: why.append('it changes ' + ', '.join(hit) + ' (always the owner\'s to publish)')
    g = gate(cfg['kind'], statuses, check_runs)
    if g != 'green': why.append(('the publish gate' if cfg['kind'] == 'site' else 'the smoke test') + ' is ' + ('red' if g == 'red' else 'not finished') + ' on this commit')
    if pr.get('mergeable') is False or pr.get('mergeable_state') == 'dirty': why.append('GitHub says it conflicts with main')
    w = evening_wait(repo, pr, now)   # v932
    if w: why.append(w)
    return why


def all_files(repo, n):
    out = []
    for page in range(1, MAX_FILES // 100 + 1):
        st, part = api('GET', '/repos/%s/pulls/%d/files?per_page=100&page=%d' % (repo, n, page))
        if st != 200: raise SystemExit('GitHub %s reading the files of #%d' % (st, n))
        out += part
        if len(part) < 100: return out
    return None   # 3,000 listed and there may be more


def gate_inputs(repo, sha):
    kind = CFG[repo]['kind']
    if kind == 'site':
        st, body = api('GET', '/repos/%s/commits/%s/status' % (repo, sha))
        if st != 200: raise SystemExit('GitHub %s reading the status of %s' % (st, sha[:7]))
        return body.get('statuses') or [], None
    st, body = api('GET', '/repos/%s/commits/%s/check-runs?per_page=100' % (repo, sha))
    if st != 200: raise SystemExit('GitHub %s reading the checks of %s' % (st, sha[:7]))
    return None, body.get('check_runs') or []


def say(line):
    print(line, flush=True)
    f = os.environ.get('GITHUB_STEP_SUMMARY')
    if f:
        with open(f, 'a', encoding='utf8') as h: h.write(line + '\n\n')


def after_publish(repo, n):
    """The site repo's after-publish action: a merge made with the action's own key does not start it, so it is started here.
    If this fails the watcher starts it 20 minutes after the merge (v901)."""
    body = {'ref': 'main', 'inputs': {'pr': str(n)}} if n else {'ref': 'main'}
    st, res = api('POST', '/repos/%s/actions/workflows/ukwr-after-publish.yml/dispatches' % repo, body)
    say('After publish started for #%s.' % n if st == 204 else 'After publish NOT started (GitHub %s): the watcher starts it within 35 minutes.' % st)


def do_merge(repo, n, sha, dry):
    st, pr = api('GET', '/repos/%s/pulls/%d' % (repo, n))
    if st != 200: raise SystemExit('GitHub %s reading #%d' % (st, n))
    if pr.get('merged'):
        say('#%d is already merged. Nothing to do.' % n); return 0
    if pr.get('mergeable') is None:   # GitHub is still working it out
        time.sleep(8); st, pr = api('GET', '/repos/%s/pulls/%d' % (repo, n))
    head = (pr.get('head') or {}).get('sha') or ''
    statuses, runs = gate_inputs(repo, head) if head else ([], [])
    why = verdict(repo, pr, all_files(repo, n), statuses, runs, sha, london_now())   # v932: the 18:00 publish
    if why:
        say('NOT merged: #%d %s' % (n, pr.get('title')))
        for w in why: say('- ' + w)
        return 1
    if dry:
        say('Dry run: #%d would be merged at %s.' % (n, sha[:7])); return 0
    return put_merge(repo, n, sha, pr)


def put_merge(repo, n, sha, pr):
    st, res = api('PUT', '/repos/%s/pulls/%d/merge' % (repo, n), {'sha': sha, 'merge_method': 'merge'})
    if st != 200 or not res.get('merged'):
        # v911: the sweep and the watcher's job can reach the same pull request in the same minute: already merged is not a failure
        st2, again = api('GET', '/repos/%s/pulls/%d' % (repo, n))
        if st2 == 200 and again.get('merged'):
            say('#%d was merged a moment ago by another run. Nothing to do.' % n); return 0
        say('NOT merged: GitHub refused #%d (%s: %s)' % (n, st, str(res.get('message'))[:200])); return 1
    say('Merged by auto-merge: #%d %s (commit %s).' % (n, pr.get('title'), str(res.get('sha'))[:7]))
    if CFG[repo]['kind'] == 'site': after_publish(repo, n)
    return 0


def read_state(fetch=None, sleep=time.sleep):
    """The site's answer: {'on': bool, 'paused': [row names], 'known': bool}. known False = the site could not say."""
    def get():
        req = urllib.request.Request(STATE_URL, headers={'User-Agent': 'UKWorkRightsChecker (auto-merge; +https://ukworkrights.co.uk/our-sources-and-checks.html)', 'Accept': 'application/json'})
        with urllib.request.urlopen(req, timeout=30) as r: return json.loads(r.read().decode())
    fetch = fetch or get
    last = {'on': False, 'paused': [], 'known': False, 'why': 'not asked'}
    for i in range(STATE_TRIES):
        try:
            j = fetch()
            if not isinstance(j, dict) or not isinstance(j.get('on'), bool) or not isinstance(j.get('paused'), list): raise ValueError('an answer that is not the state')
            last = {'on': j['on'], 'paused': [str(x)[:80] for x in j['paused']][:20], 'known': j.get('known') is True, 'why': 'the site has no look at the checks newer than 25 minutes'}
        except Exception as e:
            last = {'on': False, 'paused': [], 'known': False, 'why': 'the site did not answer (%s)' % str(e)[:120]}
        if last['known'] or (last['why'].startswith('the site has') and not last['on']): return last   # off is off, however old the look
        if i < STATE_TRIES - 1: sleep(STATE_WAIT)
    return last


def stop_reason(state):
    """'' = the sweep may go on. Otherwise why nothing merges itself now. Pure."""
    if not state.get('on') and (state.get('known') or state.get('why', '').startswith('the site has')): return 'the owner\'s auto-merge switch is off'
    if not state.get('known'): return 'the site could not say whether a check is failed or late (%s)' % state.get('why', 'not known')
    if state.get('paused'): return 'a check is failed or late (%s)' % ', '.join(state['paused'][:5])
    return ''


def pick(repo, rows, now=None):
    """rows: [(pr, files, statuses, check_runs)], oldest first. Returns (the first that passes or None, [(number, title, reasons)] for the rest). Pure."""
    chosen, left = None, []
    for pr, files, statuses, runs in rows:
        why = verdict(repo, pr, files, statuses, runs, (pr.get('head') or {}).get('sha') or '', now)
        if not why and chosen is None: chosen = pr
        elif not why: left.append((pr.get('number'), pr.get('title'), ['it passes every rule: it merges in the next run, once it is up to date with main']))
        else: left.append((pr.get('number'), pr.get('title'), why))
    return chosen, left


def do_sweep(repo, dry, state=None):
    state = state or read_state()
    stop = stop_reason(state)
    if stop:
        say('Nothing merged: %s.' % stop); return 0
    st, opens = api('GET', '/repos/%s/pulls?state=open&base=main&sort=created&direction=asc&per_page=50' % repo)
    if st != 200: raise SystemExit('GitHub %s listing the open pull requests' % st)
    if not opens:
        say('Nothing merged: no pull request is open.'); return 0
    rows = []
    for p in opens:
        n = p['number']
        st, pr = api('GET', '/repos/%s/pulls/%d' % (repo, n))
        if st != 200: continue
        if pr.get('mergeable') is None and pr.get('state') == 'open':   # GitHub is still working it out
            time.sleep(8); st, pr = api('GET', '/repos/%s/pulls/%d' % (repo, n))
        head = (pr.get('head') or {}).get('sha') or ''
        statuses, runs = gate_inputs(repo, head) if head else ([], [])
        rows.append((pr, all_files(repo, n), statuses, runs))
    chosen, left = pick(repo, rows, london_now())   # v932: the 18:00 publish
    for n, title, why in left:
        say('Left: #%s %s' % (n, title))
        for w in why: say('- ' + w)
    if chosen is None:
        say('Nothing merged: no open pull request passes every rule.'); return 0
    n, sha = chosen['number'], chosen['head']['sha']
    if dry:
        say('Dry run: #%d would be merged at %s.' % (n, sha[:7])); return 0
    return put_merge(repo, n, sha, chosen)


def git(*args, check=True):
    r = subprocess.run(['git'] + list(args), capture_output=True, text=True)
    if check and r.returncode: raise SystemExit('git %s failed: %s' % (' '.join(args[:3]), (r.stderr or r.stdout)[-400:]))
    return r


def london_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo(RULES.get('publish_zone') or 'Europe/London'))   # step 8: the zone from the rules file
    except Exception:
        return datetime.datetime.utcnow()


def num(v):
    m = re.search(r'(\d+)', str(v or '')); return int(m.group(1)) if m else 0


def do_undo(repo, n, dry):
    kind = CFG[repo]['kind']
    st, pr = api('GET', '/repos/%s/pulls/%d' % (repo, n))
    if st != 200: raise SystemExit('GitHub %s reading #%d' % (st, n))
    msha = pr.get('merge_commit_sha')
    if not pr.get('merged') or not msha:
        say('NOT undone: #%d was never merged.' % n); return 1
    if (pr.get('base') or {}).get('ref') != 'main':
        say('NOT undone: #%d did not go into main.' % n); return 1
    git('config', 'user.name', 'ukwr-auto-merge'); git('config', 'user.email', 'ukwr-auto-merge@users.noreply.github.com')
    git('fetch', '--depth=2', 'origin', msha)
    parents = git('rev-list', '--parents', '-n', '1', msha).stdout.split()[1:]
    rv = git(*(['revert', '--no-commit'] + (['-m', '1'] if len(parents) > 1 else []) + [msha]), check=False)
    if rv.returncode:
        say('NOT undone: taking #%d back conflicts with what was published after it. Nothing was changed.' % n)
        say('- ' + (rv.stderr or rv.stdout).strip()[-300:])
        return 1
    if kind == 'checks':
        if dry: say('Dry run: the reverse of #%d would go onto main.' % n); return 0
        git('commit', '-m', 'Undo of pull request #%d (%s): the owner tapped Undo on the admin Checks tab' % (n, str(pr.get('title'))[:80]))
        git('push', 'origin', 'HEAD:main')
        say('Undone: the reverse of #%d is on main.' % n)
        return 0
    # The site: the undo is its own build, so "Live matches GitHub", the Builds card and the build number all stay true.
    git('checkout', 'HEAD', '--', 'ukwr-build.json', 'CHANGELOG.md')
    live = num(json.load(open('ukwr-build.json', encoding='utf8')).get('build'))
    old = num((re.match(r'v(\d+)', str(pr.get('title') or '')) or [0, 0])[1]) or live
    st, opens = api('GET', '/repos/%s/pulls?state=open&per_page=100' % repo)
    taken = [num(p['head']['ref']) for p in (opens if st == 200 else []) if re.match(r'^v\d+$', str((p.get('head') or {}).get('ref') or ''))]
    new = max([live] + taken) + 1
    now = london_now()
    day = '%d %s %d' % (now.day, now.strftime('%b'), now.year)
    build = json.load(open('ukwr-build.json', encoding='utf8'))
    build['build'] = 'v%d' % new; build['date'] = now.strftime('%Y-%m-%d')
    with open('ukwr-build.json', 'w', encoding='utf8') as f: f.write(json.dumps(build, indent=1) + '\n')
    log = open('CHANGELOG.md', encoding='utf8').read()
    head = '# UKWR Changelog\n\n'
    if not log.startswith(head): raise SystemExit('CHANGELOG.md does not start as expected: nothing changed')
    entry = ('## v%d - %s - undo of v%d (pull request #%d)\n'
             'Built on v%d (live). Reason: the owner tapped Undo on the admin Checks tab (%s). Every file change of pull request #%d is taken back '
             '(the reverse of merge commit %s); nothing else changes. The Undo switched auto-merge off, and it stays off until the owner switches it on.\n'
             '- Made by the auto-merge job (tools/ukwr-auto-merge.py, undo mode). No page was edited by hand.\n'
             '- Checks: the publish gate on this build\'s preview before it was merged.\n\n') % (new, day, old, n, live, now.strftime('%H:%M') + ' London', n, msha[:7])
    with open('CHANGELOG.md', 'w', encoding='utf8') as f: f.write(head + entry + log[len(head):])
    if dry: say('Dry run: v%d would undo #%d.' % (new, n)); return 0
    branch = 'v%d' % new
    git('checkout', '-b', branch)
    git('add', '-A')
    git('commit', '-m', 'v%d: undo of v%d (pull request #%d)' % (new, old, n))
    git('push', 'origin', branch)
    head_sha = git('rev-parse', 'HEAD').stdout.strip()
    title = 'v%d: undo of v%d (pull request #%d)' % (new, old, n)
    st, made = api('POST', '/repos/%s/pulls' % repo, {'title': title, 'head': branch, 'base': 'main',
        'body': 'The owner tapped Undo on the admin Checks tab. This takes back every file change of #%d and nothing else. The auto-merge job merges it once its publish gate is green.' % n})
    if st != 201:
        # GitHub would not let the action open a pull request (a repo setting). The undo still goes out: onto main, where
        # Netlify runs the publish gate before anything is published.
        say('GitHub would not open the undo pull request (%s: %s). The undo commit goes onto main instead.' % (st, str(made.get('message'))[:160]))
        git('push', 'origin', '%s:main' % branch)
        git('push', 'origin', '--delete', branch, check=False)
        say('Undone: v%d is on main (the reverse of #%d). The Builds card will not show a row for it.' % (new, n))
        after_publish(repo, 0)
        return 0
    un = made['number']
    say('Undo pull request #%d opened: %s' % (un, title))
    deadline = time.time() + 14 * 60
    g = 'waiting'
    while time.time() < deadline:
        statuses, _ = gate_inputs(repo, head_sha)
        g = gate('site', statuses, None)
        if g != 'waiting': break
        time.sleep(15)
    if g != 'green':
        say('NOT undone: the publish gate on the undo build is %s. Pull request #%d is left open for the owner.' % ('red' if g == 'red' else 'not finished after 14 minutes', un))
        return 1
    st, res = api('PUT', '/repos/%s/pulls/%d/merge' % (repo, un), {'sha': head_sha, 'merge_method': 'merge'})
    if st != 200 or not res.get('merged'):
        say('NOT undone: GitHub refused to merge the undo #%d (%s: %s). It is left open for the owner.' % (un, st, str(res.get('message'))[:160]))
        return 1
    say('Undone: v%d (pull request #%d) is merged; it is live once Netlify has published it.' % (new, un))
    after_publish(repo, un)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--mode', choices=['merge', 'undo', 'sweep'], required=True)
    ap.add_argument('--pr', type=int, default=0)
    ap.add_argument('--sha', default='')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    if repo not in CFG: raise SystemExit('GITHUB_REPOSITORY is not a repo auto-merge works in: %r' % repo)
    if not os.environ.get('GITHUB_TOKEN'): raise SystemExit('GITHUB_TOKEN is not set')
    if a.mode == 'sweep': return do_sweep(repo, a.dry_run)
    if a.pr < 1: raise SystemExit('--pr is needed for merge and undo')
    if a.mode == 'merge':
        if not re.match(r'^[0-9a-f]{40}$', a.sha): raise SystemExit('--sha must be the full commit the watcher saw')
        return do_merge(repo, a.pr, a.sha, a.dry_run)
    return do_undo(repo, a.pr, a.dry_run)


if __name__ == '__main__':
    sys.exit(main())
