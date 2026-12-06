#!/usr/bin/env python3
"""Tests for tools/ukwr-auto-merge.py (v902, 6 Dec 2026): the rules the merge job checks again. No network.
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
print('auto-merge test: %d/%d' % (ok_n, ok_n + len(bad)))
sys.exit(1 if bad else 0)
