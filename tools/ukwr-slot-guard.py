#!/usr/bin/env python3
"""UKWR slot guard (5 Dec 2026, fix plan step 11c, the owner's yes 5 Dec 2026). Most daily checks were running twice: the
Netlify watcher starts a check when GitHub's timetable is late, and then GitHub's own timetabled run arrives as well. Each
extra run reads thousands of official pages again for nothing. This guard runs first in a TIMETABLED run (schedule event):
it reads the check's own status row on the "status" branch and, if the check already finished within the last HOURS hours
with a usable result, tells the workflow to skip the rest. A run started by hand or by the watcher (workflow_dispatch) is
never skipped: it is wanted. It writes nothing anywhere.

6 Dec 2026 (five reviews list B4 and B6, the owner's yes): two changes.
1. The run is skipped only if the check finished AT OR AFTER the newest time on this workflow's own timetable (and within
   HOURS). GitHub delivers timetabled runs 9 to 18 hours late, so the workflows now pass 13 hours (was 6). The timetable
   test is what keeps a longer window safe: a check run by hand the evening before can no longer make the next morning's
   own on-time run skip, so a missed day cannot show as done. If the timetable cannot be read, only the hours test is used.
2. A second way of asking, for wake workflows that write no status row (the records wake):
   ukwr-slot-guard.py --runs WORKFLOW_FILE HOURS skips when another run of that workflow already ended "success" at or
   after the newest timetabled time (and within HOURS).

9 Dec 2026 (the owner's yes, "no more surprises"): GitHub delivered the 06:07 dates check at 20:43, 14.6 hours late and past
the 13-hour window, so it ran again after the watcher's 06:30 run, raised the same dated line a second time and woke Claude
a second time. When the timetable can be read, the timetable test now decides alone: a check that finished at or after the
newest timetabled time has done that time's run, however late GitHub's own run turns up. HOURS is used only when the
timetable cannot be read.

10 Dec 2026 (single source plan step 3a): HOURS comes from the one list of checks, tools/ukwr-checks-registry.json
("guard_hours"). The number in the workflow is only used for a job the registry does not know, or if the registry cannot be
read; tools/ukwr-registry-test.py fails if the two ever differ.

Usage: ukwr-slot-guard.py JOB HOURS
       ukwr-slot-guard.py --runs WORKFLOW_FILE HOURS
Reads: GITHUB_EVENT_NAME, GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_OUTPUT, GITHUB_WORKFLOW_REF, GITHUB_RUN_ID (set by Actions).
Tests only: UKWR_GUARD_NOW (a time), UKWR_GUARD_STATUS_DIR (a folder holding status/JOB.json), UKWR_GUARD_WORKFLOW (a
workflow file), UKWR_GUARD_RUNS (a file holding GitHub's run list answer).
Writes skip=true or skip=false to GITHUB_OUTPUT and prints one line. Exit 0 always (a guard that fails never stops a check).
"""
import sys, os, re, json, datetime, subprocess, tempfile, urllib.request

UTC = datetime.timezone.utc


def out(skip, why):
    print(('skipping: ' if skip else 'running: ') + why)
    p = os.environ.get('GITHUB_OUTPUT')
    if p:
        with open(p, 'a', encoding='utf-8') as f:
            f.write('skip=%s\n' % ('true' if skip else 'false'))
    sys.exit(0)


# ── a small cron reader (5 fields, UTC, like GitHub): *, */n, a, a-b, a-b/n, lists. Same rules as the Netlify watcher's. ──
def _field(spec, lo, hi):
    s = set()
    for part in str(spec).split(','):
        m = re.match(r'^(\*|(\d+)(?:-(\d+))?)(?:/(\d+))?$', part.strip())
        if not m: raise ValueError('bad cron part ' + part)
        a, b = lo, hi
        if m.group(1) != '*':
            a = int(m.group(2)); b = int(m.group(3)) if m.group(3) is not None else (hi if m.group(4) else a)
        step = int(m.group(4)) if m.group(4) else 1
        if step < 1 or a < lo or b > hi or a > b: raise ValueError('bad cron part ' + part)
        s.update(range(a, b + 1, step))
    return s


def parse_cron(expr):
    f = str(expr).split()
    if len(f) != 5: raise ValueError('bad cron ' + expr)
    dow = _field(f[4], 0, 7)
    if 7 in dow: dow.add(0)
    return {'min': _field(f[0], 0, 59), 'hour': _field(f[1], 0, 23), 'dom': _field(f[2], 1, 31), 'mon': _field(f[3], 1, 12),
            'dow': dow, 'dom_any': f[2][0] == '*', 'dow_any': f[4][0] == '*'}


def _matches(c, d):
    if d.minute not in c['min'] or d.hour not in c['hour'] or d.month not in c['mon']: return False
    dm = d.day in c['dom']; dw = ((d.weekday() + 1) % 7) in c['dow']      # cron: Sunday = 0
    if c['dom_any'] and c['dow_any']: return True
    if c['dom_any']: return dw
    if c['dow_any']: return dm
    return dm or dw


def last_slot(crons, before, look_back_min=8 * 24 * 60):
    """The newest timetabled time at or before `before`, over every cron line given, or None."""
    cs = []
    for x in crons:
        try: cs.append(parse_cron(x))
        except ValueError: pass
    if not cs: return None
    t = before.replace(second=0, microsecond=0)
    for _ in range(look_back_min + 1):
        if any(_matches(c, t) for c in cs): return t
        t -= datetime.timedelta(minutes=1)
    return None


