#!/usr/bin/env python3
"""Test for the check registry (10 Dec 2026, single source plan step 3a). Sends nothing anywhere.

1. PINNED BEHAVIOUR. tools/ukwr-registry-pin.json was written from the code BEFORE the registry existed (--pin). Every run
   compares today's code with it: the issue title and body ukwr-notify.py writes for each check, who it wakes and with
   what text, what it prints; loose ends' names, RERUN and CLEAN_CLOSES; watch the watcher's backup wake table; the
   status writer's job lists; the cost bars' wakes. The only differences allowed are the drift fixes listed in ALLOWED.
2. THE REGISTRY AND THE WORKFLOWS AGREE. GitHub needs each timetable written in its workflow file, so this test is what
   keeps the workflow cron lines, the slot guard hours and the "due again" days equal to tools/ukwr-checks-registry.json.
3. NO COPIES LEFT. The files that read the registry no longer hold their own table.

Usage: ukwr-registry-test.py          (the test)
       ukwr-registry-test.py --pin    (write the pin file from the code as it is now: only before a deliberate change)
"""
import json, os, re, subprocess, sys, tempfile, shutil, glob, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
PIN = os.path.join(HERE, 'ukwr-registry-pin.json')
P = F = 0
def check(name, ok, why=''):
    global P, F
    if ok: P += 1; print('ok  ', name)
    else: F += 1; print('FAIL', name, str(why)[:600])

sys.path.insert(0, HERE)
import ukwr_wake
URL_A = ukwr_wake.URL_START + 'trig_a/fire'      # built from the wake helper, so this file holds no task address of its own
URL_C = ukwr_wake.URL_START + 'trig_c/fire'

# Runs ukwr-notify.py with GitHub answered by a stand-in: no open or closed issues; a new issue is recorded, not sent.
RUNNER = r'''
import sys, json, io, urllib.request, runpy
posts = []
class R(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
def fake(rq, timeout=None):
    url = rq.full_url if hasattr(rq, 'full_url') else str(rq)
    data = rq.data if hasattr(rq, 'data') else None
    if data is not None:
        posts.append({'path': url.split('/repos/', 1)[-1].split('/', 2)[-1], 'data': json.loads(data.decode())})
        return R(json.dumps({'html_url': 'https://github.com/test/issues/1', 'number': 1}).encode())
    return R(b'[]')
urllib.request.urlopen = fake
out = sys.argv[1]; sys.argv = sys.argv[2:]
try:
    runpy.run_path(sys.argv[0], run_name='__main__')
except SystemExit:
    pass
json.dump(posts, open(out + '.posts', 'w'))
'''

