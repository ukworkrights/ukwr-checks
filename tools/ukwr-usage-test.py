#!/usr/bin/env python3
"""Test for tools/ukwr-usage.py and tools/ukwr-usage-bars.py (30 Nov 2026). No network: GitHub calls are replaced."""
import os, sys, json, base64, tempfile, datetime, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
U = load('usage', 'ukwr-usage.py'); B = load('bars', 'ukwr-usage-bars.py')
P = F = 0
def ok(cond, what):
    global P, F
    if cond: P += 1
    else: F += 1; print('FAIL:', what)

# --- units from the explain-usage JSON (this chat's real figures, 30 Nov 2026) ---
J = {"requests": 28, "tokens": {"input": 68, "cacheWrite": 109059, "cacheRead": 5409824, "output": 19707}, "groups": []}
tok, req, units = U.measured(json.dumps(J))
ok(units == round(68 + 109059 * 2 + 5409824 * 0.1 + 19707 * 5), 'units weighting')
ok(req == 28 and tok['cacheRead'] == 5409824, 'tokens and requests kept')
for bad in ('{}', '{"tokens":{"input":-1}}', '{"tokens":{"input":0,"output":0}}', 'not json'):
    try: U.measured(bad); ok(False, 'bad usage JSON accepted: ' + bad)
    except (ValueError, json.JSONDecodeError): ok(True, '')

# --- a fake status branch for log / reading ---
store = {}
clash = {'n': 0}
def fake(method, path, data=None):
    p = path.split('?')[0].replace('/contents/', '')
    if method == 'GET':
        if p not in store: return 404, None
        return 200, {'content': base64.b64encode(store[p][0].encode()).decode(), 'sha': store[p][1]}
    if method == 'PUT':
        if clash['n'] > 0: clash['n'] -= 1; return 409, None
        cur = store.get(p)
        if cur and data.get('sha') != cur[1]: return 409, None
        if not cur and data.get('sha'): return 422, None
        store[p] = (base64.b64decode(data['content']).decode(), 'sha%d' % (len(store) + 1 + len(data['content'])))
        return 201, {}
    return 500, None
U.api = fake
U.time.sleep = lambda s: None

ok(U.main(['x', 'log', '--who', 'UKWR inbox', '--kind', 'task', '--json', json.dumps(J)]) == 0, 'measured run logged')
row = json.loads(store['usage/usage.jsonl'][0].splitlines()[-1])
ok(row['measured'] is True and row['units'] == units and row['who'] == 'UKWR inbox', 'measured row content')
clash['n'] = 2
ok(U.main(['x', 'log', '--who', 'UKWR daily update', '--kind', 'task', '--minutes', '6.5']) == 0, 'minutes-only run logged after clashes')
lines = store['usage/usage.jsonl'][0].splitlines()
ok(len(lines) == 2 and json.loads(lines[1])['measured'] is False and json.loads(lines[1])['minutes'] == 6.5, 'second line appended, first kept')
ok(U.main(['x', 'log', '--who', 'UKWR law watch', '--kind', 'task', '--minutes', '13.5', '--started', '2026-12-07T10:40:28Z', '--at', '2026-12-07T10:54:01Z']) == 0 and json.loads(store['usage/usage.jsonl'][0].splitlines()[-1])['at'] == '2026-12-07T10:54:01Z', 'a run logged afterwards keeps its own time')
ok(U.main(['x', 'log', '--who', 'chat', '--kind', 'setup', '--minutes', '3']) == 1, 'kind setup refused (upkeep only)')
ok(U.main(['x', 'log', '--who', 'chat', '--kind', 'chat']) == 1, 'no usage and no minutes refused')
ok(U.main(['x', 'log', '--who', 'chat', '--kind', 'chat', '--minutes', '3', '--build', '811']) == 1, 'bad build refused')
ok(len(store['usage/usage.jsonl'][0].splitlines()) == 3, 'refused runs wrote nothing')
ok(U.main(['x', 'reading', '--weekly', '24', '--plan', 'Ultra', '--quiet', 'yes']) == 0, 'reading saved')
ok(json.loads(store['usage/readings.jsonl'][0])['quiet'] is True, 'quiet flag')
ok(U.main(['x', 'reading', '--weekly', '140']) == 1, 'percent over 100 refused')
gitcalls = []
U.GIT_APPEND = lambda path, line, msg: (gitcalls.append((path, line)) or True, 'saved (git)')
U.api = lambda *a, **k: (403, None)
ok(U.main(['x', 'log', '--who', 'UKWR inbox', '--kind', 'task', '--minutes', '2']) == 0 and gitcalls and gitcalls[0][0] == 'usage/usage.jsonl', 'contents API refused (cloud): saved through git')
ok(json.loads(gitcalls[0][1])['minutes'] == 2.0 and gitcalls[0][1].endswith('\n'), 'git line is one JSON line')
gitcalls.clear()
U.api = lambda m, p, d=None: (200, {'content': '', 'sha': 'x'}) if m == 'GET' else (403, None)
ok(U.main(['x', 'log', '--who', 'UKWR inbox', '--kind', 'task', '--minutes', '3']) == 0 and len(gitcalls) == 1, 'read allowed but write refused: saved through git')
U.api = lambda *a, **k: (500, None)
ok(U.main(['x', 'log', '--who', 'UKWR inbox', '--kind', 'task', '--minutes', '2']) == 1, 'GitHub down: exit 1, no loop')

