#!/usr/bin/env python3
"""UKWR question card (10 Dec 2026, single source plan step 6, D7). THE one copy of the question card format and its limits.

Before this the format and its limits (4 questions, 80/240/400 characters) were typed into task A (twice), task C, two fix
plan reminders, the ukwr-auto-publish skill (twice) and the admin page's parser. Now the limits live in
tools/ukwr-ask-limits.json (the parser reads a copy of it), and the tasks run this tool.

    python3 tools/ukwr-ask.py format          print the card format, with today's limits, for a task to follow
    python3 tools/ukwr-ask.py check FILE|-    check an issue body (a file, or - for standard input) before it is posted

check: exit 0 = the card is right (prints "card ok: N questions"); exit 1 = it is not (prints each problem, one per line:
fix them and check again). It checks what the admin page needs to show the card (one valid ukwr-ask block, 1 to 4 questions,
2 to 4 options each, unique ids, nothing cut short by the limits), plus the house rules: the recommended option first and
marked "rec": true, and at most one recommended option per question. The admin page itself drops anything past the limits
silently, which is why a card is checked here first."""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
L = json.load(open(os.path.join(HERE, 'ukwr-ask-limits.json'), encoding='utf-8'))
ASK_RX = re.compile(r'<!--\s*ukwr-ask\s*([\s\S]*?)-->')   # the same pattern as ASK_RX in netlify/lib/ukwr-checks-core.js

FORMAT = """QUESTION CARD FORMAT (the one copy: tools/ukwr-ask.py in ukworkrights/ukwr-checks; limits in tools/ukwr-ask-limits.json)
A question card is an issue in ukworkrights/ukworkrights-site with the labels ukwr-inbox and inbox-question. Matt answers it
with a tap on the admin Checks tab; his tap is saved on the issue and wakes "UKWR build from GitHub finding (API)" (its OWNER
ANSWERS section). Answering never publishes.
- Title: "<what, in a few words>"; a card from a check's findings: "<Check> <date>: <what> (1 of N) [key:card-<job>-<date or mark>-1]".
- Body: at most 10 plain lines (one per decision, with its evidence link; no quote boxes, no plain English), then ONE block:
  <!-- ukwr-ask {{"questions":[{{"id":"d1","q":"<the decision in one sentence>","why":"<one line of evidence>","options":[{{"id":"a","label":"<the recommended choice>","desc":"<why>","rec":true}},{{"id":"b","label":"<another choice>","desc":"<what happens>"}}],"other":true}}],"then":"<what Claude builds after the answer>"}} -->
- Valid JSON. 1 to {questions_max} questions per card (the admin page drops the rest: more decisions means more cards, numbered
  in the title). {options_min} to {options_max} options per question, the recommended one listed first and marked "rec": true.
  Ids unique (decision cards use d1 to d4), at most {id} characters. label at most {label} characters, desc at most {desc},
  q and why at most {q}, then at most {then}. "other": true lets Matt type his own words; set "other": false where own words
  make no sense.
- Before posting, save the body to a file and run: python3 /tmp/uc/tools/ukwr-ask.py check <file>. Post only when it prints
  "card ok"."""


def problems(body):
    out = []
    blocks = ASK_RX.findall(body or '')
    if not blocks: return ['no <!-- ukwr-ask {...} --> block in the body']
    if len(blocks) > 1: out.append('%d ukwr-ask blocks: the admin page reads only the first; use one' % len(blocks))
    try: j = json.loads(blocks[0])
    except ValueError as e: return out + ['the ukwr-ask block is not valid JSON (%s)' % str(e)[:80]]
    if not isinstance(j, dict): return out + ['the ukwr-ask block must be a JSON object']
    qs = j.get('questions')
    if not isinstance(qs, list) or not qs: return out + ['"questions" must be a list with 1 to %d questions' % L['questions_max']]
    if len(qs) > L['questions_max']: out.append('%d questions: at most %d per card (the admin page drops the rest)' % (len(qs), L['questions_max']))
    def length(where, v, n):
        v = re.sub(r'\s+', ' ', str(v if v is not None else '')).strip()
        if len(v) > n: out.append('%s is %d characters: at most %d (the admin page cuts it short)' % (where, len(v), n))
        return v
    length('then', j.get('then', ''), L['then'])
    ids = []
    for i, q in enumerate(qs, 1):
        w = 'question %d' % i
        if not isinstance(q, dict): out.append(w + ' is not an object'); continue
        qid = length(w + ' id', q.get('id') or '', L['id']); ids.append(qid or 'q%d' % i)
        if not length(w + ' q', q.get('q'), L['q']): out.append(w + ' has no "q"')
        length(w + ' why', q.get('why', ''), L['why'])
        opts = q.get('options')
        if not isinstance(opts, list): out.append(w + ' has no "options" list'); continue
        if len(opts) > L['options_max']: out.append('%s has %d options: at most %d (the admin page drops the rest)' % (w, len(opts), L['options_max']))
        good = [o for o in opts[:L['options_max']] if isinstance(o, dict) and str(o.get('label') or '').strip()]
        if len(good) < L['options_min']: out.append('%s has %d options with a label: at least %d' % (w, len(good), L['options_min']))
        oids = []
        for k, o in enumerate(opts, 1):
            if not isinstance(o, dict): out.append('%s option %d is not an object' % (w, k)); continue
            ow = '%s option %d' % (w, k)
            oids.append(length(ow + ' id', o.get('id') or '', L['id']) or chr(96 + k))
            if not length(ow + ' label', o.get('label'), L['label']): out.append(ow + ' has no "label"')
            length(ow + ' desc', o.get('desc', ''), L['desc'])
        if len(set(oids)) != len(oids): out.append(w + ' has two options with the same id')
        recs = [k for k, o in enumerate(opts) if isinstance(o, dict) and o.get('rec')]
        if len(recs) > 1: out.append(w + ' has more than one option marked "rec": true')
        if recs and recs[0] != 0: out.append(w + ': the recommended option must be listed first')
        if 'other' in q and not isinstance(q['other'], bool): out.append(w + ' "other" must be true or false')
    if len(set(ids)) != len(ids): out.append('two questions have the same id')
    return out


def main(argv):
    if len(argv) >= 2 and argv[1] == 'format':
        print(FORMAT.format(**L)); return 0
    if len(argv) == 3 and argv[1] == 'check':
        try: body = sys.stdin.read() if argv[2] == '-' else open(argv[2], encoding='utf-8').read()
        except OSError as e: print('card not read (%s)' % e); return 1
        bad = problems(body)
        if bad:
            for b in bad: print('card problem:', b)
            return 1
        n = len(json.loads(ASK_RX.findall(body)[0])['questions'])
        print('card ok: %d question%s' % (n, '' if n == 1 else 's')); return 0
    print(__doc__); return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
