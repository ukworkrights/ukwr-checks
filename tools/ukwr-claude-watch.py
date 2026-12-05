#!/usr/bin/env python3
"""UKWR Claude task watch v1 (5 Dec 2026, owner's yes: phone-first plan part 8). Run every 6 hours by watch the watcher, free.
The free checks are watched by the Checks tab; until now nothing free watched the Claude tasks themselves (only a daily Claude
run noticed a dead one). Every Claude upkeep run writes one line to usage/usage.jsonl on the status branch (tools/ukwr-usage.py),
so a task that should have run and has not logged a line is a miss. The table tools/ukwr-claude-tasks.json says which lines
should be there by when. A miss opens ONE issue in this repository ("Claude task missed: <which> (<date>)"): the admin Checks
tab lists open bot issues under Needs you and the watcher buzzes once. The issue is closed by this script when a later run
shows the task did run. Everything that is fine stays quiet. It only reads; the only things it writes are its issues and its
own record (status/claude-watch.json on the status branch).

Usage: ukwr-claude-watch.py [--dry-run]
Environment: GITHUB_TOKEN and GITHUB_REPOSITORY (this repo), UKWR_SITE_READ_TOKEN (optional: the private site repo's merged
pull requests, for the after-publish rule; without it that rule is skipped and the record says so).
Rules in the table: "merge" (a line with --build vNNN of each pull request merged into main within within_minutes of the
merge), "weekly" (a line on weekday by by_london), "wake" (a line within within_minutes of a wake time in another check's
status row)."""
import sys, os, re, json, base64, datetime, urllib.request, urllib.error
try:
    from zoneinfo import ZoneInfo
    LONDON = ZoneInfo('Europe/London')
except Exception:
    LONDON = datetime.timezone.utc

VERSION = 'claude-watch v1 (5 Dec 2026)'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
DRY = '--dry-run' in sys.argv
repo = os.environ.get('GITHUB_REPOSITORY', 'ukworkrights/ukwr-checks')
tok = os.environ.get('GITHUB_TOKEN', '')
site_tok = os.environ.get('UKWR_SITE_READ_TOKEN', '').strip()
SITE = 'ukworkrights/ukworkrights-site'
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
HERE = os.path.dirname(os.path.abspath(__file__))
table = json.load(open(os.path.join(HERE, 'ukwr-claude-tasks.json'), encoding='utf-8'))

def ts(x):
    return datetime.datetime.fromisoformat(str(x).replace('Z', '+00:00'))
