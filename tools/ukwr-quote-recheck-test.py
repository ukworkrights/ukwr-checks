#!/usr/bin/env python3
"""UKWR quote check re-check test (7 Dec 2026). Offline: decide, prepare and merge on a made-up status branch, then the status
row a re-check writes. Run by the smoke test. Usage: ukwr-quote-recheck-test.py  (exit 0 = all passed)"""
import os, sys, json, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); T = os.path.join(HERE, 'ukwr-quote-recheck.py')
fails = []
def check(name, cond, extra=''):
    print(('ok   ' if cond else 'FAIL ') + name + (' ' + str(extra) if extra and not cond else ''))
    if not cond: fails.append(name)
def run(args, **env):
    o = tempfile.mktemp(); open(o, 'w').close()
    r = subprocess.run([sys.executable, T] + args, capture_output=True, text=True, env=dict(os.environ, GITHUB_OUTPUT=o, GITHUB_TOKEN='', **env), timeout=60)
    return r.returncode, open(o).read().strip(), r.stdout.strip()

st = tempfile.mkdtemp(); os.makedirs(st + '/status'); os.makedirs(st + '/quote-check')
A = 'https://www.gov.uk/a'; B = 'https://www.nidirect.gov.uk/b'; C = 'https://www.gov.uk/c'
prev = {'boxes': 40100, 'urls': 4000, 'checked': 40090, 'ok': 40088,
        'changed': [{'guide': 'guide-x.html', 'url': A + '#part', 'first': 'one', 'ours': 'one'}],
        'gone': [{'url': B, 'why': 'HTTP 404', 'boxes': 2, 'guides': ['guide-y.html']}],
        'waiting': [{'guide': 'guide-z.html', 'url': C, 'first': 'three', 'ours': 'three'}],
        'unread': [{'url': 'https://other.example/p', 'why': 'HTTP 403', 'boxes': 10}], 'turned_down': [],
        'not_on_linked_page': [], 'only_in_child_page': []}
json.dump(prev, open(st + '/quote-check/report-latest.json', 'w'))
json.dump({'job': 'quote-check', 'ran_at': '2026-12-07T11:43:31+00:00', 'result': 'findings', 'due_again_by': '2026-12-11T17:43:31+00:00'}, open(st + '/status/quote-check.json', 'w'))
none = tempfile.mktemp(); json.dump({'workflow_runs': []}, open(none, 'w'))
busy = tempfile.mktemp(); json.dump({'workflow_runs': [{'status': 'in_progress', 'created_at': '2026-12-07T09:41:00Z'}]}, open(busy, 'w'))

rc, o, log = run(['decide', st], UKWR_RECHECK_LIVE='v918', UKWR_RECHECK_RUNS=none)
check('decide: findings and no build noted yet: re-check', o == 'recheck=true', log)
rc, o, log = run(['decide', st], UKWR_RECHECK_LIVE='v918', UKWR_RECHECK_RUNS=busy)
check('decide: a quote check is running: wait', o == 'recheck=false', log)
row = json.load(open(st + '/status/quote-check.json')); row['live_build'] = 'v918'; json.dump(row, open(st + '/status/quote-check.json', 'w'))
rc, o, log = run(['decide', st], UKWR_RECHECK_LIVE='v918', UKWR_RECHECK_RUNS=none)
check('decide: same build as the last run: nothing to do', o == 'recheck=false', log)
rc, o, log = run(['decide', st], UKWR_RECHECK_LIVE='v919', UKWR_RECHECK_RUNS=none)
check('decide: a new build since the last run: re-check', o == 'recheck=true', log)
rc, o, log = run(['decide', st], UKWR_RECHECK_LIVE='', UKWR_RECHECK_RUNS=none)
check('decide: live build not read: nothing started', o == 'recheck=false', log)

urls = tempfile.mktemp()
rc, o, log = run(['prepare', st, urls])
got = open(urls).read().split()
check('prepare: changed, gone and waiting sources listed once, without #parts', rc == 0 and got == sorted([A, B, C]), got)

part = tempfile.mkdtemp(); out = tempfile.mkdtemp()
json.dump({'boxes': 5, 'urls': 2, 'checked': 4, 'ok': 4, 'changed': [], 'gone': [], 'unread': [], 'not_on_linked_page': [], 'only_in_child_page': []}, open(part + '/report.json', 'w'))
rc, o, log = run(['merge', st, part, out, 'v919'])
m = json.load(open(out + '/report.json'))
check('merge: fixed boxes leave the report, other unread pages stay', rc == 0 and not m['changed'] and not m['gone'] and len(m['unread']) == 1 and 'waiting' not in m, m)
check('merge: totals kept from the full run, ok counts the fix', m['checked'] == 40090 and m['ok'] == 40090 and m['boxes'] == 40100 and m['recheck']['live_build'] == 'v919', m)
w = subprocess.run([sys.executable, os.path.join(HERE, 'ukwr-status-write.py'), 'quote-check', out, st, '0', 'local', '4', 'test'],
                   capture_output=True, text=True, env=dict(os.environ, UKWR_RECHECK='1', UKWR_LIVE_BUILD='v919', GITHUB_TOKEN=''))
r = json.load(open(st + '/status/quote-check.json'))
check('status row: re-check all clear is OK, says so, keeps the full run\'s due date and time',
      r['result'] == 'ok' and r.get('recheck') and 'all clear' in r['why'] and r['due_again_by'] == '2026-12-11T17:43:31+00:00'
      and r['last_full_run_at'] == '2026-12-07T11:43:31+00:00' and r['live_build'] == 'v919', r)

json.dump(prev, open(st + '/quote-check/report-latest.json', 'w'))
json.dump({'boxes': 5, 'urls': 2, 'checked': 3, 'ok': 2, 'changed': [{'guide': 'guide-x.html', 'url': A, 'first': 'one', 'ours': 'one'}],
           'gone': [{'url': B, 'why': 'HTTP 404', 'boxes': 2, 'guides': ['guide-y.html']}], 'unread': []}, open(part + '/report.json', 'w'))
rc, o, log = run(['merge', st, part, out, 'v919'])
m = json.load(open(out + '/report.json'))
check('merge: boxes not fixed stay flagged, once each', len(m['changed']) == 1 and len(m['gone']) == 1 and m['ok'] == 40089, m)
print('all passed' if not fails else '%d FAILED' % len(fails)); sys.exit(1 if fails else 0)