CASES = [   # (case name, job, status row counts and fields, report-latest.json)
    ('page-watch', 'page-watch', {'result': 'findings', 'counts': {'changed': 2, 'gone': 1, 'with_lost_boxes': 1, 'read': 4000, 'pages': 4100, 'unread': 3}},
     {'changed': [{'url': 'https://www.gov.uk/a', 'boxes_no_longer_on_page': [['guide-a.html', 'Our words']]}], 'gone': [{'url': 'https://www.gov.uk/b'}]}),
    ('govuk-quick', 'govuk-quick', {'result': 'findings', 'counts': {'changed': 1, 'gone': 0, 'our_pages_changed': 1, 'since': '2026-12-10T10:00:00Z', 'boxes_checked': 4}},
     {'box_check': {'changed': [{'url': 'https://www.gov.uk/c', 'guide': 'guide-c.html', 'ours': 'Box words'}], 'gone': []}}),
    ('quote-check', 'quote-check', {'result': 'findings', 'counts': {'changed': 3, 'gone': 0, 'checked': 36000, 'ok': 35997, 'changed_pages': 2}},
     {'changed': [{'url': 'https://www.gov.uk/d', 'guide': 'guide-d.html', 'ours': 'Quoted', 'now': 'Now'}]}),
    ('quote-check heads-up', 'quote-check', {'result': 'heads-up', 'why': '9 boxes on www.sssc.uk.com have not been checked since 2026-11-25', 'counts': {'changed': 0, 'gone': 0}}, {}),
    ('quote-check not on linked page', 'quote-check', {'result': 'findings', 'why': '2 boxes newly found', 'counts': {'changed': 0, 'gone': 0, 'new_not_on_linked_page': 2}},
     {'not_on_linked_page': [{'url': 'https://www.gov.uk/e', 'guide': 'guide-e.html', 'ours': 'Words'}]}),
    ('site-up', 'site-up', {'result': 'findings', 'why': 'down twice in a row: /', 'counts': {'failed_now': 1}}, {}),
    ('site-links', 'site-links', {'result': 'findings', 'counts': {'changed': 2, 'pages': 900, 'links_checked': 9000, 'pdfs_checked': 400, 'pages_bad': 1, 'broken': 1, 'broken_pdfs': 0}},
     {'pagesBad': [{'url': 'https://ukworkrights.co.uk/x.html'}], 'broken': [{'url': 'https://ukworkrights.co.uk/y.html'}]}),
    ('site-seo', 'site-seo', {'result': 'findings', 'counts': {'issues': 2, 'pages': 900, 'cert_days_left': 60}}, {'issues': [{'url': 'https://ukworkrights.co.uk/z.html', 'detail': 'two h1'}]}),
    ('law-box-check', 'law-box-check', {'result': 'findings', 'counts': {'changed': 1, 'boxes': 12000, 'links': 3000, 'checked_tonight': 300, 'open': 4, 'kinds': {'not_in_force': 1}}},
     {'new': [{'url': 'https://www.legislation.gov.uk/ukpga/1996/18/section/1', 'key': 'k1', 'detail': 'not in force'}]}),
    ('law-box-check baseline', 'law-box-check', {'result': 'findings', 'counts': {'changed': 1, 'baseline': True, 'kinds': {}}}, {'new': [{'url': 'https://www.legislation.gov.uk/x', 'key': 'k2'}]}),
    ('site-pages', 'site-pages', {'result': 'findings', 'counts': {'changed': 1, 'pages': 900, 'open': 2, 'kinds': {'dead_end': 1}}},
     {'new': [{'page': 'guide-f.html', 'key': 'dead_end|guide-f', 'detail': 'no help link'}]}),
    ('whole-passage', 'whole-passage', {'result': 'findings', 'counts': {'changed': 1, 'lists': 3, 'paragraphs': 2, 'long_lists': 1, 'complete': 5000, 'headings': 5100}},
     {'new': [{'url': 'https://www.gov.uk/g', 'key': 'list|g'}]}),
    ('whole-passage baseline', 'whole-passage', {'result': 'findings', 'counts': {'changed': 0, 'baseline': True}}, {}),
    ('dated-lines', 'dated-lines', {'result': 'findings', 'why': '1 dated line in our quote boxes reached today', 'counts': {'today': 1, 'changed': 1}},
     {'due': [{'date': '2026-12-10', 'guide': 'guide-h.html', 'heading': 'Pay', 'url': 'https://www.gov.uk/h', 'words': 'from 10 December 2026'}]}),
    ('law-applied', 'law-applied', {'result': 'findings', 'counts': {'changed': 1, 'not_yet': 3, 'done': 0}},
     {'new': [{'name': 'Item 1', 'detail': 'applied', 'guides': ['guide-i.html'], 'url': 'https://www.legislation.gov.uk/i', 'plan': 're-quote'}], 'woken': ['task A woken (test)']}),
    ('download-watch', 'download-watch', {'result': 'findings', 'counts': {'changed': 1}},
     {'new': [{'name': 'Acas letter', 'detail': 'changed', 'page': 'https://www.acas.org.uk/x', 'new_document': 'download-watch/files/x.docx', 'new_words': 'x.txt', 'pages': ['letter-x.html'],
               'taken_out': ['old line'], 'added': ['new line']}], 'woken': ['task A woken (test)']}),
    ('inbox-look', 'inbox-look', {'result': 'findings', 'why': '2 new emails: inbox task woken', 'counts': {}}, {}),
    ('part-quote-count', 'part-quote-count', {'result': 'findings', 'why': 'a count', 'counts': {}}, {}),
    ('second-check', 'second-check', {'result': 'findings', 'why': 'shadow', 'counts': {}}, {}),
    ('coming-up', 'coming-up', {'result': 'heads-up', 'why': 'new items', 'counts': {}}, {}),
    ('ok run', 'page-watch', {'result': 'ok', 'counts': {}}, {}),
    ('quote-check re-check all clear', 'quote-check', {'result': 'ok', 'recheck': True, 'why': 'Re-checked: all clear.', 'counts': {'changed': 0, 'gone': 0}}, {}),
]


