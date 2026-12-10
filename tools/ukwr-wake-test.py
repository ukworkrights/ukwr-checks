#!/usr/bin/env python3
"""Test for tools/ukwr_wake.py (10 Dec 2026, single source plan step 2). Sends nothing: UKWR_WAKE_TEST_FILE catches every wake.
1. the helper: secrets missing, a wrong address, the headers and body, the command line exit codes;
2. the single source rule: no other file in tools/ or .github/workflows/ talks to the Claude task address or sets its API version;
3. ukwr-notify.py wakes task A through the helper with the same text it always sent."""
import json, os, re, subprocess, sys, tempfile, shutil

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
P = F = 0
def check(name, ok, why=''):
    global P, F
    if ok: P += 1; print('ok  ', name)
    else: F += 1; print('FAIL', name, str(why)[:300])

URL = 'https://api.anthropic.com/v1/claude_code/routines/trig_test/fire'
tmp = tempfile.mkdtemp()
try:
    cap = os.path.join(tmp, 'wakes.jsonl')
    clean = {k: v for k, v in os.environ.items() if not k.startswith('ROUTINE_')}
    os.environ.clear(); os.environ.update(clean); os.environ['UKWR_WAKE_TEST_FILE'] = cap
    import ukwr_wake as W

    # 1. the helper
    r = W.wake('A', 'x')
    check('no secrets: not woken, says which secrets, nothing sent', not r['ok'] and not r['set_up'] and 'ROUTINE_FIRE_URL' in r['why'] and not os.path.exists(cap), r)
    os.environ['ROUTINE_C_URL'] = 'https://example.com/fire'; os.environ['ROUTINE_C_TOKEN'] = 'tok'
    check('an address that is not a Claude task address counts as not set up', not W.ready('C'))
    os.environ['ROUTINE_C_URL'] = URL
    check('task C ready with both secrets', W.ready('C'))
    r = W.wake('C', 'hello "there"')
    sent = [json.loads(l) for l in open(cap, encoding='utf-8')]
    check('one wake, one request', r['ok'] and len(sent) == 1, sent)
    check('the request: address, API version, body {"text": ...}, no key in the record',
          sent[0]['url'] == URL and sent[0]['headers'] == {'anthropic-version': W.API_VERSION, 'Content-Type': 'application/json'} and sent[0]['body'] == {'text': 'hello "there"'}, sent[0])
    check('the API version is written once, here', W.API_VERSION == '2026-10-21')
    check('the four tasks and their secrets', W.TASKS == {'A': ('ROUTINE_FIRE_URL', 'ROUTINE_FIRE_TOKEN', 'UKWR build from GitHub finding (API)'),
          'C': ('ROUTINE_C_URL', 'ROUTINE_C_TOKEN', 'UKWR site and law findings (API)'), 'inbox': ('ROUTINE_INBOX_URL', 'ROUTINE_INBOX_TOKEN', 'UKWR inbox (API)'),
          'records': ('ROUTINE_R_URL', 'ROUTINE_R_TOKEN', 'UKWR records (API)')})
    try: W.wake('Z', 'x'); check('an unknown task is refused', False)
    except ValueError: check('an unknown task is refused', True)
    env = dict(os.environ)
    rc1 = subprocess.run([sys.executable, os.path.join(HERE, 'ukwr_wake.py'), 'C', 'cli text'], capture_output=True, text=True, env=env)
    rc2 = subprocess.run([sys.executable, os.path.join(HERE, 'ukwr_wake.py'), 'inbox', 'cli text'], capture_output=True, text=True, env=env)
    check('command line: 0 woken, 2 not set up, one line each', rc1.returncode == 0 and rc2.returncode == 2 and rc1.stdout.startswith('wake: task C woken')
          and rc2.stdout.startswith('wake: task inbox not woken'), (rc1.stdout, rc2.stdout))

    # 2. the single source rule
    hits = []
    for d in ('tools', '.github/workflows'):
        for fn in sorted(os.listdir(os.path.join(ROOT, d))):
            p = os.path.join(ROOT, d, fn)
            if not os.path.isfile(p) or fn in ('ukwr_wake.py', 'ukwr-wake-test.py'): continue
            s = open(p, encoding='utf-8', errors='replace').read()
            if 'claude_code/routines' in s or re.search(r"anthropic-version['\"]?\s*:\s*['\"]2026", s): hits.append(d + '/' + fn)
    check('no other file talks to the Claude task address or sets its API version (ukwr_ai.py uses the separate messages API)', hits == [], hits)

    # 2b. the ukwr-wake workflow (10 Dec 2026, follow-up): the site's after-publish asks this repo to wake task A
    if os.path.exists(cap): os.remove(cap)
    os.environ['ROUTINE_FIRE_URL'] = URL; os.environ['ROUTINE_FIRE_TOKEN'] = 'tok'
    code, line = W.from_dispatch({'WAKE_TASK': 'A', 'WAKE_TEXT': 'UKWR after publish: new law', 'WAKE_FROM': 'after-publish'})
    sent = [json.loads(l) for l in open(cap, encoding='utf-8')] if os.path.exists(cap) else []
    check('dispatch: task A woken once with the text, says who asked', code == 0 and len(sent) == 1 and sent[0]['task'] == 'A'
          and sent[0]['body'] == {'text': 'UKWR after publish: new law'} and 'after-publish' in line, (code, line, sent))
    for bad in ({'WAKE_TASK': 'inbox', 'WAKE_TEXT': 'x'}, {'WAKE_TASK': 'Z', 'WAKE_TEXT': 'x'}, {'WAKE_TASK': '', 'WAKE_TEXT': 'x'},
                {'WAKE_TASK': 'A', 'WAKE_TEXT': '   '}, {'WAKE_TASK': 'A; rm -rf /', 'WAKE_TEXT': 'x'}):
        code, line = W.from_dispatch(bad)
        check('dispatch: refused %r' % bad['WAKE_TASK'], code == 1 and 'refused' in line and len(open(cap).readlines()) == 1, (code, line))
    code, line = W.from_dispatch({'WAKE_TASK': 'A', 'WAKE_TEXT': 'y' * 9000})
    sent = [json.loads(l) for l in open(cap, encoding='utf-8')]
    check('dispatch: a long text is cut to %d characters' % W.DISPATCH_TEXT_MAX, code == 0 and len(sent[-1]['body']['text']) == W.DISPATCH_TEXT_MAX)
    os.environ.pop('ROUTINE_FIRE_URL'); os.environ.pop('ROUTINE_FIRE_TOKEN')
    code, line = W.from_dispatch({'WAKE_TASK': 'A', 'WAKE_TEXT': 'x'})
    check('dispatch: no secrets, exit 2, nothing sent', code == 2 and len(open(cap).readlines()) == 2, (code, line))
    env = dict(os.environ, WAKE_TASK='C', WAKE_TEXT='cli dispatch', WAKE_FROM='test')
    rc = subprocess.run([sys.executable, os.path.join(HERE, 'ukwr_wake.py'), '--dispatch'], capture_output=True, text=True, env=env)
    check('dispatch: the command line the workflow runs wakes task C', rc.returncode == 0 and 'task C woken' in rc.stdout, rc.stdout + rc.stderr)
    wf = open(os.path.join(ROOT, '.github', 'workflows', 'ukwr-wake.yml'), encoding='utf-8').read()
    runs = re.findall(r'^\s*run:(.*(?:\n\s{10,}.*)*)', wf, re.M)
    check('workflow: listens for repository_dispatch ukwr-wake and runs ukwr_wake (what the site looks for)',
          'repository_dispatch' in wf and 'types: [ukwr-wake]' in wf and 'ukwr_wake.py --dispatch' in wf)
    check('workflow: the event payload reaches the script through env only (no ${{ }} in run:)', runs and not any('${{' in r for r in runs), runs)
    check('workflow: task, text and sender come from client_payload', all(('WAKE_%s: ${{ github.event.client_payload.%s }}' % (k.upper(), k)) in wf for k in ('task', 'text', 'from')))
    # review 10 Dec 2026: read access to the code, plus issues write only for the "could not wake" issue
    check('workflow: read access to the code, issues write only', 'contents: read' in wf and [l.strip() for l in wf.splitlines() if 'write' in l and not l.strip().startswith('#')] == ['issues: write'])
    check('workflow: no concurrency group (a group would cancel a pending wake)', 'concurrency:' not in wf)
    check('workflow: a failed wake opens a "Wake failed:" issue (not "Watcher:", which would hide the stopped-checks issue)', 'if: failure()' in wf and 'Wake failed: could not wake Claude task' in wf)

    # 3. notify wakes task A through the helper with the same text
    os.remove(cap)
    st = os.path.join(tmp, 'st'); os.makedirs(os.path.join(st, 'status')); os.makedirs(os.path.join(st, 'page-watch'))
    row = {'job': 'page-watch', 'ran_at': '2026-12-10T04:47:00+00:00', 'result': 'findings', 'why': 'test', 'run_url': 'local',
           'report': 'page-watch/reports/2026-12-10.json', 'counts': {'changed': 1, 'gone': 0, 'with_lost_boxes': 1, 'read': 1, 'pages': 1}}
    json.dump(row, open(os.path.join(st, 'status', 'page-watch.json'), 'w'))
    pw = {'changed': [{'url': 'https://www.gov.uk/x', 'boxes_no_longer_on_page': 1}]}
    import ukwr_notice   # 10 Dec 2026 (single source plan step 4): the notice the page watch writes in its report
    pw['notice'] = ukwr_notice.load(os.path.join(HERE, 'ukwr-page-watch.py'))['notice_for']('page-watch', pw)
    json.dump(pw, open(os.path.join(st, 'page-watch', 'report-latest.json'), 'w'))
    env = dict(os.environ, GITHUB_TOKEN='', GITHUB_REPOSITORY='ukworkrights/none-for-test', ROUTINE_FIRE_URL=URL, ROUTINE_FIRE_TOKEN='tok')
    r = subprocess.run([sys.executable, os.path.join(HERE, 'ukwr-notify.py'), 'page-watch', os.path.join(st, 'status', 'page-watch.json')],
                       capture_output=True, text=True, env=env, timeout=120)
    sent = [json.loads(l) for l in open(cap, encoding='utf-8')] if os.path.exists(cap) else []
    check('notify: a new page watch finding wakes task A once', len(sent) == 1 and sent[0]['task'] == 'A' and 'notify: Claude woken test://session' in r.stdout, r.stdout + r.stderr)
    t = sent[0]['body']['text'] if sent else ''
    check('notify: the text names the check, the job, the run, the report and the findings mark as before',
          bool(re.match(r'^Page watch found something: Page watch 2026-12-10: 1 official pages changed, 0 gone\. Job: page-watch\. Run: local\. '
                        r'Report: status branch page-watch/report-latest\.json \(also page-watch/reports/2026-12-10\.json\)\. Findings mark: [0-9a-f]{10}$', t)), t)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print('ukwr-wake test: %d passed, %d failed' % (P, F))
sys.exit(1 if F else 0)