# --- log-run and rules (10 Dec 2026, single source plan step 6) ---
store.clear(); U.api = fake
ok(U.main(['x', 'log-run', '--who', 'UKWR inbox (API)', '--started', '2026-12-10T07:00:00Z']) == 0, 'log-run: minutes line from START')
r1 = json.loads(store['usage/usage.jsonl'][0].splitlines()[-1])
ok(r1['kind'] == 'task' and r1['measured'] is False and r1['started'] == '2026-12-10T07:00:00Z' and 'minutes' in r1, 'log-run row is a task row with minutes')
ok(U.main(['x', 'log-run', '--who', 'UKWR inbox (API)', '--started', '2026-12-10T07:00:00Z', '--json', json.dumps(J), '--build', 'v948']) == 0, 'log-run: measured line')
r2 = json.loads(store['usage/usage.jsonl'][0].splitlines()[-1])
ok(r2['measured'] is True and r2['started'] == r1['started'] and r2['build'] == 'v948', 'measured line has the same START (the bars keep it in place of PART 1)')
ok(U.main(['x', 'log-run', '--who', 'UKWR inbox (API)', '--minutes', '2']) == 1, 'log-run without START refused')
ok(U.main(['x', 'log-run', '--who', 'chat', '--kind', 'chat', '--started', '2026-12-10T07:00:00Z']) == 1, 'log-run is for tasks only')
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = U.main(['x', 'rules', '--who', 'UKWR build from GitHub finding (API)'])
txt = buf.getvalue()
ok(rc == 0 and txt.count('--who "UKWR build from GitHub finding (API)"') == 2, 'rules: both commands carry the task name')
ok('BEFORE the message' in txt and 'after the message' in txt and 'do not draw the chart' in txt and 'never retried' in txt, 'rules: order, explain-usage warning, no retry')
ok('log-run' in txt and '{who}' not in txt and '\u2014' not in txt, 'rules: uses log-run, filled in, no long dashes')
with contextlib.redirect_stdout(io.StringIO()):
    ok(U.main(['x', 'rules']) == 1 and U.main(['x', 'rules', '--who', 'a "b"']) == 1, 'rules: no name or a quote in it refused')

# --- bars ---
cfg = json.load(open(os.path.join(HERE, 'ukwr-costs-config.json')))
d = tempfile.mkdtemp()
os.makedirs(os.path.join(d, 'usage')); os.makedirs(os.path.join(d, 'status'))
UTC = datetime.timezone.utc
now = datetime.datetime(2026, 12, 3, 12, 30, tzinfo=UTC)
def r(at, who, units=None, minutes=None, kind='task'):
    x = {'at': at, 'who': who, 'kind': kind}
    if units is not None: x.update(measured=True, units=units)
    else: x['measured'] = False
    if minutes is not None: x['minutes'] = minutes
    return x
rows = [r('2026-11-30T20:00:00Z', 'set-up chat', 9999999, 60, 'chat'),          # before the start: left out
        r('2026-12-01T07:30:00Z', 'UKWR daily update', 200000, 10),
        r('2026-12-02T07:30:00Z', 'UKWR daily update', 300000, 10),
        r('2026-12-02T13:40:00Z', 'UKWR inbox', None, 5),                       # estimated from the all-runs rate
        r('2026-12-03T07:30:00Z', 'UKWR daily update', None, 20),               # estimated from its own rate (25000/min)
        r('2026-12-03T09:00:00Z', 'UKWR after publish (on merge)', 100000, 4),
        r('2026-12-03T10:00:00Z', 'chat', 400000, 30, 'chat'),
        r('2026-12-03T11:00:00Z', 'UKWR x', None, None)]                        # no figure at all
