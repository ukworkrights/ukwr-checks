#!/usr/bin/env python3
"""UKWR check registry reader (10 Dec 2026, single source plan step 3a, the owner's yes).

The ONE way the scripts read tools/ukwr-checks-registry.json, the one list of checks. Before it, the names, title prefixes,
who wakes whom, the "What happens next" words and the timetables were typed in 7 to 9 places, and on 9 Dec one copy said
"Claude has been asked" while another knew nobody was.

    import ukwr_registry as R
    R.check('page-watch')        # the whole entry (a dict), or None
    R.prefix('page-watch')       # 'Page watch' (the job id itself for a job the registry does not know)
    R.ids('rerun_after_build')   # ids whose flag is true, in registry order
    R.wakers('A', 'notify')      # ids whose finding ukwr-notify.py wakes task A for
    R.next_words(job, heads_up)  # the What happens next line of a finding issue
    R.backup_wake(ready)         # the backup wake (loose ends sweep, tools/ukwr-finding.py chase): {id: (prefix, task)} for the tasks whose secrets are set
    R.cost_wakes()               # the cost bars: {id: [task names]}
    R.carry()                    # the status writer: {id: prefix} for carried findings

It only reads. Task names come from tools/ukwr_wake.py (the one place that knows the tasks)."""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, 'ukwr-checks-registry.json')
FIELDS = ('id', 'name', 'prefix', 'workflow', 'repo', 'crons', 'guard_mode', 'guard_hours', 'due_days', 'max', 'when', 'grace',
          'quiet', 'pc', 'issue', 'wakes', 'woken_by', 'baseline', 'carry', 'waiting_list', 'self_report', 'keeps_state',
          'rerun_after_build', 'clean_closes', 'next', 'chat', 'say')
_cache = {}


def load(path=None):
    p = path or os.environ.get('UKWR_REGISTRY') or PATH
    if p not in _cache:
        with open(p, encoding='utf-8') as f: _cache[p] = json.load(f)
    return _cache[p]


def checks():
    return load()['checks']


def check(job):
    return next((c for c in checks() if c['id'] == job), None)


def other_job(job_or_workflow):
    return next((j for j in load()['other_jobs'] if job_or_workflow in (j['id'], j.get('workflow'))), None)


def prefix(job):
    c = check(job)
    return c['prefix'] if c else job


def ids(flag):
    return [c['id'] for c in checks() if c.get(flag)]


def prefixes(flag='issue'):
    """{id: prefix} for the checks with this flag, in registry order (default: those that open a finding issue)."""
    return {c['id']: c['prefix'] for c in checks() if c.get(flag)}


def wakers(task, by='notify'):
    return [c['id'] for c in checks() if task in c['wakes'] and c['woken_by'] == by]


def has_baseline(job):
    c = check(job)
    return bool(c and c.get('baseline'))


def next_words(job, heads_up=False):
    c = check(job)
    if c is None:
        return load()['notify_words']['unknown_next'].replace('{job}', job.replace('-', ' '))
    if heads_up and c.get('next_heads_up'): return c['next_heads_up']
    return c['next']


def notify_word(key):
    return load()['notify_words'][key]


def task_name(task):
    import sys
    sys.path.insert(0, HERE)
    import ukwr_wake
    return ukwr_wake.TASKS[task][2]


def backup_wake(ready=None):
    """the backup wake table (10 Dec 2026: run by the loose ends sweep through tools/ukwr-finding.py chase; was watch the watcher): {id: (prefix, task)} for findings ukwr-notify.py wakes task A or C for,
    left out when that task's secrets are not set (ready(task) False)."""
    out = {}
    for task in ('A', 'C'):
        if ready is not None and not ready(task): continue
        for c in checks():
            if task in c['wakes'] and c['woken_by'] == 'notify': out[c['id']] = (c['prefix'], task)
    return out


def cost_wakes():
    """The cost bars: {id: [task names]} for the checks whose finding wakes a findings task (A or C). The inbox look's own
    wake is left out: the inbox task is watched by tools/ukwr-claude-tasks.json."""
    return {c['id']: [task_name(t) for t in c['wakes'] if t in ('A', 'C')] for c in checks() if any(t in ('A', 'C') for t in c['wakes'])}


def carry():
    return prefixes('carry')


def guard_hours(job, runs=False):
    """The slot guard hours for a job (status mode) or a workflow file (runs mode), or None when the registry has none."""
    for c in checks() + load()['other_jobs']:
        if c.get('guard_hours') is None: continue
        if runs and c.get('guard_mode') == 'runs' and c.get('workflow') == job: return float(c['guard_hours'])
        if not runs and c.get('guard_mode') == 'status' and c['id'] == job: return float(c['guard_hours'])
    return None


def due_days(job):
    """The "due again" days a check's status row carries (tools/ukwr-status-save.sh DUE_DAYS), or None."""
    c = check(job)
    return None if not c or c.get('due_days') is None else c['due_days']


if __name__ == '__main__':
    # 10 Dec 2026 (single source plan step 10): the shared check workflow (.github/workflows/ukwr-check-run.yml) asks here
    # for a check's slot guard hours and due days, so they are written once, in the registry. Prints nothing when none.
    if len(sys.argv) == 3 and sys.argv[1] in ('guard', 'due'):
        if not check(sys.argv[2]): print('registry: no check called %s' % sys.argv[2], file=sys.stderr); sys.exit(2)
        v = guard_hours(sys.argv[2]) if sys.argv[1] == 'guard' else due_days(sys.argv[2])
        print('' if v is None else ('%g' % v)); sys.exit(0)
    r = load()
    print('registry: %d checks, %d other jobs' % (len(r['checks']), len(r['other_jobs'])))
