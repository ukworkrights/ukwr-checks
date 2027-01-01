#!/usr/bin/env python3
"""Tests for tools/ukwr-auto-merge.py (v902, 6 Dec 2026): the rules the merge job checks again. No network.
Single source plan step 8 (10 Dec 2026): the one copy of the job and of this test (the site copies are gone); the rules
come from tools/ukwr-auto-merge-rules.json, pinned below to the values the three old copies held.
Usage: python3 -I tools/ukwr-auto-merge-test.py"""
import importlib.util, os, sys
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('am', os.path.join(here, 'ukwr-auto-merge.py'))
am = importlib.util.module_from_spec(spec); sys.dont_write_bytecode = True; spec.loader.exec_module(am)
SITE, CHK = 'ukworkrights/ukworkrights-site', 'ukworkrights/ukwr-checks'
SHA = 'a' * 40
ok_n = 0; bad = []
def ok(c, name):
    global ok_n
    if c: ok_n += 1
    else: bad.append(name); print('FAIL ' + name)
def pr(repo=SITE, **o):
    p = {'number': 7, 'state': 'open', 'merged': False, 'draft': False, 'title': 'v903: a change', 'base': {'ref': 'main'},
         'head': {'sha': SHA, 'ref': 'v903', 'repo': {'full_name': repo}}, 'user': {'login': 'ukworkrights'}, 'mergeable': True, 'mergeable_state': 'clean'}
    p.update(o); return p
GREEN = [{'context': 'netlify/monumental-horse-8c648d/deploy-preview', 'state': 'success', 'updated_at': '2026-12-06T10:00:00Z'}]
RED = [{'context': 'netlify/monumental-horse-8c648d/deploy-preview', 'state': 'failure', 'updated_at': '2026-12-06T11:00:00Z'}]
SMOKE = lambda c: [{'name': 'smoke', 'status': 'completed', 'conclusion': c, 'app': {'slug': 'github-actions'}, 'started_at': '2026-12-06T10:00:00Z'}]
F = [{'filename': 'guide-a.html'}]
v = am.verdict
ok(v(SITE, pr(), F, GREEN, None, SHA) == [], '1 a green pull request from the owner may merge')
ok(v(CHK, pr(CHK), [{'filename': 'tools/x.py'}], None, SMOKE('success'), SHA) == [], '2 a green checks pull request may merge')
ok(any('newest commit' in w for w in v(SITE, pr(), F, GREEN, None, 'b' * 40)), '3 a commit pushed after the watcher looked stops it')
ok(any('newest commit' in w for w in v(SITE, pr(), F, GREEN, None, '')), '4 no commit given stops it')
ok(any('gate is red' in w for w in v(SITE, pr(), F, RED, None, SHA)), '5 a red gate stops it')
ok(any('not finished' in w for w in v(SITE, pr(), F, [], None, SHA)), '6 no gate answer stops it')
ok(any('not finished' in w for w in v(SITE, pr(), F, [{'context': 'ci/other', 'state': 'success'}], None, SHA)), '7 another status is not the gate')
ok(any('red' in w for w in v(SITE, pr(), F, GREEN + RED, None, SHA)), '8 the newest gate answer wins')
ok(any('draft' in w for w in v(SITE, pr(draft=True), F, GREEN, None, SHA)), '9 a draft stops it')
ok(any('HELD' in w for w in v(SITE, pr(title='v903: HELD for the tribunal'), F, GREEN, None, SHA)), '10 HELD stops it')
ok(any('HELD' in w for w in v(SITE, pr(number=6), F, GREEN, None, SHA)), '11 the held pull request number stops it')
ok(any('main' in w for w in v(SITE, pr(base={'ref': 'records'}), F, GREEN, None, SHA)), '12 not into main stops it')
ok(any('copy of the repo' in w for w in v(CHK, pr(CHK, head={'sha': SHA, 'ref': 'x', 'repo': {'full_name': 'stranger/ukwr-checks'}}), F, None, SMOKE('success'), SHA)), '13 a stranger\'s copy stops it')
ok(any('copy of the repo' in w for w in v(CHK, pr(CHK, head={'sha': SHA, 'ref': 'x', 'repo': None}), F, None, SMOKE('success'), SHA)), '14 a deleted copy stops it')
ok(any("owner's account" in w for w in v(SITE, pr(user={'login': 'someone'}), F, GREEN, None, SHA)), '15 another account stops it')
ok(any('not open' in w for w in v(SITE, pr(state='closed'), F, GREEN, None, SHA)), '16 a closed pull request stops it')
ok(any('conflicts' in w for w in v(SITE, pr(mergeable=False), F, GREEN, None, SHA)), '17 a conflict stops it')
for f in am.CFG[SITE]['protected']:
    ok(any(f in w for w in v(SITE, pr(), F + [{'filename': f}], GREEN, None, SHA)), '18 a change to %s stops it' % f)