open(os.path.join(d, 'usage', 'usage.jsonl'), 'w').write('\n'.join(json.dumps(x) for x in rows) + '\nbroken line\n')
open(os.path.join(d, 'status', 'runs.jsonl'), 'w').write('\n'.join(json.dumps({'job': 'site-up', 'ran_at': t}) for t in
    ['2026-12-03T10:00:00+00:00', '2026-12-03T10:30:00+00:00', '2026-12-02T09:00:00+00:00', '2026-11-29T09:00:00+00:00']) + '\n')
rows += [dict(r('2026-12-03T07:30:00Z', 'UKWR daily update', None, 20), started='2026-12-03T07:10:00Z'),
         dict(r('2026-12-03T07:31:00Z', 'UKWR daily update', None, 20), started='2026-12-03T07:10:00Z'),   # same run logged twice
         dict(r('2026-12-02T13:40:00Z', 'UKWR inbox', None, 5), started='2026-12-02T13:35:00Z'),
         dict(r('2026-12-02T13:41:00Z', 'UKWR inbox', 90000, 5), started='2026-12-02T13:35:00Z')]           # measured row wins
open(os.path.join(d, 'usage', 'usage.jsonl'), 'w').write('\n'.join(json.dumps(x) for x in rows) + '\n')
out, gh = B.build(d, cfg, now)
ok(out['loggedRunsTotal'] == 9 and out['daily'][1]['units'] == 300000 + 90000 + 90000, 'the same run counted once, measured row kept (%s, %s)' % (out['loggedRunsTotal'], out['daily'][1]['units']))
rows = rows[:-4]
open(os.path.join(d, 'usage', 'usage.jsonl'), 'w').write('\n'.join(json.dumps(x) for x in rows) + '\nbroken line\n')
out, gh = B.build(d, cfg, now)
ok(out['loggedRunsTotal'] == 7, 'set-up run before 1 Dec left out (%s)' % out['loggedRunsTotal'])
dmap = {x['label']: x for x in out['daily']}
ok(len(out['daily']) == 3 and list(dmap)[0].startswith('Tue 01 Dec'), 'daily bars start 1 Dec (%s)' % list(dmap))
d3 = out['daily'][-1]
ok(d3['units'] == 500000 + 100000 + 400000, 'today: measured + own-rate estimate (%s)' % d3['units'])
ok(d3['estimatedUnits'] == 500000 and d3['unknownRuns'] == 1 and d3['chatRuns'] == 1, 'estimate, unknown and chat counts')
ok(d3['deploys'] == 1 and d3['netlifyCredits'] == 15, 'after publish run counts as a deploy')
d2 = out['daily'][1]
ok(d2['units'] == 300000 + 112500, 'inbox estimated from the all-runs median 22,500 a minute (%s)' % d2['units'])
ok(d3['githubRuns'] == 2 and d2['githubRuns'] == 1 and sum(gh.values()) == 3, 'GitHub runs per day, none before the start')
ok(out['calibration'] is None and d3['weeklyPercent'] is None and d3['gbp'] is None and 'Waiting' in out['calibrationNote'], 'no % or GBP for Claude before calibration')
ok(abs(d3['gbpOther'] - round(17.81 * 12 / 365.25 / 24 * 12.5, 2)) < 0.011, 'other bills spread per hour up to now (%s)' % d3['gbpOther'])
ok(out['monthly'][-1]['label'] == 'Dec 2026' and len(out['monthly']) == 1, 'monthly starts Dec 2026')
ok(len(out['weekly']) == 1 and out['weekly'][0]['label'] == 'w/c 30 Nov', 'weekly Monday to Sunday')
ok(len(out['hourly']) == 48 and out['hourly'][-1]['label'] == 'Thu 12:00', 'hourly: 48 bars ending this hour')
ok(out['thisMonthByTask'][0]['who'] == 'UKWR daily update', 'heaviest task first')
# calibration: two quiet readings on 3 Dec (Ultra) around 500k units of logged runs
open(os.path.join(d, 'usage', 'readings.jsonl'), 'w').write('\n'.join(json.dumps(x) for x in [
    {'at': '2026-12-03T07:00:00Z', 'weekly': 10, 'quiet': True, 'plan': 'Ultra'},
    {'at': '2026-12-03T08:00:00Z', 'weekly': 15, 'quiet': True, 'plan': 'Ultra'},
    {'at': '2026-12-03T09:30:00Z', 'weekly': 40, 'quiet': False, 'plan': 'Ultra'}]) + '\n')