def run_notify(tmp, name, job, fields, report):
    st = os.path.join(tmp, re.sub(r'\W+', '_', name)); os.makedirs(os.path.join(st, 'status')); os.makedirs(os.path.join(st, job))
    row = dict({'job': job, 'ran_at': '2026-12-10T04:47:00+00:00', 'why': '', 'run_url': 'local', 'report': '%s/reports/2026-12-10.json' % job}, **fields)
    rp = os.path.join(st, 'status', job + '.json'); json.dump(row, open(rp, 'w'))
    # 10 Dec 2026 (single source plan step 4): each check now writes its own notice block in its report (the issue's words and
    # the lists its findings mark is made from); notify only posts it. The sample report gets the notice the check's own
    # notice_for writes, and the output must still equal the pin written before the registry and before step 4.
    c_ = __import__('ukwr_registry').check(job)
    if c_ and c_.get('script') and c_['issue']:
        import ukwr_notice
        nf = ukwr_notice.load(os.path.join(HERE, os.path.basename(c_['script'])))['notice_for']
        if nf: report = dict(report, notice=nf(job, report))
    if report: json.dump(report, open(os.path.join(st, job, 'report-latest.json'), 'w'))
    cap = os.path.join(st, 'wakes.jsonl'); outp = os.path.join(st, 'out')
    runner = os.path.join(tmp, 'runner.py')
    if not os.path.exists(runner): open(runner, 'w').write(RUNNER)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('ROUTINE_', 'ANTHROPIC', 'GROQ', 'UKWR_'))}
    env.update(GITHUB_TOKEN='test', GITHUB_REPOSITORY='ukworkrights/ukwr-checks', UKWR_WAKE_TEST_FILE=cap,
               ROUTINE_FIRE_URL=URL_A, ROUTINE_FIRE_TOKEN='tok', ROUTINE_C_URL=URL_C, ROUTINE_C_TOKEN='tok')
    r = subprocess.run([sys.executable, runner, outp, os.path.join(HERE, 'ukwr-notify.py'), job, rp], capture_output=True, text=True, env=env, timeout=120)
    posts = json.load(open(outp + '.posts')) if os.path.exists(outp + '.posts') else []
    wakes = [{'task': w['task'], 'text': w['body']['text']} for w in (json.loads(l) for l in open(cap))] if os.path.exists(cap) else []
    return {'stdout': r.stdout.strip().splitlines(), 'stderr': r.stderr.strip()[-300:], 'posts': posts, 'wakes': wakes}