ok(any('netlify.toml' in w for w in v(SITE, pr(), [{'filename': 'n.toml', 'previous_filename': 'netlify.toml'}], GREEN, None, SHA)), '19 renaming netlify.toml stops it')
ok(any('cannot be checked' in w for w in v(SITE, pr(), None, GREEN, None, SHA)), '20 too many files to list stops it')
ok(any('smoke test is red' in w for w in v(CHK, pr(CHK), F, None, SMOKE('failure'), SHA)), '21 a red smoke test stops it')
ok(any('not finished' in w for w in v(CHK, pr(CHK), F, None, [{'name': 'smoke', 'status': 'in_progress', 'app': {'slug': 'github-actions'}}], SHA)), '22 a running smoke test stops it')
ok(any('not finished' in w for w in v(CHK, pr(CHK), F, None, [{'name': 'smoke', 'status': 'completed', 'conclusion': 'success', 'app': {'slug': 'other'}}], SHA)), '23 a smoke check from another app is not the gate')
ok(v('someone/else', pr('someone/else'), F, GREEN, None, SHA) != [], '24 any other repo stops it')
ok('netlify.toml' in am.CFG[SITE]['protected'] and 'tools/ukwr-gate.js' in am.CFG[SITE]['protected'], '25 netlify.toml and the gate are on the list')
ok(am.num('v903') == 903 and am.num('') == 0, '26 build numbers read')
# v911 (6 Dec 2026): mode sweep. The site's answer first, then the oldest pull request that passes every rule.
sr = am.stop_reason
ok('switch is off' in sr({'on': False, 'paused': [], 'known': True}), '27 switch off: nothing merges')
ok('switch is off' in sr({'on': False, 'paused': [], 'known': False, 'why': 'the site has no look at the checks newer than 25 minutes'}), '28 switch off with an old look is still off')
ok('failed or late (Page watch)' in sr({'on': True, 'paused': ['Page watch'], 'known': True}), '29 a failed or late check: nothing merges, and it is named')
ok('could not say' in sr({'on': True, 'paused': [], 'known': False, 'why': 'the site did not answer (timeout)'}), '30 the site did not answer: nothing merges')
ok('could not say' in sr({'on': True, 'paused': [], 'known': False, 'why': 'the site has no look at the checks newer than 25 minutes'}), '31 an old look: nothing merges')
ok(sr({'on': True, 'paused': [], 'known': True}) == '', '32 on, nothing failed or late: the sweep goes on')
naps = []
st = am.read_state(fetch=lambda: {'on': True, 'paused': [], 'known': True, 'lookAt': 'x'}, sleep=naps.append)
ok(st['on'] and st['known'] and naps == [], '33 a fresh answer is taken at once')
answers = [{'on': True, 'paused': [], 'known': False}, {'on': True, 'paused': ['Law box check'], 'known': True}]
st = am.read_state(fetch=lambda: answers.pop(0), sleep=naps.append)
ok(st['known'] and st['paused'] == ['Law box check'] and naps == [am.STATE_WAIT], '34 an old look is asked again after 4 minutes')
naps = []
st = am.read_state(fetch=lambda: {'on': True, 'paused': [], 'known': False}, sleep=naps.append)
ok(not st['known'] and len(naps) == am.STATE_TRIES - 1 == 2, '35 asked 3 times at most, then not known')
naps = []
st = am.read_state(fetch=lambda: {'on': False, 'paused': [], 'known': False}, sleep=naps.append)
ok(not st['on'] and naps == [], '36 off is taken at once, however old the look')
def boom(): raise OSError('no route')
naps = []
st = am.read_state(fetch=boom, sleep=naps.append)
ok(not st['known'] and not st['on'] and 'did not answer' in st['why'] and len(naps) == 2 and am.stop_reason(st) != '', '37 the site not answering never merges')
st = am.read_state(fetch=lambda: {'on': 'yes', 'paused': []}, sleep=naps.append)
ok(not st['known'] and am.stop_reason(st) != '', '38 an answer of the wrong shape never merges')
def p2(n, **o):
    q = pr(**o); q['number'] = n; q['head'] = dict(q['head'], sha=str(n % 10) * 40); return q
