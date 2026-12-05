#!/usr/bin/env python3
"""UKWR law box part-quote count v1 (5 Dec 2026, owner's yes: phone-first plan part 7b). Runs on Mondays on GitHub, free.
A count only: it reads the nightly law box check's running list on the status branch and writes the figures the owner used
to get from a Monday Claude run. It never fetches a page, never opens an issue, never wakes a task and never changes anything.

Background (3 Dec 2026): the law box check gained a finding kind "part_quote": a law box on a guide that quotes only part of
the subsection its words sit in, where the missing words are on no other box of the same guide. Those findings are kept
quiet (no alert) and build up on the running list until the owner asks for them to be fixed in one build (his plan: one
build in January 2027 if he has not chosen one sooner). This count tells him how many are waiting.

Usage: ukwr-part-quote-count.py OUT_DIR STATUS_DIR
  OUT_DIR     where report.json is written
  STATUS_DIR  a checkout of the status branch (reads law-box-check/state.json and law-box-check/report-latest.json)
Counts written (status row counts and report): open (part_quote findings open), guides (guides they sit on), new_7d (first
seen in the last 7 days), top_guides (the 10 guides with the most, [guide, n]), top_laws (the 5 laws with the most, by
link, [law, n]), rounds (whole trips of the site finished by the nightly check), whole_trip_done (true once a whole trip has
finished since 3 Dec 2026: until then the count still grows), last_night (when the nightly check last ran).
Result: always "ok" (it is a count, never a finding); "check looks broken" only when the files cannot be read."""
import sys, os, json, re, datetime, collections

VERSION = 'part-quote-count v1 (5 Dec 2026)'
if len(sys.argv) < 3:
    print(__doc__); sys.exit(1)
OUT, ST = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
today = now.date()

def law_name(url):
    """The law a link points at, without the provision: .../uksi/2020/312/regulation/3 -> uksi/2020/312"""
    m = re.search(r'legislation\.gov\.uk/([a-z]+/[0-9]{4}/[0-9]+|[a-z]+/[A-Za-z0-9]+/[0-9]+/[0-9]+)', url or '')
    return m.group(1) if m else (url or '')[:80]

rep = {'version': VERSION, 'at': now.isoformat(), 'result': 'ok', 'why': '', 'counts': {}}
try:
    state = json.load(open(os.path.join(ST, 'law-box-check', 'state.json'), encoding='utf-8'))
except Exception as e:
    rep['result'] = 'check looks broken'; rep['why'] = 'law-box-check/state.json could not be read: ' + str(e)[:80]
    json.dump(rep, open(os.path.join(OUT, 'report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('part-quote-count', rep['result'], rep['why']); sys.exit(1)
try:
    nightly = json.load(open(os.path.join(ST, 'law-box-check', 'report-latest.json'), encoding='utf-8'))
except Exception:
    nightly = {}

open_all = state.get('open') or {}
pq = {k: v for k, v in open_all.items() if k.startswith('part_quote|')}
by_guide = collections.Counter(); by_law = collections.Counter(); new_7d = 0
week_ago = (today - datetime.timedelta(days=7)).isoformat()
for k, first in pq.items():
    parts = k.split('|')
    guide = parts[1] if len(parts) > 1 else ''
    url = parts[2] if len(parts) > 2 else ''
    by_guide[guide] += 1; by_law[law_name(url)] += 1
    if str(first) >= week_ago: new_7d += 1
rounds = int(str(state.get('rounds') or 0) or 0)
counts = {'open': len(pq), 'guides': len(by_guide), 'new_7d': new_7d,
          'top_guides': [[g, n] for g, n in by_guide.most_common(10)], 'top_laws': [[l, n] for l, n in by_law.most_common(5)],
          'rounds': rounds, 'whole_trip_done': rounds >= 1, 'open_all_kinds': len(open_all),
          'last_night': str(nightly.get('at') or state.get('at') or ''), 'left_this_round': nightly.get('left_this_round'),
          'kinds_last_night': nightly.get('kinds') or {}}
rep['counts'] = counts
if not pq:
    rep['why'] = 'no part-quote findings open'
else:
    rep['why'] = '%d part-quote findings open on %d guides, %d new this week; %s' % (
        len(pq), len(by_guide), new_7d,
        'the nightly check has been round the whole site %d time%s' % (rounds, '' if rounds == 1 else 's') if rounds else 'the nightly check has not yet been round the whole site once, so the count still grows')
    if (today - datetime.date(2026, 12, 5)).days >= 0 and today >= datetime.date(2027, 1, 5):
        rep['why'] += '. The January build is due: say "build the law box part-quote fixes" in a UKWR chat'
    else:
        rep['why'] += '. To fix them now, say "build the law box part-quote fixes" in a UKWR chat; otherwise they wait for the January build'
json.dump(rep, open(os.path.join(OUT, 'report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('part-quote-count', rep['result'], json.dumps({k: v for k, v in counts.items() if k not in ('top_guides', 'top_laws', 'kinds_last_night')}, sort_keys=True), rep['why'])
sys.exit(0)
