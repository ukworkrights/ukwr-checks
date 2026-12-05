#!/usr/bin/env python3
"""UKWR slot guard (5 Dec 2026, fix plan step 11c, the owner's yes 5 Dec 2026). Most daily checks were running twice: the
Netlify watcher starts a check when GitHub's timetable is late, and then GitHub's own timetabled run arrives as well. Each
extra run reads thousands of official pages again for nothing. This guard runs first in a TIMETABLED run (schedule event):
it reads the check's own status row on the "status" branch and, if the check already finished within the last HOURS hours
with a usable result, tells the workflow to skip the rest. A run started by hand or by the watcher (workflow_dispatch) is
never skipped: it is wanted. It writes nothing anywhere.

Usage: ukwr-slot-guard.py JOB HOURS
Reads: GITHUB_EVENT_NAME, GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_OUTPUT (set by Actions).
Writes skip=true or skip=false to GITHUB_OUTPUT and prints one line. Exit 0 always (a guard that fails never stops a check).
"""
import sys, os, json, datetime, subprocess, tempfile


def out(skip, why):
    print(('skipping: ' if skip else 'running: ') + why)
    p = os.environ.get('GITHUB_OUTPUT')
    if p:
        with open(p, 'a', encoding='utf-8') as f:
            f.write('skip=%s\n' % ('true' if skip else 'false'))
    sys.exit(0)


job = sys.argv[1] if len(sys.argv) > 1 else ''
try:
    hours = float(sys.argv[2]) if len(sys.argv) > 2 else 6
except ValueError:
    hours = 6
if not job:
    out(False, 'no job name given')
if os.environ.get('GITHUB_EVENT_NAME', '') != 'schedule':
    out(False, 'started by hand or by the watcher (%s), always runs' % (os.environ.get('GITHUB_EVENT_NAME') or 'local'))
tok = os.environ.get('GITHUB_TOKEN', '').strip(); repo = os.environ.get('GITHUB_REPOSITORY', '').strip()
if not tok or not repo:
    out(False, 'no GitHub token in the environment')
d = tempfile.mkdtemp(prefix='ukwr-guard-')
r = subprocess.run(['git', 'clone', '-q', '--depth', '1', '--branch', 'status', '--single-branch',
                    'https://x-access-token:%s@github.com/%s.git' % (tok, repo), d], capture_output=True, text=True)
if r.returncode:
    out(False, 'status branch could not be read')
p = os.path.join(d, 'status', job + '.json')
if not os.path.exists(p):
    out(False, 'no status row yet for ' + job)
try:
    row = json.load(open(p, encoding='utf-8'))
    ran = row.get('ran_at') or ''
    t = datetime.datetime.fromisoformat(ran.replace('Z', '+00:00'))
    if t.tzinfo is None: t = t.replace(tzinfo=datetime.timezone.utc)
    age = (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds() / 3600
except Exception as e:
    out(False, 'status row could not be read (%s)' % str(e)[:60])
if row.get('result') in ('ok', 'findings', 'baseline', 'heads-up') and 0 <= age < hours:
    out(True, '%s already finished %.1f hours ago (%s, %s); the next timetabled run is wanted, this one is a repeat' % (job, age, ran, row.get('result')))
out(False, '%s last finished %.1f hours ago (%s)' % (job, age, row.get('result')))