row = lambda q, files=F, sts=GREEN: (q, files, sts, None)
c, left = am.pick(SITE, [row(p2(11), sts=RED), row(p2(12)), row(p2(13))])
ok(c and c['number'] == 12, '39 the oldest pull request that passes is the one merged')
ok([x[0] for x in left] == [11, 13] and any('red' in w for w in left[0][2]) and any('next run' in w for w in left[1][2]), '40 the rest are listed with their reasons')
c, left = am.pick(SITE, [row(p2(11, draft=True)), row(p2(12, title='v912: HELD until Monday')), row(p2(13), files=F + [{'filename': 'netlify/functions/ukwr-auto-state.js'}]), row(p2(14), sts=[])])
ok(c is None and len(left) == 4, '41 a draft, HELD, a protected file and an unfinished gate: nothing is merged')
ok(any('ukwr-auto-state.js' in w for w in left[2][2]), '42 the state address is the owner\'s to publish')
c, left = am.pick(SITE, [row(p2(11, user={'login': 'github-actions[bot]'}, title='v912: undo of v911 (pull request #300)'))])
ok(c is None, '43 the undo job\'s own pull request is left to the undo job')
c, left = am.pick(SITE, [row(p2(11, mergeable_state='behind'))])
ok(c and c['number'] == 11, '44 behind main without a conflict may merge, as in mode merge')
ok(am.STATE_URL == 'https://ukworkrights.co.uk/.netlify/functions/ukwr-auto-state', '45 the state address')
calls = []
am.api = lambda m, p_, b=None: (calls.append((m, p_)) or (500, {}))
said = []; am.say = said.append
ok(am.do_sweep(SITE, False, {'on': False, 'paused': [], 'known': True}) == 0 and calls == [] and 'switch is off' in said[-1], '46 switch off: ends green and GitHub is not asked')
ok(am.do_sweep(SITE, False, {'on': True, 'paused': ['Site up'], 'known': True}) == 0 and calls == [], '47 paused: ends green and GitHub is not asked')
# v932 (8 Dec 2026, the owner: "1 deployment goes out at like 6pm"): site pull requests wait for 18:00 London
import datetime
AM, PM = datetime.datetime(2026, 12, 8, 9, 30), datetime.datetime(2026, 12, 8, 18, 5)
# 19 Dec 2026 (the owner: "one at 8am and the other at 8pm"): two publishes a day, in the hours from 08:00 and 20:00 London.
AM, PM = datetime.datetime(2026, 12, 8, 9, 30), datetime.datetime(2026, 12, 8, 20, 5)
EIGHT, EVE, LATE = datetime.datetime(2026, 12, 8, 8, 10), datetime.datetime(2026, 12, 8, 18, 5), datetime.datetime(2026, 12, 8, 21, 5)
ok(hasattr(am, 'evening_wait') and any('08:00 or 20:00' in w for w in v(SITE, pr(), F, GREEN, None, SHA, AM)), 'v932-1 a green site pull request at 09:30 waits for the next publish (08:00 or 20:00)')
ok(hasattr(am, 'evening_wait') and v(SITE, pr(), F, GREEN, None, SHA, PM) == [], 'v932-2 the same pull request at 20:05 may merge')
ok(v(SITE, pr(), F, GREEN, None, SHA, EIGHT) == [], 'p2-1 at 08:10 it may merge (the morning publish)')
ok(v(SITE, pr(), F, GREEN, None, SHA, EVE) != [] and v(SITE, pr(), F, GREEN, None, SHA, LATE) != [], 'p2-2 at 18:05 and 21:05 it waits (the old 18:00 rule and the hours after 20:00 are gone)')
ok(hasattr(am, 'evening_wait') and v(SITE, pr(title='v940 URGENT: law starts today'), F, GREEN, None, SHA, AM) == [], 'v932-3 URGENT in the title goes straight out')
ok(hasattr(am, 'evening_wait') and v(CHK, pr(CHK), [{'filename': 'tools/x.py'}], None, SMOKE('success'), SHA, AM) == [], 'v932-4 a checks repo pull request never waits')
ok(hasattr(am, 'evening_wait') and am.evening_wait(SITE, pr(title='v941: undo of v940 (pull request #300)'), AM) == '', 'v932-5 the owner\'s Undo never waits')
ok(hasattr(am, 'evening_wait') and v(SITE, pr(), F, GREEN, None, SHA) == [], 'v932-6 no time given: no time rule (older checks unchanged)')
# Single source plan step 8 (10 Dec 2026): THE rules file. Pinned to what the three old copies held on 10 Dec 2026, plus the
# rules file itself and the site's copy of it on the protected lists.
import json, tempfile
R = am.RULES
OLD_SITE = ['netlify.toml', 'tools/ukwr-gate.js', '.github/workflows/ukwr-auto-merge.yml', 'tools/ukwr-auto-merge.py', 'netlify/lib/ukwr-auto-merge.js', 'netlify/functions/ukwr-auto-state.js']
OLD_CHK = ['.github/workflows/ukwr-auto-merge.yml', 'tools/ukwr-auto-merge.py', '.github/workflows/ukwr-checks-smoke-test.yml']
# 10 Dec 2026 (single source plan step 9): the on/paused answer's own small file and the store helper join the site list.
ok(am.CFG[SITE]['protected'] == OLD_SITE + ['netlify/lib/ukwr-auto-merge-rules.json', 'netlify/lib/ukwr-auto-store.js', 'netlify/lib/ukwr-redis.js', 'tools/ukwr-answer-lines.json'], 's8-1 the site list is the old list plus the site copy of the rules, and (step 9) the auto-merge store file and the store helper')
for _f in ('netlify/lib/ukwr-auto-store.js', 'netlify/lib/ukwr-redis.js'):
    c, left = am.pick(SITE, [row(p2(21), files=F + [{'filename': _f}])])
    ok(c is None and any(_f.split('/')[-1] in w for w in left[0][2]), 's9-1 a site change to %s waits for the owner' % _f)