def gh(path, data=None, method=None, repo_=None, token=None):
    rq = urllib.request.Request('https://api.github.com/repos/%s%s' % (repo_ or repo, path), method=method or ('POST' if data is not None else 'GET'),
        data=json.dumps(data).encode() if data is not None else None,
        headers={'Authorization': 'Bearer ' + (token or tok), 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json', 'User-Agent': UA})
    with urllib.request.urlopen(rq, timeout=30) as r: return json.load(r)
def raw(path):
    with urllib.request.urlopen(urllib.request.Request('https://raw.githubusercontent.com/%s/status/%s' % (repo, path), headers={'User-Agent': UA}), timeout=30) as r:
        return r.read().decode('utf-8', 'ignore')

# 1. the log of Claude runs
lines = []
try:
    for l in raw('usage/usage.jsonl').splitlines():
        try: lines.append(json.loads(l))
        except Exception: pass
except Exception as e:
    print('claude-watch: usage log not read (%s): nothing judged' % str(e)[:80]); sys.exit(0)
def who_ok(line, starts):
    starts = starts if isinstance(starts, list) else [starts]
    return any(str(line.get('who', '')).startswith(s) for s in starts)
def line_time(line):
    return ts(line.get('started') or line.get('at'))

# 2. the record of misses already raised
try:
    f = gh('/contents/status/claude-watch.json?ref=status'); rec_sha = f['sha']; record = json.loads(base64.b64decode(f['content']))
except Exception:
    rec_sha = None; record = {}
raised = record.get('raised') or {}        # key -> {"at", "issue", "closed"}
keep_from = (now - datetime.timedelta(days=30)).isoformat()
raised = {k: v for k, v in raised.items() if str(v.get('at', '')) >= keep_from}

misses = []; fine = []; skipped = []
london_now = now.astimezone(LONDON)
for t in table['tasks']:
    rule = t.get('rule'); tid = t['id']
    if rule == 'merge':
        if not site_tok:
            skipped.append(tid + ' (no UKWR_SITE_READ_TOKEN)'); continue
        try:
            prs = gh('/pulls?state=closed&base=main&sort=updated&direction=desc&per_page=30', repo_=SITE, token=site_tok)
        except Exception as e:
            skipped.append(tid + ' (private repo not read: %s)' % str(e)[:60]); continue
        for pr in prs:
            if not pr.get('merged_at'): continue
            merged = ts(pr['merged_at'])
            age_min = (now - merged).total_seconds() / 60
            if age_min > t.get('look_back_hours', 24) * 60 or age_min < t.get('within_minutes', 90): continue
            m = re.search(r'\bv(\d{3,4}[a-z]?)\b', pr.get('title', '') or '') or re.search(r'\bv(\d{3,4}[a-z]?)\b', pr.get('head', {}).get('ref', '') or '')
            build = 'v' + m.group(1) if m else None
            ok = any(who_ok(l, t['who_starts_with']) and (
                        (build and str(l.get('build', '')) == build) or
                        (merged <= line_time(l) <= merged + datetime.timedelta(minutes=t.get('within_minutes', 90) + 30))) for l in lines)
            key = '%s:%s' % (tid, pr['number'])
            (fine if ok else misses).append({'key': key, 'task': tid, 'what': 'after publish for PR #%d (%s), merged %s UTC' % (pr['number'], build or 'no build number', pr['merged_at'][:16].replace('T', ' ')),
                                             'url': pr.get('html_url', '')})
    elif rule == 'weekly':
        if london_now.weekday() != t.get('weekday', 0): continue
        hh, mm = [int(x) for x in t.get('by_london', '10:00').split(':')]
        due = london_now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if london_now < due or (london_now - due).total_seconds() > t.get('window_hours', 24) * 3600: continue
        day_start = london_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(datetime.timezone.utc)
        ok = any(who_ok(l, t['who_starts_with']) and ts(l.get('at') or l.get('started')) >= day_start for l in lines)
        key = '%s:%s' % (tid, london_now.strftime('%Y-%m-%d'))
        (fine if ok else misses).append({'key': key, 'task': tid, 'what': '%s: no run logged by %s London on %s' % (tid.replace('-', ' '), t.get('by_london'), london_now.strftime('%a %d %b %Y')), 'url': ''})
    elif rule == 'wake':
        try:
            row = json.loads(raw('status/%s.json' % t.get('wake_row')))
        except Exception:
            skipped.append(tid + ' (no %s row yet)' % t.get('wake_row')); continue
        woke = (row.get('counts') or {}).get('woke_at')
        if not woke: continue
        woke_t = ts(woke); age_min = (now - woke_t).total_seconds() / 60
        if age_min < t.get('within_minutes', 120) or age_min > t.get('look_back_hours', 24) * 60: continue
        ok = any(who_ok(l, t['who_starts_with']) and line_time(l) >= woke_t - datetime.timedelta(minutes=10) for l in lines)
        key = '%s:%s' % (tid, woke)
        (fine if ok else misses).append({'key': key, 'task': tid, 'what': 'inbox task woken at %s UTC by the inbox look, no run logged %d minutes later' % (woke[:16].replace('T', ' '), int(age_min)), 'url': row.get('run_url', '')})

# 3. raise one issue per new miss; close an issue when the task has since run
try:
    open_issues = [i for i in gh('/issues?state=open&per_page=50') if not i.get('pull_request') and (i.get('title') or '').startswith('Claude task missed:')]
except Exception as e:
    print('claude-watch: issues not listed (%s)' % str(e)[:80]); open_issues = []
changed = False
for m in misses:
    if m['key'] in raised and not raised[m['key']].get('closed'):
        continue   # already raised
    title = 'Claude task missed: %s (%s)' % (m['task'], now.strftime('%Y-%m-%d'))
    body = ('%s.\n\nEvery Claude upkeep run writes a line to usage/usage.jsonl on the status branch; none was found for this one. '
            'The task may have failed, not started, or finished without logging. Open the Claude app, Scheduled tasks, and look at its last run'
            '%s. Or say "look at the %s task" in a UKWR chat. This issue closes itself when the task\'s line turns up.\n\nWatch key: %s'
            % (m['what'], (' (' + m['url'] + ')') if m['url'] else '', m['task'].replace('-', ' '), m['key']))
    if DRY:
        print('claude-watch (dry run): would open', title); continue
    try:
        iss = gh('/issues', {'title': title, 'body': body}); raised[m['key']] = {'at': now.isoformat(), 'issue': iss.get('number'), 'closed': False}; changed = True
        print('claude-watch: issue opened', iss.get('html_url'))
    except Exception as e:
        print('claude-watch: could not open the issue', str(e)[:80])
fine_keys = {f['key'] for f in fine}
for key, v in list(raised.items()):
    if v.get('closed') or key not in fine_keys: continue
    if DRY:
        print('claude-watch (dry run): would close issue for', key); continue
    try:
        gh('/issues/%s/comments' % v['issue'], {'body': 'The task has run since (its line is in the usage log). Closing.'})
        gh('/issues/%s' % v['issue'], {'state': 'closed', 'state_reason': 'completed'}, 'PATCH')
        v['closed'] = True; v['closed_at'] = now.isoformat(); changed = True
        print('claude-watch: issue closed for', key)
    except Exception as e:
        print('claude-watch: could not close the issue for', key, str(e)[:80])
record = {'version': VERSION, 'at': now.isoformat(), 'raised': raised, 'skipped': skipped, 'checked': len(fine) + len(misses), 'misses_now': len(misses)}
if (changed or not rec_sha) and not DRY:
    data = {'message': 'claude watch ' + now.strftime('%Y-%m-%d %H:%M'), 'branch': 'status', 'content': base64.b64encode((json.dumps(record, indent=1, sort_keys=True) + '\n').encode()).decode()}
    if rec_sha: data['sha'] = rec_sha
    try: gh('/contents/status/claude-watch.json', data, 'PUT'); print('claude-watch: record saved')
    except Exception as e: print('claude-watch: record not saved', str(e)[:80])
print('claude-watch: %d checked, %d fine, %d missed, skipped: %s' % (len(fine) + len(misses), len(fine), len(misses), ', '.join(skipped) or 'none'))
