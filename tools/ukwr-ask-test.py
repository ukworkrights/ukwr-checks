#!/usr/bin/env python3
"""Test for tools/ukwr-ask.py (10 Dec 2026, single source plan step 6). No network."""
import io, json, os, sys, contextlib, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('ask', os.path.join(HERE, 'ukwr-ask.py')); A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
P = F = 0
def ok(c, what):
    global P, F
    if c: P += 1
    else: F += 1; print('FAIL:', what)
def card(qs, then='Claude builds it.'): return 'Two lines.\n<!-- ukwr-ask ' + json.dumps({'questions': qs, 'then': then}) + ' -->'
def q(i='d1', opts=None, **k):
    d = {'id': i, 'q': 'Keep the quote?', 'why': 'still on the page', 'options': opts or [{'id': 'keep', 'label': 'Keep it', 'desc': 'why', 'rec': True}, {'id': 'chat', 'label': 'Look in a chat'}], 'other': True}
    d.update(k); return d
good = card([q('d1'), q('d2')])
ok(A.problems(good) == [], 'a good card has no problems')
ok(A.problems('no block') and 'no <!-- ukwr-ask' in A.problems('no block')[0], 'no block')
ok(any('not valid JSON' in p for p in A.problems('<!-- ukwr-ask {bad -->')), 'bad JSON')
ok(any('5 questions' in p for p in A.problems(card([q('d%d' % i) for i in range(1, 6)]))), 'a 5th question is refused')
ok(any('label is 81' in p for p in A.problems(card([q(opts=[{'id': 'a', 'label': 'x' * 81, 'rec': True}, {'id': 'b', 'label': 'y'}])]))), 'label over 80')
ok(any('desc is 241' in p for p in A.problems(card([q(opts=[{'id': 'a', 'label': 'x', 'desc': 'd' * 241, 'rec': True}, {'id': 'b', 'label': 'y'}])]))), 'desc over 240')
ok(any('q is 401' in p for p in A.problems(card([q(q='z' * 401)]))), 'q over 400')
ok(any('then is 401' in p for p in A.problems(card([q()], then='t' * 401))), 'then over 400')
ok(any('at least 2' in p for p in A.problems(card([q(opts=[{'id': 'a', 'label': 'x', 'rec': True}])]))), 'one option refused')
ok(any('5 options' in p for p in A.problems(card([q(opts=[{'id': c, 'label': c} for c in 'abcde'])]))), 'a 5th option refused')
ok(any('listed first' in p for p in A.problems(card([q(opts=[{'id': 'a', 'label': 'x'}, {'id': 'b', 'label': 'y', 'rec': True}])]))), 'rec not first')
ok(any('more than one' in p for p in A.problems(card([q(opts=[{'id': 'a', 'label': 'x', 'rec': True}, {'id': 'b', 'label': 'y', 'rec': True}])]))), 'two recs')
ok(any('same id' in p for p in A.problems(card([q('d1'), q('d1')]))), 'two questions with one id')
ok(any('same id' in p for p in A.problems(card([q(opts=[{'id': 'a', 'label': 'x', 'rec': True}, {'id': 'a', 'label': 'y'}])]))), 'two options with one id')
ok(any('2 ukwr-ask blocks' in p for p in A.problems(good + '\n' + good)), 'two blocks')
# the format text carries today's limits and no long dashes
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = A.main(['x', 'format'])
t = buf.getvalue()
ok(rc == 0 and 'at most 80' in t and 'at most 240' in t and '1 to 4 questions' in t and '2 to 4 options' in t and '—' not in t, 'format text shows the limits')
ok('ukwr-ask.py check' in t, 'format text says to check before posting')
# the example in the format text is itself a good card once filled in
ex = t[t.index('<!-- ukwr-ask'):]; ex = ex[:ex.index('-->') + 3]
ok(A.problems(ex) == [], 'the format example passes the check')
# the limits match the admin page parser's defaults (the site reads a copy of this file from v948)
L = json.load(open(os.path.join(HERE, 'ukwr-ask-limits.json')))
ok((L['questions_max'], L['options_min'], L['options_max'], L['id'], L['label'], L['desc'], L['q'], L['why'], L['then']) == (4, 2, 4, 20, 80, 240, 400, 400, 400), 'limits are the admin page values')
# check from a file and from stdin
import tempfile
f = tempfile.NamedTemporaryFile('w', suffix='.md', delete=False); f.write(good); f.close()
with contextlib.redirect_stdout(io.StringIO()) as o: rc = A.main(['x', 'check', f.name])
ok(rc == 0 and 'card ok: 2 questions' in o.getvalue(), 'check a file')
sys.stdin = io.StringIO('nothing')
with contextlib.redirect_stdout(io.StringIO()): ok(A.main(['x', 'check', '-']) == 1, 'check stdin, refused')
print('ukwr-ask test: %d passed, %d failed' % (P, F))
sys.exit(1 if F else 0)
