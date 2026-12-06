#!/usr/bin/env python3
"""UKWR auto-merge: the GitHub half (v902, 6 Dec 2026, the owner's picks of 6 Dec 2026 12:15 and 12:58).

The same file is in both repos (ukworkrights/ukworkrights-site and ukworkrights/ukwr-checks). It is run only by
.github/workflows/ukwr-auto-merge.yml, which the Netlify watcher starts (netlify/lib/ukwr-auto-merge.js) when the owner's
auto-merge switch is on, no check is failed or late, and a pull request's gate is green. This job checks everything again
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
  --dry-run   prints the verdict and changes nothing.

It never edits a page, never pushes to main in the site repo unless GitHub refuses to let an action open the undo pull request
(then the undo commit goes onto main, where Netlify's gate still runs before anything is published), and never force-pushes.
Standard library only. Needs GITHUB_TOKEN and GITHUB_REPOSITORY (the workflow gives both).
"""
import argparse, datetime, json, os, re, subprocess, sys, time, urllib.error, urllib.request

API = 'https://api.github.com'
OWNER = 'ukworkrights'
CFG = {
    'ukworkrights/ukworkrights-site': {
        'kind': 'site', 'held': [6],
        'protected': ['netlify.toml', 'tools/ukwr-gate.js', '.github/workflows/ukwr-auto-merge.yml', 'tools/ukwr-auto-merge.py', 'netlify/lib/ukwr-auto-merge.js'],
    },
    'ukworkrights/ukwr-checks': {
        'kind': 'checks', 'held': [],
        'protected': ['.github/workflows/ukwr-auto-merge.yml', 'tools/ukwr-auto-merge.py', '.github/workflows/ukwr-checks-smoke-test.yml'],
    },
}
HELD_RX = re.compile(r'\bHELD\b|do not merge', re.I)
NETLIFY_RX = re.compile(r'^netlify/[^/]+/deploy-preview$')
MAX_FILES = 3000   # GitHub lists at most 3,000 files of a pull request: a bigger one cannot be checked, so it waits for the owner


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
    rows = sorted([c for c in (check_runs or []) if c.get('name') == 'smoke' and (c.get('app') or {}).get('slug') == 'github-actions'], key=lambda c: str(c.get('started_at') or ''), reverse=True)
    if not rows or rows[0].get('status') != 'completed': return 'waiting'
    return 'green' if rows[0].get('conclusion') == 'success' else 'red'


def verdict(repo, pr, files, statuses, check_runs, sha):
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
    why = verdict(repo, pr, all_files(repo, n), statuses, runs, sha)
    if why:
        say('NOT merged: #%d %s' % (n, pr.get('title')))
        for w in why: say('- ' + w)
        return 1
    if dry:
        say('Dry run: #%d would be merged at %s.' % (n, sha[:7])); return 0
    st, res = api('PUT', '/repos/%s/pulls/%d/merge' % (repo, n), {'sha': sha, 'merge_method': 'merge'})
    if st != 200 or not res.get('merged'):
        say('NOT merged: GitHub refused #%d (%s: %s)' % (n, st, str(res.get('message'))[:200])); return 1
    say('Merged by auto-merge: #%d %s (commit %s).' % (n, pr.get('title'), str(res.get('sha'))[:7]))
    if CFG[repo]['kind'] == 'site': after_publish(repo, n)
    return 0


def git(*args, check=True):
    r = subprocess.run(['git'] + list(args), capture_output=True, text=True)
    if check and r.returncode: raise SystemExit('git %s failed: %s' % (' '.join(args[:3]), (r.stderr or r.stdout)[-400:]))
    return r


def london_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo('Europe/London'))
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
    ap.add_argument('--mode', choices=['merge', 'undo'], required=True)
    ap.add_argument('--pr', type=int, required=True)
    ap.add_argument('--sha', default='')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    repo = os.environ.get('GITHUB_REPOSITORY', '')
    if repo not in CFG: raise SystemExit('GITHUB_REPOSITORY is not a repo auto-merge works in: %r' % repo)
    if not os.environ.get('GITHUB_TOKEN'): raise SystemExit('GITHUB_TOKEN is not set')
    if a.mode == 'merge':
        if not re.match(r'^[0-9a-f]{40}$', a.sha): raise SystemExit('--sha must be the full commit the watcher saw')
        return do_merge(repo, a.pr, a.sha, a.dry_run)
    return do_undo(repo, a.pr, a.dry_run)


if __name__ == '__main__':
    sys.exit(main())
