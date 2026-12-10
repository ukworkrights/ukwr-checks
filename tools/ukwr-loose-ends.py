#!/usr/bin/env python3
"""UKWR loose ends sweep (9 Dec 2026, the owner's yes: "I need to make sure I'm not gna get any more surprises. I need the
stack to be solid ... clean reliable and cost effective"). Free: no Claude task is ever woken by it.

Why. On 9 Dec the Checks tab showed Site pages "Found changes" two hours after its fix (v942) had gone live. Three gaps:
  1. A preview names its finding ("Fixes ukworkrights/ukwr-checks#96"). GitHub closes that issue only when the OWNER merges.
     Since auto-merge (6 Dec) most previews are merged by the merge job, and GitHub then leaves the issue open.
  2. Only the quote check was re-run after a fix went live (7 Dec). The other checks of our own pages kept their old result
     until their next timetabled run, up to a day later (a week for Site SEO).
  3. Nothing looked for a finding that just sits there: open for days, or on a list with nobody due to look at it.

What it does, every 15 minutes at the end of the GOV.UK quick check (a few seconds, GitHub requests only):
  A. CLOSE WHAT IS FIXED AND LIVE. An open finding issue is closed with a note when Claude's "Claude looked at findings
     mark ..." comment for its newest findings names the build the fix went into ("added to v942", "PR #305 (v940, ...)"),
     every findings mark on the issue has been looked at, and the live site's build is that build or a later one (a later
     build contains it). Nothing else is ever closed: a pass, a question to the owner or a wording file is left alone.
  A2. CLOSE WHAT THE CHECK ITSELF NOW SAYS IS FINE (v2, 9 Dec 2026). Site up, Site links and PDFs and Site SEO read the whole of
     our own site on every run and no Claude task is woken for them, so nothing ever closed their finding. When the check
     has run again since the finding and its result is OK, the finding is closed with a note. Only these three: for the
     others an OK run does not prove the finding is gone (Site pages only reports NEW faults; the rest read official pages).
  B. RE-RUN THE CHECK. A check of our own pages (Site pages, Site links and PDFs, Site SEO) whose last result is "findings"
     and which last ran before the live build was first seen is started again, once per live build, and never while a run
     of it is queued, running or under an hour old. Its row turns OK, or shows what is really still wrong.
  C. ONE ITEM FOR WHAT ONLY A PERSON CAN SORT. A finding issue with nothing new for 48 hours, a fault on our own pages open
     for 5 days and not marked reviewed, a change built but not published for 3 days: all in ONE issue, "Loose ends: N
     things need a look" (a Needs you row on the Checks tab; the watcher buzzes once). It is edited in place when the list
     changes, commented on only when something NEW joins the list, and closed by this script when the list is empty.

  D. CHASE WHAT NOBODY LOOKED AT (10 Dec 2026, single source plan step 5: moved here from watch the watcher, same rule and
     same wake text). A finding issue whose newest findings mark is 6+ hours old with no "Claude looked" for it wakes task A
     or C again (the registry's backup_wake table), at most once per mark per day (status/backup-wake.json), never while a
     build marker under 3 hours old is on, never for a check still on its baseline. Run at most once every 6 hours, as watch
     the watcher did, so nobody is woken more often than before.

10 Dec 2026 (single source plan step 5, D4): this sweep is the ONLY closer after a build is live and the ONLY chaser. The rules
for reading Claude's comments, closing and chasing live in tools/ukwr-finding.py (one copy); this sweep runs them. Claude's
comment is read in both forms: the fixed line "ukwr-finding: looked mark=M build=vNNN ..." (written by ukwr-finding.py looked)
and today's prose "Claude looked at findings mark M: added to vNNN ...", until tasks A and C switch over (step 6).
"Fixes ukworkrights/ukwr-checks#N" lines in previews stay harmless; nothing here relies on them.

It never edits a page, never builds and never merges; D is the only thing that wakes a Claude task. Its own record is
status/loose-ends.json on the status branch (written only when something changed). It never fails the check it runs in.

Usage: ukwr-loose-ends.py STATUS_DIR [--dry-run]
       STATUS_DIR = a checkout of the status branch.
Environment: GITHUB_TOKEN, GITHUB_REPOSITORY; for D the ROUTINE secrets of tasks A and C (tools/ukwr_wake.py).
Tests only: UKWR_LOOSE_NOW (a time), UKWR_LOOSE_LIVE (the live build), UKWR_LOOSE_ISSUES (a file: open issues, each with
"comments"), UKWR_LOOSE_RUNS (a file: {workflow file: [runs]}), UKWR_LOOSE_OUT (a file the planned actions are written to;
with it set nothing is sent to GitHub and nobody is woken: D's wakes are only planned). D then reads status/building.json and
status/backup-wake.json from STATUS_DIR."""
import sys, os, re, json, base64, hashlib, datetime, urllib.request, urllib.error