def crons_in(yml):
    return [m.group(1).strip() for m in re.finditer(r'''^\s*-\s*cron:\s*['"]([^'"]+)['"]''', yml, re.M)]


def registry_hours(job, runs=False):
    """The slot guard hours the registry gives this job (or, in --runs mode, this workflow file), or None."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ukwr_registry
        return ukwr_registry.guard_hours(job, runs=runs)
    except Exception:
        return None


def workflow_file():
    p = os.environ.get('UKWR_GUARD_WORKFLOW', '').strip()
    if p: return p
    m = re.search(r'(\.github/workflows/[^@]+)@', os.environ.get('GITHUB_WORKFLOW_REF', ''))
    return m.group(1) if m else ''


def when(text):
    t = datetime.datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def main():
    args = sys.argv[1:]
    runs_mode = bool(args) and args[0] == '--runs'
    if runs_mode: args = args[1:]
    job = args[0] if args else ''
    try: hours = float(args[1]) if len(args) > 1 else 13
    except ValueError: hours = 13
    reg_h = registry_hours(job, runs=runs_mode) if job else None
    if reg_h is not None: hours = reg_h
    if not job:
        out(False, 'no job name given')
    if os.environ.get('GITHUB_EVENT_NAME', '') != 'schedule':
        out(False, 'started by hand or by the watcher (%s), always runs' % (os.environ.get('GITHUB_EVENT_NAME') or 'local'))
    now = when(os.environ['UKWR_GUARD_NOW']) if os.environ.get('UKWR_GUARD_NOW') else datetime.datetime.now(UTC)

    # the newest time on this workflow's own timetable (None = could not be read: the hours test alone decides)
    slot = None
    try:
        wf = workflow_file()
        if wf and os.path.exists(wf):
            slot = last_slot(crons_in(open(wf, encoding='utf-8').read()), now)
    except Exception:
        slot = None
    slot_words = (', timetabled for %s' % slot.strftime('%Y-%m-%d %H:%M')) if slot else ', timetable not read'

    tok = os.environ.get('GITHUB_TOKEN', '').strip(); repo = os.environ.get('GITHUB_REPOSITORY', '').strip()

    if runs_mode:
        try:
            if os.environ.get('UKWR_GUARD_RUNS'):
                data = json.load(open(os.environ['UKWR_GUARD_RUNS'], encoding='utf-8'))
            else:
                if not tok or not repo: out(False, 'no GitHub token in the environment')
                rq = urllib.request.Request('https://api.github.com/repos/%s/actions/workflows/%s/runs?status=success&per_page=10' % (repo, job),
                                            headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json', 'User-Agent': 'ukwr-slot-guard'})
                with urllib.request.urlopen(rq, timeout=30) as r: data = json.load(r)
            me = str(os.environ.get('GITHUB_RUN_ID', ''))
            for r in data.get('workflow_runs') or []:
                if str(r.get('id')) == me or r.get('conclusion') != 'success': continue
                t = when(r.get('created_at'))
                age = (now - t).total_seconds() / 3600
                # 9 Dec 2026: with the timetable read, the timetable test alone decides (see the note in the docstring)
                if age >= 0 and ((slot is not None and t >= slot - datetime.timedelta(minutes=1)) or (slot is None and age < hours)):
                    out(True, '%s already ran %.1f hours ago (%s)%s; this one is a repeat' % (job, age, r.get('created_at'), slot_words))
        except SystemExit:
            raise
        except Exception as e:
            out(False, 'run list could not be read (%s)' % str(e)[:60])
        out(False, 'no earlier run of %s for this time%s' % (job, slot_words))

    d = os.environ.get('UKWR_GUARD_STATUS_DIR', '').strip()
    if not d:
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
        # 7 Dec 2026 (owner's yes): a quote check RE-CHECK after a fix went live reads only the flagged sources, so it never
        # stands in for a full timetabled run. Its row keeps the last full run's time in last_full_run_at.
        ran = (row.get('last_full_run_at') if row.get('recheck') else '') or row.get('ran_at') or ''
        t = when(ran)
        age = (now - t).total_seconds() / 3600
    except Exception as e:
        out(False, 'status row could not be read (%s)' % str(e)[:60])
    usable = row.get('result') in ('ok', 'findings', 'baseline', 'heads-up')
    if usable and age >= 0 and slot is not None and t < slot:
        out(False, '%s last finished %.1f hours ago (%s), before this run\'s own time%s: this run is the one for that time' % (job, age, ran, slot_words))
    # 9 Dec 2026: with the timetable read, a finish at or after the newest timetabled time makes this run a repeat however late
    # GitHub delivers it; the hours test is only for when the timetable cannot be read.
    if usable and age >= 0 and (slot is not None or age < hours):
        out(True, '%s already finished %.1f hours ago (%s, %s)%s; the next timetabled run is wanted, this one is a repeat' % (job, age, ran, row.get('result'), slot_words))
    out(False, '%s last finished %.1f hours ago (%s)%s' % (job, age, row.get('result'), slot_words))


if __name__ == '__main__':
    main()