def load_module(fn, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(spec)
    old = sys.argv; sys.argv = [fn]
    try: spec.loader.exec_module(m)
    finally: sys.argv = old
    return m


def crons_in(path):
    return [m.group(1).strip() for m in re.finditer(r'''^\s*-\s*cron:\s*['"]([^'"]+)['"]''', open(path, encoding='utf-8').read(), re.M)]


def guard_in(path):
    """(mode, name, hours) of the slot guard line in a workflow, or None."""
    m = re.search(r'ukwr-slot-guard\.py\s+(--runs\s+)?(\S+)(?:\s+(\d+(?:\.\d+)?))?', open(path, encoding='utf-8').read())
    if not m: return None
    return ('runs' if m.group(1) else 'status', m.group(2), float(m.group(3)) if m.group(3) else None)


def shared_job(path):
    """The check id a workflow gives the shared steps (ukwr-check-run.yml), or None when it has its own steps."""
    m = re.search(r'uses: \./\.github/workflows/ukwr-check-run\.yml[\s\S]*?\n      job: (\S+)', open(path, encoding='utf-8').read())
    return m.group(1) if m else None


def due_in(path, job):
    """The DUE_DAYS each ukwr-status-save.sh call for this job passes (a set: page watch passes 1 on both its calls)."""
    return {float(m.group(1)) for m in re.finditer(r'ukwr-status-save\.sh\s+%s\s+\S+\s+(?:"[^"]*"|\S+)\s+([\d.]+)' % re.escape(job), open(path, encoding='utf-8').read())}


def current():
    """Everything the pin covers, read from the code as it is now."""
    tmp = tempfile.mkdtemp()
    try:
        out = {'notify': {}}
        for name, job, fields, report in CASES:
            out['notify'][name] = run_notify(tmp, name, job, fields, report)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    L = load_module('ukwr-loose-ends.py', 'loose_ends_pin')
    out['loose_ends'] = {'PREFIX': L.PREFIX, 'RERUN': L.RERUN, 'CLEAN_CLOSES': list(L.CLEAN_CLOSES)}
    return out


ALLOWED = {
    # notify: the quote check's 14-day heads-up wakes nobody (only "findings" wake task A, and watch the watcher skips heads-up
    # marks), but its issue said "Claude has been asked to look at this now". It now says what the Checks tab already said.
    'quote-check heads-up': 'next words',
}


def next_line(body):
    m = re.search(r'What happens next: [^\n]*', body or '')
    return m.group(0) if m else ''


def compare(pin, now):
    for name, _, _, _ in CASES:
        a, b = pin['notify'].get(name), now['notify'].get(name)
        if a is None: check('notify %s: in the pin' % name, False, 'run --pin'); continue
        if ALLOWED.get(name) == 'next words':
            strip = lambda r: json.loads(re.sub(r'What happens next: [^"\\]*(?:\\.[^"\\]*)*', 'NEXT', json.dumps(r)))
            check('notify %s: same as before apart from the What happens next line (drift fix)' % name, strip(a) == strip(b), (a, b))
            nb = next_line((b['posts'] or [{}])[0].get('data', {}).get('body', ''))
            check('notify %s: no longer says Claude was asked' % name, nb and 'Claude has been asked' not in nb and 'no Claude task is woken' in nb, nb)
            continue
        for part in ('posts', 'wakes', 'stdout'):
            check('notify %s: same %s as before the registry' % (name, part), a[part] == b[part], {'before': a[part], 'after': b[part]})
    for k in ('PREFIX', 'RERUN', 'CLEAN_CLOSES'):
        check('loose ends %s: same as before the registry' % k, pin['loose_ends'][k] == now['loose_ends'][k], (pin['loose_ends'][k], now['loose_ends'][k]))


def main():
    if '--pin' in sys.argv:
        keep = json.load(open(PIN, encoding='utf-8')) if os.path.exists(PIN) else {}      # 10 Dec 2026: keep the step 4 pin ("step4")
        keep.update(current())
        json.dump(keep, open(PIN, 'w', encoding='utf-8'), indent=1, ensure_ascii=False, sort_keys=True)
        print('pin written:', PIN); return 0
    sys.path.insert(0, HERE)
    import ukwr_registry as R
    pin = json.load(open(PIN, encoding='utf-8'))
    compare(pin, current())

    # watch the watcher's backup wake table, the status writer's lists and the cost bars' wakes, as they were written before
    check('watch the watcher: the backup wake table is the one it had', R.backup_wake() == {
        'page-watch': ('Page watch', 'A'), 'govuk-quick': ('GOV.UK quick check', 'A'), 'quote-check': ('Quote check', 'A'),
        'whole-passage': ('Whole passage check', 'A'), 'dated-lines': ('Dates check', 'A'),
        'law-box-check': ('Law box check', 'C'), 'site-pages': ('Site pages', 'C')}, R.backup_wake())
    check('watch the watcher: a task without its secrets is left out, as before',
          R.backup_wake(ready=lambda t: t == 'C') == {'law-box-check': ('Law box check', 'C'), 'site-pages': ('Site pages', 'C')})
    # 10 Dec 2026 (single source plan step 5): the backup wake moved from watch the watcher to the loose ends sweep, which runs
    # tools/ukwr-finding.py chase; both still read the table and the baseline list from the registry.
    wtw = open(os.path.join(HERE, 'ukwr-loose-ends.py'), encoding='utf-8').read() + open(os.path.join(HERE, 'ukwr-finding.py'), encoding='utf-8').read()
    check('the backup wake reads the registry (no table of its own)', 'ukwr_registry.backup_wake(' in wtw and "('Page watch', 'A')" not in wtw)
    check('the backup wake: baseline checks come from the registry', 'ukwr_registry.has_baseline(' in wtw and "job in ('law-box-check', 'site-pages')" not in wtw)
    check('status writer: carried findings, as before', R.carry() == {'govuk-quick': 'GOV.UK quick check', 'page-watch': 'Page watch'}, R.carry())
    check('status writer: waiting list checks, as before', set(R.ids('waiting_list')) == {'govuk-quick', 'quote-check', 'page-watch'}, R.ids('waiting_list'))
    # 10 Dec 2026 (single source plan step 4): seven more checks decide their own result (verdict_for in their script, moved
    # from the status writer word for word; tools/ukwr-notice-test.py pins the rows they give).
    check('status writer: checks that write their own result: the five as before, plus the seven moved in step 4',
          set(R.ids('self_report')) == {'inbox-look', 'law-applied', 'part-quote-count', 'download-watch', 'second-check',
                                        'site-up', 'site-links', 'site-seo', 'coming-up', 'dated-lines', 'law-box-check', 'site-pages'}, R.ids('self_report'))
    check('status writer: checks that carry on from where they stopped, as before', set(R.ids('keeps_state')) == {'law-box-check', 'site-pages', 'second-check'}, R.ids('keeps_state'))
    sw = open(os.path.join(HERE, 'ukwr-status-write.py'), encoding='utf-8').read()
    check('status writer reads the registry (no lists of its own)', 'ukwr_registry' in sw and "CARRY = {'govuk-quick'" not in sw and "WAIT_JOBS = ('govuk-quick'" not in sw)
    A, C = 'UKWR build from GitHub finding (API)', 'UKWR site and law findings (API)'
    old = {'govuk-quick': [A], 'page-watch': [A], 'quote-check': [A], 'whole-passage': [A], 'law-box-check': [C], 'site-pages': [C]}
    new = dict(old, **{'dated-lines': [A], 'download-watch': [A], 'law-applied': [A, C]})
    # 19 Dec 2026 (inbox look v2, the owner: "update my email look to include everything"): an official update email linking a
    # quoted page wakes task C, so the cost bars count the inbox look's task C wakes too
    new['inbox-look'] = [C]
    check('cost bars: the 6 wakes they had, plus the 3 that were missing (dates check, download watch, 30 Nov law changes)', R.cost_wakes() == new, R.cost_wakes())
    cfg = json.load(open(os.path.join(HERE, 'ukwr-costs-config.json'), encoding='utf-8'))
    check('costs config no longer holds its own "wakes" list', 'wakes' not in cfg)
    ub = open(os.path.join(HERE, 'ukwr-usage-bars.py'), encoding='utf-8').read()
    check('the cost bars read their wakes from the registry', 'ukwr_registry' in ub and "cfg.get('wakes'" not in ub)

    # notify and loose ends hold no table of their own
    nt = open(os.path.join(HERE, 'ukwr-notify.py'), encoding='utf-8').read()
    check('notify: no PREFIX table, no list of who wakes whom, no next-step words of its own',
          "'page-watch': 'Page watch'" not in nt and "job in ('page-watch', 'govuk-quick', 'quote-check', 'whole-passage', 'dated-lines')" not in nt
          and 'What happens next: Claude has been asked' not in nt and "job in ('law-box-check', 'site-pages'):" not in nt, '')
    le = open(os.path.join(HERE, 'ukwr-loose-ends.py'), encoding='utf-8').read()
    check('loose ends: no names table, RERUN or CLEAN_CLOSES list of its own', "'page-watch': 'Page watch'" not in le and "RERUN = {'site-pages'" not in le and "CLEAN_CLOSES = ('site-up'" not in le)

    # the registry itself
    reg = R.load()
    ids = [c['id'] for c in reg['checks']]
    check('registry: every check has a unique id', len(ids) == len(set(ids)), ids)
    need = set(R.FIELDS)
    miss = {c['id']: sorted(need - set(c)) for c in reg['checks'] if need - set(c)}
    check('registry: every check has every field', not miss, miss)
    check('registry: wakes name tasks tools/ukwr_wake.py knows', all(t in __import__('ukwr_wake').TASKS for c in reg['checks'] for t in c['wakes']), [c['wakes'] for c in reg['checks']])
    check('registry: a check that opens an issue has words for what happens next and a chat phrase',
          all(c['next'].startswith('What happens next: ') and c['chat'] and c['chat'] in c['next'] for c in reg['checks'] if c['issue'] and c['chat']), '')
    check('registry: a check whose next words say Claude was asked wakes a task, and one that says nobody is woken wakes none',
          all((('Claude has been asked' in c['next']) == bool(c['wakes'])) for c in reg['checks'] if c['issue'] and c['id'] not in ('law-applied', 'download-watch')),
          [(c['id'], c['wakes']) for c in reg['checks'] if c['issue']])
    check('registry: the Checks tab words (say) say the same about waking as the issue words',
          all(('No Claude task is woken' in c['say'] or 'no Claude task is woken' in c['say']) == (not c['wakes']) for c in reg['checks'] if c['issue'] and c['say'] and c['id'] not in ('law-applied', 'download-watch')),
          [(c['id'], c['say'][:60]) for c in reg['checks'] if c['issue']])
    # 10 Dec 2026 (step 3 follow-up): the Checks tab words name no build numbers, and the 30 Nov law changes words cover both of
    # what tools/ukwr-law-applied.py watches: legislation.gov.uk applying a change (task A) and the nidirect page (task C).
    check('registry: no say or next words name a build number', not [c['id'] for c in reg['checks'] if re.search(r'\bv\d{3,4}\b', (c.get('say') or '') + (c.get('next') or ''))],
          [c['id'] for c in reg['checks'] if re.search(r'\bv\d{3,4}\b', (c.get('say') or '') + (c.get('next') or ''))])
    la = R.check('law-applied')
    check('registry: the 30 Nov law changes say line covers legislation.gov.uk and the nidirect page, and its two tasks',
          'legislation.gov.uk' in la['say'] and 'nidirect' in la['say'] and 'preview' in la['say'] and 'wording file' in la['say'] and set(la['wakes']) == {'A', 'C'}, la['say'])
    check('registry: re-run after a build only for checks with a workflow', all(c['workflow'] for c in reg['checks'] if c['rerun_after_build']))

    # 2. the registry and the workflow files agree (GitHub needs the timetable in the file; this keeps them equal)
    wfdir = os.path.join(ROOT, '.github', 'workflows')
    for c in reg['checks'] + reg['other_jobs']:
        if c.get('repo') != 'checks' or not c.get('workflow'): continue
        p = os.path.join(wfdir, c['workflow'])
        if not os.path.exists(p): check('%s: workflow %s exists' % (c['id'], c['workflow']), False); continue
        check('%s: cron lines equal the workflow file' % c['id'], crons_in(p) == c['crons'], (crons_in(p), c['crons']))
        sj = shared_job(p)
        if sj is not None:
            # 10 Dec 2026 (step 10): a caller of the shared steps (ukwr-check-run.yml) names its check; the guard hours and the
            # due days are then read from this registry by the shared steps, so they cannot differ.
            check('%s: the shared steps are given this check\'s id' % c['id'], sj == c['id'], sj)
            continue
        g = guard_in(p)
        want = None if c.get('guard_hours') is None else (c['guard_mode'], c['workflow'] if c['guard_mode'] == 'runs' else c['id'], float(c['guard_hours']))
        check('%s: slot guard hours equal the workflow file' % c['id'], g == want, (g, want))
        if 'due_days' in c and c['due_days'] is not None:
            check('%s: "due again" days equal the workflow file' % c['id'], due_in(p, c['id']) == {float(c['due_days'])}, (due_in(p, c['id']), c['due_days']))
    listed = {c['workflow'] for c in reg['checks'] + reg['other_jobs'] if c.get('repo') == 'checks' and c.get('workflow')}
    timed = {os.path.basename(p) for p in glob.glob(os.path.join(wfdir, '*.yml')) if crons_in(p)}
    check('every timetabled workflow in this repo is in the registry', timed <= listed, sorted(timed - listed))
    guarded = {os.path.basename(p) for p in glob.glob(os.path.join(wfdir, '*.yml')) if guard_in(p)} - {'ukwr-check-run.yml'}
    sh = open(os.path.join(wfdir, 'ukwr-check-run.yml'), encoding='utf-8').read()
    check('shared steps: guard hours and due days are read from the registry, never written in the file',
          'ukwr_registry.py guard "$JOB"' in sh and 'ukwr_registry.py due "$JOB"' in sh and not re.search(r'ukwr-slot-guard\.py\s+\S+\s+\d', sh)
          and not re.search(r'ukwr-status-save\.sh\s+\S+\s+\S+\s+\S+\s+[\d.]+\s', sh))
    callers = {os.path.basename(p): shared_job(p) for p in glob.glob(os.path.join(wfdir, '*.yml')) if shared_job(p)}
    check('shared steps: ten checks use them, each a check in the registry', len(callers) == 10 and all(R.check(j) for j in callers.values()), callers)
    for j in ('nope', 'site-up'):
        r = subprocess.run([sys.executable, os.path.join(HERE, 'ukwr_registry.py'), 'guard', j], capture_output=True, text=True)
        check('registry command line: guard %s' % j, (r.returncode == 2) if j == 'nope' else (r.returncode == 0 and r.stdout.strip() == ''), (r.returncode, r.stdout))
    r = subprocess.run([sys.executable, os.path.join(HERE, 'ukwr_registry.py'), 'due', 'site-up'], capture_output=True, text=True)
    check('registry command line: due site-up is 0.0625', r.stdout.strip() == '0.0625', r.stdout)
    check('every workflow with a slot guard is in the registry', guarded <= listed, sorted(guarded - listed))

    # 3. the slot guard takes its hours from the registry
    G = load_module('ukwr-slot-guard.py', 'slot_guard_reg')
    check('slot guard: hours from the registry (page watch 13, site SEO 24, records wake 24)',
          G.registry_hours('page-watch') == 13 and G.registry_hours('site-seo') == 24 and G.registry_hours('ukwr-records-wake.yml', runs=True) == 24,
          (G.registry_hours('page-watch'), G.registry_hours('site-seo'), G.registry_hours('ukwr-records-wake.yml', runs=True)))
    check('slot guard: a job the registry does not know keeps the hours it was given', G.registry_hours('not-a-check') is None)

    print('ukwr-registry test: %d passed, %d failed' % (P, F))
    return 1 if F else 0


if __name__ == '__main__':
    sys.exit(main())
