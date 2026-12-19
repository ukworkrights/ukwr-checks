#!/usr/bin/env python3
"""UKWR slot guard test (6 Dec 2026, five reviews list B4 and B6). Offline: the guard is given a time, a status folder, a
workflow file and a run list through its test switches. Also checks the "due again by" grace and that every guarded
workflow keeps its save step behind the guard. Run by the smoke test.
Usage: ukwr-slot-guard-test.py        (exit 0 = all passed)"""
import os, sys, json, glob, re, subprocess, tempfile, shutil, datetime

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
WF = os.path.join(ROOT, '.github', 'workflows')
fails = []
def check(name, cond, extra=''):
    print(('ok   ' if cond else 'FAIL ') + name + (' ' + str(extra) if extra and not cond else ''))
    if not cond: fails.append(name)

tmp = tempfile.mkdtemp(prefix='ukwr-guard-test-')
def sg_mod():
    import importlib.util
    sp = importlib.util.spec_from_file_location('ukwr_slot_guard_cases', os.path.join(HERE, 'ukwr-slot-guard.py'))
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
# 9 Dec 2026: the page watch now runs every 2 hours and the quote check every day, so the timetable tests below use fixed
# copies of the old timetables (daily 05:47; Mondays and Thursdays 09:41) instead of the live workflow files.
PW_FIX = os.path.join(tmp, 'fixture-page-watch.yml'); open(PW_FIX, 'w').write("on:\n  schedule:\n    - cron: '47 5 */1 * *'\n")
QC_FIX = os.path.join(tmp, 'fixture-quote-check.yml'); open(QC_FIX, 'w').write("on:\n  schedule:\n    - cron: '41 9 * */1 1,4'\n")
def guard(args, now, event='schedule', row=None, wf=PW_FIX, runs=None, run_id='900'):
    st = tempfile.mkdtemp(dir=tmp); os.makedirs(os.path.join(st, 'status'))
    if row is not None:
        json.dump(row, open(os.path.join(st, 'status', args[-2] + '.json'), 'w'))
    outp = os.path.join(st, 'out.txt'); open(outp, 'w').close()
    env = dict(os.environ, GITHUB_EVENT_NAME=event, GITHUB_OUTPUT=outp, UKWR_GUARD_NOW=now, UKWR_GUARD_STATUS_DIR=st,
               UKWR_GUARD_WORKFLOW=os.path.join(WF, wf), GITHUB_RUN_ID=run_id, GITHUB_TOKEN='', GITHUB_REPOSITORY='')
    if runs is not None:
        rp = os.path.join(st, 'runs.json'); json.dump({'workflow_runs': runs}, open(rp, 'w')); env['UKWR_GUARD_RUNS'] = rp
    r = subprocess.run([sys.executable, os.path.join(HERE, 'ukwr-slot-guard.py')] + args, capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, open(outp).read().strip(), r.stdout.strip()
ok = lambda ran: {'job': 'x', 'ran_at': ran, 'result': 'ok'}

try:
    # page watch is timetabled for 05:47 UTC every day
    rc, o, log = guard(['page-watch', '13'], '2026-12-05T14:42:00+00:00', row=ok('2026-12-05T07:20:00+00:00'))
    check('GitHub\'s late run (14:42) after the watcher\'s run finished at 07:20 is skipped', rc == 0 and o == 'skip=true', log)
    rc, o, log = guard(['page-watch', '13'], '2026-12-06T05:48:00+00:00', row=ok('2026-12-05T19:00:00+00:00'))
    check('an on-time run the morning after an evening hand run is NOT skipped (no missed day)', o == 'skip=false' and 'before this run' in log, log)
# 9 Dec 2026: a run delivered over 13 hours late is still a repeat when the check finished after its timetabled time
    rc, o, log = guard(['page-watch', '13'], '2026-12-06T00:21:00+00:00', row=ok('2026-12-05T07:20:00+00:00'))
    check('a run 18 hours late, after the check already finished for that time, is skipped', o == 'skip=true', log)
    DL_FIX = os.path.join(tmp, 'fixture-dated-lines.yml'); open(DL_FIX, 'w').write("on:\n  schedule:\n    - cron: '7 6 * * *'\n")
    rc, o, log = guard(['dated-lines', '13'], '2026-12-09T20:43:00+00:00', wf=DL_FIX, row={'ran_at': '2026-12-09T06:35:00+00:00', 'result': 'findings'})
    check('9 Dec 2026: the dates check delivered at 20:43 after the 06:35 run is skipped', o == 'skip=true', log)
    rc, o, log = guard(['dated-lines', '13'], '2026-12-10T06:09:00+00:00', wf=DL_FIX, row={'ran_at': '2026-12-09T06:35:00+00:00', 'result': 'findings'})
    check('the next day\'s own dates check still runs', o == 'skip=false', log)
    rc, o, log = guard(['dated-lines', '13'], '2026-12-09T20:43:00+00:00', wf='no-such-file.yml', row={'ran_at': '2026-12-09T06:35:00+00:00', 'result': 'findings'})
    check('timetable not read and over 13 hours: runs', o == 'skip=false', log)
    rc, o, log = guard(['page-watch', '13'], '2026-12-05T14:42:00+00:00', row={'ran_at': '2026-12-05T07:20:00+00:00', 'result': 'failed'})
    check('a failed last run never makes a skip', o == 'skip=false', log)
    rc, o, log = guard(['page-watch', '13'], '2026-12-05T14:42:00+00:00')
    check('no status row yet: runs', o == 'skip=false', log)
    rc, o, log = guard(['page-watch', '13'], '2026-12-05T14:42:00+00:00', event='workflow_dispatch', row=ok('2026-12-05T07:20:00+00:00'))
    check('a hand or watcher run always runs', o == 'skip=false', log)
    rc, o, log = guard(['page-watch', '13'], '2026-12-05T14:42:00+00:00', row=ok('2026-12-05T07:20:00+00:00'), wf='no-such-file.yml')
    check('timetable not read: the hours test alone decides', o == 'skip=true' and 'timetable not read' in log, log)
    # the quote check: Mondays and Thursdays 09:41 ('41 9 * */1 1,4')
    rc, o, log = guard(['quote-check', '13'], '2026-12-07T18:00:00+00:00', row=ok('2026-12-07T11:30:00+00:00'), wf=QC_FIX)
    check('quote check: Monday\'s late run after Monday\'s finish is skipped, and the time is read as Monday 09:41', o == 'skip=true' and '2026-12-07 09:41' in log, log)
    # 7 Dec 2026: a re-check after a fix (only the flagged sources) never stands in for the full timetabled run
    rc, o, log = guard(['quote-check', '13'], '2026-12-07T18:00:00+00:00', wf=QC_FIX,
                       row={'ran_at': '2026-12-07T13:40:00+00:00', 'result': 'ok', 'recheck': True, 'last_full_run_at': '2026-12-06T23:00:00+00:00'})
    check('quote check: a re-check after a fix does not make Monday\'s late full run skip', o == 'skip=false', log)
    rc, o, log = guard(['quote-check', '13'], '2026-12-07T18:00:00+00:00', wf=QC_FIX,
                       row={'ran_at': '2026-12-07T13:40:00+00:00', 'result': 'ok', 'recheck': True, 'last_full_run_at': '2026-12-07T11:30:00+00:00'})
    check('quote check: a re-check after Monday\'s full run still lets the full run count', o == 'skip=true', log)
    # the records wake asks the run list (Mondays 07:52)
    run = lambda i, at, c='success': {'id': i, 'created_at': at, 'conclusion': c}
    rc, o, log = guard(['--runs', 'ukwr-records-wake.yml', '24'], '2026-12-07T16:00:00+00:00', wf='ukwr-records-wake.yml', runs=[run(900, '2026-12-07T16:00:00Z'), run(899, '2026-12-07T08:12:00Z')])
    check('records wake: GitHub\'s late Monday run after the watcher\'s 08:12 run is skipped', o == 'skip=true', log)
    rc, o, log = guard(['--runs', 'ukwr-records-wake.yml', '24'], '2026-12-07T07:53:00+00:00', wf='ukwr-records-wake.yml', runs=[run(900, '2026-12-07T07:53:00Z'), run(898, '2026-12-06T20:00:00Z')])
    check('records wake: a hand run on Sunday evening does not make Monday\'s own run skip', o == 'skip=false', log)
    rc, o, log = guard(['--runs', 'ukwr-records-wake.yml', '24'], '2026-12-07T16:00:00+00:00', wf='ukwr-records-wake.yml', runs=[run(900, '2026-12-07T16:00:00Z'), run(899, '2026-12-07T08:12:00Z', 'failure')])
    check('records wake: a failed earlier run does not make a skip', o == 'skip=false', log)

    # "due again by": one cycle plus at most 6 hours
    for due, want in (('1', 30.0), ('7', 174.0), ('0.05', 2.4)):
        st = tempfile.mkdtemp(dir=tmp)
        subprocess.run([sys.executable, os.path.join(HERE, 'ukwr-status-write.py'), 'page-watch', '/tmp/ukwr-no-report', st, '1', 'local', due, 'test'],
                       capture_output=True, text=True, env=dict(os.environ, UKWR_FAIL_WHY='guard test'), timeout=60)
        r = json.load(open(os.path.join(st, 'status', 'page-watch.json')))
        h = (datetime.datetime.fromisoformat(r['due_again_by']) - datetime.datetime.fromisoformat(r['ran_at'])).total_seconds() / 3600
        check('due again by for a %s-day check is %.1f hours after the run' % (due, want), abs(h - want) < 0.01, h)

    # the workflows
    # 10 Dec 2026 (single source plan step 10): ten plain checks call the shared .github/workflows/ukwr-check-run.yml, which
    # runs the guard with the hours the registry gives the check (none for site up). A caller counts as guarded when the
    # registry gives its check hours; its window is checked against its own timetable just as before.
    SHARED = os.path.join(WF, 'ukwr-check-run.yml')
    sys.path.insert(0, HERE); import ukwr_registry
    def caller_job(s):
        m = re.search(r'uses: \./\.github/workflows/ukwr-check-run\.yml[\s\S]*?\n      job: (\S+)', s)
        return m.group(1) if m else None
    own, callers = [], []
    for p in sorted(glob.glob(os.path.join(WF, 'ukwr-*.yml'))):
        if p == SHARED: continue
        s = open(p, encoding='utf-8').read(); j = caller_job(s)
        if j and ukwr_registry.guard_hours(j) is not None: callers.append((p, j))
        elif 'id: guard' in s: own.append(p)
    check('15 workflows carry the guard (own copy or the shared steps)', len(own) + len(callers) == 15, (len(own), len(callers)))
    for p in own + [c[0] for c in callers] + [SHARED]:
        s = open(p, encoding='utf-8').read(); n = os.path.basename(p)
        if p != SHARED:
            j = dict(callers).get(p)
            if j: hrs = ukwr_registry.guard_hours(j)
            else:
                m = re.search(r'ukwr-slot-guard\.py (?:--runs )?\S+ (\d+)', s); hrs = m and int(m.group(1))
            cr = re.findall(r"cron:\s*'([^']+)'", s)[0].split()
            weekly = cr[4] not in ('*',) and ',' not in cr[4]
            check('%s: window is %s hours' % (n, '24' if weekly else '13'), hrs is not None and int(hrs) == (24 if weekly else 13), hrs)
            if j: continue
        # 19 Dec 2026: a workflow split into jobs (page watch: prep, then four read parts, then join) is checked job by job: the
        # guard's own job step by step, and every later job must wait on the guard as a whole (needs.prep.outputs.skip).
        jobs_ = re.split(r'(?m)^(?=  [a-z][a-z0-9_-]*:\s*$)', s.split('\njobs:\n', 1)[1])
        gj = [x for x in jobs_ if 'id: guard' in x][0]
        later = jobs_[jobs_.index(gj) + 1:]
        check('%s: every later job waits on the guard' % n, all("needs.prep.outputs.skip != 'true'" in x.split('\n    steps:\n', 1)[0] for x in later), [x.split(':', 1)[0].strip() for x in later])
        steps = re.split(r'(?m)^(?=      - )', gj.split('\n    steps:\n', 1)[1])
        after = steps[[i for i, b in enumerate(steps) if 'id: guard' in b][0] + 1:]
        bare = [b.split('\n', 1)[0] for b in after if "steps.guard.outputs.skip != 'true'" not in b and 'steps.fp.outcome' not in b]
        check('%s: every step after the guard waits on it (a skipped run saves no row)' % n, not bare, bare)
        check('%s: no bare "if: always()" left' % n, not re.search(r'(?m)^\s+if: always\(\)\s*$', s.split('id: guard', 1)[1]))
    check('shared steps: the guard takes its hours from the registry', 'tools/ukwr_registry.py guard "$JOB"' in open(SHARED).read())

    # 10 Dec 2026 (single source plan step 10): THE cron cases. The Netlify watcher's reader (netlify/lib/ukwr-checks-start.js
    # on the site) is tested against the same file by the site's own test.
    cc = json.load(open(os.path.join(HERE, 'ukwr-cron-cases.json'), encoding='utf-8'))
    G = sg_mod()
    wrong = []
    for c in cc['cases']:
        t = G.last_slot([c['cron']], datetime.datetime.fromisoformat(c['before'].replace('Z', '+00:00')))
        got = t.isoformat().replace('+00:00', 'Z') if t else None
        if got != c['last']: wrong.append((c['cron'], c['before'], got, c['last']))
    check('cron cases: all %d give the agreed newest slot' % len(cc['cases']), not wrong and len(cc['cases']) >= 100, wrong[:3])
    refused = []
    for b in cc['bad']:
        try: G.parse_cron(b)
        except ValueError: refused.append(b)
    check('cron cases: all %d bad lines are refused' % len(cc['bad']), len(refused) == len(cc['bad']), sorted(set(cc['bad']) - set(refused)))
    reg_crons = {x for c in ukwr_registry.load()['checks'] + ukwr_registry.load()['other_jobs'] for x in (c.get('crons') or [])}
    check('cron cases: every timetable in the registry has cases', reg_crons <= {c['cron'] for c in cc['cases']}, sorted(reg_crons - {c['cron'] for c in cc['cases']}))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print('%d failed' % len(fails) if fails else 'all passed')
sys.exit(1 if fails else 0)