out, gh = B.build(d, cfg, now)
ok(out['calibration'] == {'unitsPerPercent': 100000, 'pairs': 1}, 'calibration from the quiet pair only (%s)' % out['calibration'])
d3 = out['daily'][-1]
ok(d3['weeklyPercent'] == 10.0 and d3['gbpClaude'] == round(0.10 * 180 * 12 / 52, 2) and d3['gbp'] == round(d3['gbpClaude'] + d3['gbpOther'], 2), 'percent and GBP share once calibrated')
# Max from 18 Dec: Ultra calibration does not carry over
out2, _ = B.build(d, cfg, datetime.datetime(2026, 12, 20, 12, tzinfo=UTC))
ok(out2['plan']['name'] == 'Max' and out2['calibration'] is None and out2['daily'][-1]['weeklyPercent'] is None, 'Max needs its own readings')
ok(B.last_reset(cfg, datetime.datetime(2026, 12, 6, 7, 0, tzinfo=UTC), B.ZoneInfo('Europe/London')).day == 29, 'weekly reset before Sun 07:59 is the week before')

# runs that did not log (1 Dec 2026): a check with findings wakes a task. 10 Dec 2026: the weekly update is no longer
# expected here (it was expected every day); tools/ukwr-claude-tasks.json is the one place that says when it is due.
DU = 'UKWR daily update (emails, previews, anything that needs you)'; A = 'UKWR build from GitHub finding (API)'; C = 'UKWR site and law findings (API)'
u = [r('2026-12-01T07:27:00Z', DU, None, 3), dict(r('2026-12-03T07:40:00Z', DU, None, 3), started='2026-12-03T07:24:10Z'),
     r('2026-12-02T00:05:00Z', A, None, 2)]
open(os.path.join(d, 'usage', 'usage.jsonl'), 'w').write('\n'.join(json.dumps(x) for x in u) + '\n')
open(os.path.join(d, 'usage', 'readings.jsonl'), 'w').write('')
g = [{'job': 'quote-check', 'ran_at': '2026-12-02T00:02:00+00:00', 'result': 'findings'},     # A logged at 00:05: fine
     {'job': 'page-watch', 'ran_at': '2026-12-02T18:00:00+00:00', 'result': 'findings'},      # A never logged: flagged
     {'job': 'site-pages', 'ran_at': '2026-12-03T10:00:00+00:00', 'result': 'findings'},      # inside the 3 hour grace: not yet
     {'job': 'law-box-check', 'ran_at': '2026-12-01T02:00:00+00:00', 'result': 'findings'},   # C never logged: flagged
     {'job': 'site-up', 'ran_at': '2026-12-02T09:00:00+00:00', 'result': 'findings'},         # wakes nothing
     {'job': 'govuk-quick', 'ran_at': '2026-12-02T09:00:00+00:00', 'result': 'ok'}]           # nothing found
open(os.path.join(d, 'status', 'runs.jsonl'), 'w').write('\n'.join(json.dumps(x) for x in g) + '\n')
out, _ = B.build(d, cfg, now)
un = [(x['who'], x['expectedAt']) for x in out['unlogged']]
ok(un == [(C, '2026-12-01T02:00:00Z'), (A, '2026-12-02T18:00:00Z')], 'runs that did not log: C and A, never the weekly update on a day it is not due (%s)' % un)
ok('dailyUpdate' not in cfg, 'the weekly update timetable lives only in tools/ukwr-claude-tasks.json')

# 10 Dec 2026 (single source plan step 3a): the wakes come from tools/ukwr-checks-registry.json, which adds the three the old
# "wakes" list left out. The 30 Nov law changes can wake A or C: a line from either counts.
g2 = g + [{'job': 'dated-lines', 'ran_at': '2026-12-02T06:07:00+00:00', 'result': 'findings'},     # A logged? no (A's line is 00:05): flagged
          {'job': 'law-applied', 'ran_at': '2026-12-01T23:55:00+00:00', 'result': 'findings'},     # A logged at 00:05 the next day: fine
          {'job': 'download-watch', 'ran_at': '2026-12-02T20:00:00+00:00', 'result': 'findings'}]  # A never logged: flagged
open(os.path.join(d, 'status', 'runs.jsonl'), 'w').write('\n'.join(json.dumps(x) for x in g2) + '\n')
out, _ = B.build(d, cfg, now)
un = [(x['who'], x['expectedAt']) for x in out['unlogged']]
ok(un == [(C, '2026-12-01T02:00:00Z'), (A, '2026-12-02T06:07:00Z'), (A, '2026-12-02T18:00:00Z'), (A, '2026-12-02T20:00:00Z')],
   'the dates check and the download watch are tied to task A; the 30 Nov law changes count a line from A or C (%s)' % un)
ok('wakes' not in cfg, 'the costs config no longer keeps its own list of wakes (the registry does)')

print('ukwr-usage test: %d passed, %d failed' % (P, F))
sys.exit(1 if F else 0)