ok(am.CFG[CHK]['protected'] == OLD_CHK + ['tools/ukwr-auto-merge-rules.json', 'tools/ukwr-home-reader.py', 'tools/ukwr-home-launcher.py'], 's8-2 the checks list is the old list plus the rules file and (10 Dec 2026) the two scripts that run on the owner\'s PC')
ok(any('ukwr-home-reader.py' in w for w in v(CHK, pr(CHK), [{'filename': 'tools/ukwr-home-reader.py'}], None, SMOKE('success'), SHA)), 'h-1 a change to the home reader (runs on the owner\'s PC) waits for the owner')
ok(am.CFG[SITE]['held'] == [6] and am.CFG[CHK]['held'] == [] and am.OWNER == 'ukworkrights', 's8-3 held pull requests and the owner')
ok(am.PUBLISH_HOURS == [8, 20] and am.PUBLISH_HOUR == 20 and R['publish_zone'] == 'Europe/London' and am.CFG[SITE]['evening'] is True and am.CFG[CHK]['evening'] is False, 's8-4 the 08:00 and 20:00 publishes, site only')
ok(am.HELD_RX.pattern == r'\bHELD\b|do not merge' and am.HELD_RX.flags & 2 and am.URGENT_RX.pattern == r'\bURGENT\b' and not am.URGENT_RX.flags & 2 and am.UNDO_RX.pattern == r'^v\d+: undo of ' and am.UNDO_RX.flags & 2, 's8-5 the title rules and their case')
ok(am.NETLIFY_RX.pattern == r'^netlify/[^/]+/deploy-preview$' and (am.SMOKE_NAME, am.SMOKE_APP) == ('smoke', 'github-actions') and am.MAX_FILES == 3000, 's8-6 the gates and the file limit')
ok(any('urgent' in w.lower() for w in v(SITE, pr(title='v950: urgent fix'), F, GREEN, None, SHA, AM)), 's8-7 lower-case urgent does not send it now (as before)')
ok(any('HELD' in w for w in v(SITE, pr(title='v950: please Do Not Merge'), F, GREEN, None, SHA)), 's8-8 do not merge in any case stops it (as before)')
ok(any('ukwr-auto-merge-rules.json' in w for w in v(CHK, pr(CHK), [{'filename': 'tools/ukwr-auto-merge-rules.json'}], None, SMOKE('success'), SHA)), 's8-9 a change to the rules file waits for the owner')
ok(any('ukwr-auto-merge-rules.json' in w for w in v(SITE, pr(), [{'filename': 'netlify/lib/ukwr-auto-merge-rules.json'}], GREEN, None, SHA)), 's8-10 a change to the site copy of the rules waits for the owner')
ok(any('ukwr-answer-lines.json' in w for w in v(SITE, pr(), [{'filename': 'guide-x.html'}, {'filename': 'tools/ukwr-answer-lines.json'}], GREEN, None, SHA)), 's8-10b (1 Jan 2027) a new or changed "In short" line waits for the owner')
def broken(fix):
    d = json.loads(json.dumps(R)); fix(d)
    with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as t: json.dump(d, t)
    try: am.load_rules(t.name); return False
    except SystemExit: return True
    finally: os.unlink(t.name)
ok(broken(lambda d: d.pop('repos')), 's8-11 no repos: the job stops')
ok(broken(lambda d: d['repos'][SITE].__setitem__('protected', [])), 's8-12 an empty protected list: the job stops')
ok(broken(lambda d: d['repos'][SITE].pop('evening_publish')), 's8-13 no evening rule: the job stops')
ok(broken(lambda d: d.pop('held_title')), 's8-14 no HELD rule: the job stops')
ok(broken(lambda d: d.__setitem__('publish_hour', 25)), 's8-15 a publish hour that is not an hour: the job stops')
ok(broken(lambda d: d['gates'].pop('site')), 's8-16 no site gate: the job stops')
ok(not broken(lambda d: None), 's8-17 the real file loads')
src = open(os.path.join(here, 'ukwr-auto-merge.py'), encoding='utf-8').read()
ok("'netlify.toml'" not in src and "'smoke'" not in src and 'PUBLISH_HOUR = 18' not in src, 's8-18 no rule is typed in the job itself')
print('auto-merge test: %d/%d' % (ok_n, ok_n + len(bad)))
sys.exit(1 if bad else 0)