VERSION = 'loose-ends v3 (10 Dec 2026)'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
UTC = datetime.timezone.utc
# 10 Dec 2026 (single source plan step 3a): the names, the re-run list and the clean-closes list come from the one list of
# checks, tools/ukwr-checks-registry.json (read through tools/ukwr_registry.py):
#   PREFIX       = the title each check's finding issue starts with (registry "prefix", for checks with "issue": true)
#   RERUN        = B: checks that read OUR OWN pages in full on every run, so a fresh run after a fix shows the true state
#                  (registry "rerun_after_build"). The checks of official pages are left out on purpose: the quote check has
#                  its own re-check (ukwr-quote-recheck.py); the GOV.UK quick check and the page watch only look at what
#                  changed since their last run and drop a carried finding once its issue is closed (ukwr-status-write.py);
#                  the law box check, whole passage check and dates check would only read official sites again.
#   CLEAN_CLOSES = A2: a later OK run proves the finding is gone (registry "clean_closes")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ukwr_registry
PREFIX = ukwr_registry.prefixes('issue')
RERUN = {j: ukwr_registry.check(j)['workflow'] for j in ukwr_registry.ids('rerun_after_build')}
CLEAN_CLOSES = tuple(ukwr_registry.ids('clean_closes'))
OWN = 'Loose ends'
OLD_FAULT_DAYS = 5
WAITING_DAYS = 3
# 10 Dec 2026 (single source plan step 5): reading Claude's comments, closing, the 6-hour chase and the 48-hour rule come from
# the one copy, tools/ukwr-finding.py.
import importlib.util
_spec = importlib.util.spec_from_file_location('ukwr_finding', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ukwr-finding.py'))
F = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(F)
import ukwr_wake
STALE_ISSUE_HOURS = F.STALE_ISSUE_HOURS

DRY = '--dry-run' in sys.argv
args = [a for a in sys.argv[1:] if not a.startswith('--')]
st = args[0] if args else ''
repo = os.environ.get('GITHUB_REPOSITORY', 'ukworkrights/ukwr-checks')
tok = os.environ.get('GITHUB_TOKEN', '')
OUT = os.environ.get('UKWR_LOOSE_OUT', '')
OFFLINE = bool(OUT)
actions = []      # what this run did (or would do)


def when(x):
    t = datetime.datetime.fromisoformat(str(x).replace('Z', '+00:00'))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


now = when(os.environ['UKWR_LOOSE_NOW']) if os.environ.get('UKWR_LOOSE_NOW') else datetime.datetime.now(UTC).replace(microsecond=0)


def load(p, default=None):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return default


# 10 Dec 2026 (single source plan step 4): GitHub through the one helper, tools/ukwr_gh.py (this repo and token, as before).
import functools, ukwr_gh
gh = functools.partial(ukwr_gh.gh, repo=repo, token=tok)


def live_build():
    if os.environ.get('UKWR_LOOSE_LIVE') is not None: return os.environ['UKWR_LOOSE_LIVE']
    try:
        rq = urllib.request.Request('https://ukworkrights.co.uk/ukwr-build.json', headers={'User-Agent': UA, 'Cache-Control': 'no-cache'})
        with urllib.request.urlopen(rq, timeout=20) as f: return str(json.load(f).get('build') or '')
    except Exception: return ''


def bnum(b):
    m = re.search(r'\d+', str(b or ''))
    return int(m.group(0)) if m else 0


def open_issues():
    if os.environ.get('UKWR_LOOSE_ISSUES'): return load(os.environ['UKWR_LOOSE_ISSUES'], [])
    out = []
    for i in gh('/issues?state=open&per_page=50'):
        if i.get('pull_request'): continue
        i['comments'] = gh('/issues/%d/comments?per_page=100' % i['number']) if i.get('comments') else []
        out.append(i)
    return out


def busy(wf):
    """True when a run of this workflow is queued, running or under an hour old; None when the list cannot be read."""
    if os.environ.get('UKWR_LOOSE_RUNS'): runs = (load(os.environ['UKWR_LOOSE_RUNS'], {}) or {}).get(wf, [])
    else:
        try: runs = gh('/actions/workflows/%s/runs?per_page=10' % wf).get('workflow_runs', [])
        except Exception: return None
    for r in runs:
        try: age = (now - when(r['created_at'])).total_seconds()
        except Exception: age = 0
        if r.get('status') in ('queued', 'in_progress', 'waiting', 'pending', 'requested') or age < 3600: return True
    return False


def looked_at(iss):
    return F.looked_at(iss)


def chase_step(issues, rec):
    """D. The 6-hour backup wake (tools/ukwr-finding.py chase), at most once every 6 hours."""
    last = (rec.get('chase') or {}).get('at')
    try:
        if last and (now - when(last)).total_seconds() < F.CHASE_EVERY_HOURS * 3600: return
    except Exception: pass
    prefix = ukwr_registry.backup_wake(ready=ukwr_wake.ready)
    if not prefix:
        print('backup: no ROUTINE secrets, nothing to do'); return
    def stfile(name):
        return load(os.path.join(st, 'status', name))
    if OFFLINE:
        building, seen = stfile('building.json'), stfile('backup-wake.json') or {}
    else:
        try: building = json.loads(base64.b64decode(gh('/contents/status/building.json?ref=status')['content']))
        except Exception: building = None      # no marker
        try: seen = json.loads(base64.b64decode(gh('/contents/status/backup-wake.json?ref=status')['content']))
        except Exception: seen = {}
    def row(job):
        r = stfile(job + '.json')
        if r is None: raise ValueError('no status row for %s' % job)
        return r
    wakes, seen2, held = F.chase(issues, now, prefix, seen, building, row, None if (OFFLINE or DRY) else ukwr_wake.wake, repo=repo)
    rec['chase'] = {'at': now.isoformat(), 'woke': len(wakes), 'held_by_build': held}
    for w in wakes:
        actions.append({'do': 'wake', 'job': w['job'], 'issue': w['issue'], 'mark': w['mark'], 'task': w['task'], 'text': w['text']})
    if wakes and OFFLINE: rec['chase']['record'] = seen2      # tests: the backup wake record it would save
    if wakes and not (OFFLINE or DRY): F.save_seen(gh, seen2, now)


def save_record(rec, before):
    for a in actions:
        if a['do'] in ('close', 'rerun', 'wake'):
            rec.setdefault('log', []).insert(0, {k: v for k, v in dict(a, at=now.isoformat()).items() if k != 'text'})
    rec['log'] = (rec.get('log') or [])[:40]
    rec['version'] = VERSION
    changed = json.dumps(rec, sort_keys=True) != before
    if changed: rec['at'] = now.isoformat()
    if OUT:
        json.dump({'actions': actions, 'record': rec, 'changed': changed}, open(OUT, 'w', encoding='utf-8'), indent=1)
    elif changed and not DRY:
        data = {'message': 'loose ends ' + now.strftime('%Y-%m-%dT%H:%MZ'), 'branch': 'status',
                'content': base64.b64encode(json.dumps(rec, indent=1, sort_keys=True).encode()).decode()}
        for attempt in (1, 2):                       # the status branch moves often: read the file's sha again and try once more
            try:
                try: data['sha'] = gh('/contents/status/loose-ends.json?ref=status')['sha']
                except urllib.error.HTTPError as e:
                    if e.code != 404: raise
                gh('/contents/status/loose-ends.json', data, 'PUT'); break
            except Exception as e:
                if attempt == 2: print('loose ends: record not saved (%s)' % str(e)[:60])
    return changed


def main():
    if not st or not os.path.isdir(st):
        print('loose ends: no status folder given'); return
    rec_path = os.path.join(st, 'status', 'loose-ends.json')
    rec = load(rec_path, {}) or {}
    before = json.dumps(rec, sort_keys=True)
    try: issues = open_issues()
    except Exception as e:
        print('loose ends: issues could not be read (%s), nothing done' % str(e)[:60]); return
    # D first: the backup wake does not need the live build
    try: chase_step(issues, rec)
    except Exception as e: print('loose ends: backup wake stopped (%s)' % str(e)[:80])
    live = live_build()
    if not bnum(live):
        save_record(rec, before)
        print('loose ends: live build could not be read, nothing closed or re-run'); return
    if (rec.get('live') or {}).get('build') != live:
        rec['live'] = {'build': live, 'first_seen': now.isoformat()}
    seen_live = when(rec['live']['first_seen'])
    rec.setdefault('reruns', {})
    closed_now = set()

    # A. close what is fixed and live
    for job, pre in PREFIX.items():
        for iss in [i for i in issues if (i.get('title') or '').startswith(pre)]:
            b = F.fixed_in(iss, live)       # every mark looked at, the newest named a build, and that build (or later) is live
            if b is None: continue          # something not looked at, a pass or a question, or not live yet
            note = ('Closed by the loose ends sweep: the fix went into v%d and the live site is on %s, which contains it. '
                    '(GitHub does not close a finding named in a preview when the merge job, not the owner, merges it.)' % (b, live))
            actions.append({'do': 'close', 'job': job, 'issue': iss['number'], 'build': 'v%d' % b, 'live': live})
            closed_now.add(iss['number'])
            if OFFLINE or DRY: continue
            try:
                F.close_issue(gh, iss['number'], 'built', 'v%d' % b, sentence=note)
                print('loose ends: closed #%d (%s): v%d is live' % (iss['number'], pre, b))
            except Exception as e:
                print('loose ends: could not close #%d (%s)' % (iss['number'], str(e)[:60]))

    # A2. close what the check itself now says is fine
    for job in CLEAN_CLOSES:
        row = load(os.path.join(st, 'status', job + '.json'), {}) or {}
        if row.get('result') != 'ok': continue
        for iss in [i for i in issues if (i.get('title') or '').startswith(PREFIX[job]) and i['number'] not in closed_now]:
            marks, said, newest = looked_at(iss)
            try:
                if when(row.get('ran_at')) <= when(newest): continue          # no run since the finding
            except Exception: continue
            actions.append({'do': 'close', 'job': job, 'issue': iss['number'], 'clean_run': row.get('ran_at')})
            closed_now.add(iss['number'])
            if OFFLINE or DRY: continue
            try:
                F.close_issue(gh, iss['number'], 'clean-run', sentence='Closed by the loose ends sweep: the check ran again at %s and found nothing wrong. %s' % (row.get('ran_at'), row.get('run_url', '')))
                print('loose ends: closed #%d (%s): its newest run is OK' % (iss['number'], PREFIX[job]))
            except Exception as e:
                print('loose ends: could not close #%d (%s)' % (iss['number'], str(e)[:60]))

    # B. re-run a check of our own pages whose findings are older than the live build
    for job, wf in RERUN.items():
        row = load(os.path.join(st, 'status', job + '.json'), {}) or {}
        if row.get('result') != 'findings' or rec['reruns'].get(job) == live: continue
        try: ran = when(row.get('ran_at'))
        except Exception: continue
        if ran >= seen_live: continue                    # it already ran on this build
        b = busy(wf)
        if b is None or b: continue                      # looked at again in 15 minutes
        actions.append({'do': 'rerun', 'job': job, 'workflow': wf, 'live': live, 'last_ran': row.get('ran_at')})
        rec['reruns'][job] = live
        if OFFLINE or DRY: continue
        try:
            gh('/actions/workflows/%s/dispatches' % wf, {'ref': 'main'})
            print('loose ends: %s started again (its findings are from before %s went live)' % (job, live))
        except Exception as e:
            rec['reruns'].pop(job, None)
            print('loose ends: could not start %s (%s)' % (job, str(e)[:60]))

    # C. one item for what only a person can sort
    need = F.stale(issues, PREFIX, now, skip=closed_now)      # the 48-hour rule (tools/ukwr-finding.py)
    rep = load(os.path.join(st, 'site-pages', 'report-latest.json'), {}) or {}
    newkeys = {x.get('key') for x in rep.get('new') or []}
    for x in rep.get('found') or []:
        try: days = (now.date() - datetime.date.fromisoformat(str(x.get('first_seen'))[:10])).days
        except Exception: continue
        if days >= OLD_FAULT_DAYS and x.get('key') not in newkeys:
            need.append({'key': 'site-pages:' + str(x.get('key'))[:120],
                         'text': 'Site pages: %s on %s ("%s") has been open for %d days: not fixed and not marked reviewed.' % (
                             str(x.get('kind', '')).replace('_', ' '), x.get('page', ''), str(x.get('detail', ''))[:120], days)})
    for e in (load(os.path.join(st, 'waiting', 'waiting.json'), {}) or {}).get('items', []):
        if e.get('status', 'waiting') != 'waiting': continue
        try: days = (now - when(e.get('added'))).days
        except Exception: continue
        if days >= WAITING_DAYS:
            need.append({'key': 'waiting:%s:%s' % (e.get('pr'), str(e.get('url', ''))[-60:]),
                         'text': 'A change built into %s (preview #%s) for %s has not been published for %d days.' % (e.get('build', 'a preview'), e.get('pr', '?'), e.get('guide') or e.get('url', ''), days)})
    need.sort(key=lambda x: x['key'])
    keys = [x['key'] for x in need]
    sig = hashlib.sha1(json.dumps(keys).encode()).hexdigest()[:10] if keys else ''
    own = next((i for i in issues if (i.get('title') or '').startswith(OWN)), None)
    title = '%s: %d thing%s need%s a look' % (OWN, len(need), '' if len(need) == 1 else 's', 's' if len(need) == 1 else '')
    body = '\n\n'.join(['These are not new findings. They are things the checks already raised that have sat with nobody due to look at them.',
                        '\n'.join('- ' + x['text'] for x in need),
                        'What to do: in a UKWR chat say "look at the loose ends". Nothing has been built and no Claude task has been woken. '
                        'This item changes by itself as things are sorted and closes when the list is empty.',
                        'Loose ends mark: ' + sig])
    old_keys = (rec.get('needs') or {}).get('keys', [])
    if need and not own:
        actions.append({'do': 'open', 'title': title, 'keys': keys})
        if not (OFFLINE or DRY):
            try: print('loose ends: item opened', gh('/issues', {'title': title, 'body': body}).get('html_url'))
            except Exception as e: print('loose ends: could not open the item (%s)' % str(e)[:60])
    elif need and own and ('Loose ends mark: ' + sig) not in (own.get('body') or ''):
        fresh = [x for x in need if x['key'] not in old_keys]
        actions.append({'do': 'update', 'issue': own['number'], 'title': title, 'keys': keys, 'new': [x['key'] for x in fresh]})
        if not (OFFLINE or DRY):
            try:
                gh('/issues/%d' % own['number'], {'title': title, 'body': body}, 'PATCH')
                if fresh: gh('/issues/%d/comments' % own['number'], {'body': OWN + ': new on the list.\n\n' + '\n'.join('- ' + x['text'] for x in fresh)})
                print('loose ends: item #%d updated (%d on the list, %d new)' % (own['number'], len(need), len(fresh)))
            except Exception as e: print('loose ends: could not update the item (%s)' % str(e)[:60])
    elif not need and own:
        actions.append({'do': 'close-item', 'issue': own['number']})
        if not (OFFLINE or DRY):
            try:
                gh('/issues/%d/comments' % own['number'], {'body': OWN + ': nothing left on the list. Closed by the sweep.'})
                gh('/issues/%d' % own['number'], {'state': 'closed'}, 'PATCH')
                print('loose ends: item #%d closed, nothing left' % own['number'])
            except Exception as e: print('loose ends: could not close the item (%s)' % str(e)[:60])
    rec['needs'] = {'keys': keys, 'count': len(need)}

    # the record: written only when something changed
    save_record(rec, before)
    print('loose ends: live %s, %d closed, %d re-run, %d woken by the backup wake, %d on the needs-a-look list%s' % (
        live, sum(a['do'] == 'close' for a in actions), sum(a['do'] == 'rerun' for a in actions), sum(a['do'] == 'wake' for a in actions), len(need), ' (dry run)' if DRY or OFFLINE else ''))


if __name__ == '__main__':
    try: main()
    except Exception as e:
        print('loose ends: stopped (%s)' % str(e)[:120])
    sys.exit(0)
