#!/usr/bin/env python3
"""UKWR page watch join (19 Dec 2026, the owner's yes: "Yes please do").

The page watch reads the official pages in four parts side by side (govuk, ni, scot, rest: tools/ukwr-page-watch.py --part=),
each with its own 6 hours, so one slow site can no longer stop the whole run (18 Dec 2026: run 71 was cut off at 6 hours and
saved nothing). This joins the parts into the one report and one fingerprints file the page watch has always saved, and adds
the notice block (the issue's words and findings mark) once, for the whole run.

Usage: ukwr-page-watch-join.py OUT_DIR PREVIOUS_FINGERPRINTS.json.gz|- PART_DIR...
A part with no report but its urls.json (stopped by GitHub): its pages are listed unread (status 'part-stopped') and keep
their last fingerprints. A part with neither (it never started reading): its sites keep their last fingerprints and the part is
named under parts_missing. Exit 1 when any part is missing or stopped, so the Checks tab shows it; the other parts' findings
are still saved and reported.
"""
import sys, os, json, gzip

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

OUT, PREV, PARTS = sys.argv[1], sys.argv[2], sys.argv[3:]
os.makedirs(OUT, exist_ok=True)
old = json.load(gzip.open(PREV, 'rt', encoding='utf-8')) if PREV != '-' and os.path.exists(PREV) else {}

LISTS = ('changed', 'gone', 'unread', 'new_pages', 'help_changed', 'help_gone')
SUMS = ('pages', 'read', 'help_pages', 'help_read', 'out_of_time')
rep = {k: [] for k in LISTS}
rep.update({k: 0 for k in SUMS})
rep.update({'baseline': not old, 'gave_up': [], 'parts': {}, 'parts_missing': [], 'parts_stopped': []})
store, covered, bad = {}, set(), 0
for d in PARTS:
    name = os.path.basename(d.rstrip('/')).replace('page-watch-', '')
    rp, fp, up = os.path.join(d, 'report.json'), os.path.join(d, 'fingerprints.json.gz'), os.path.join(d, 'urls.json')
    if os.path.exists(rp) and os.path.exists(fp):
        r = json.load(open(rp, encoding='utf-8'))
        for k in LISTS: rep[k] += r.get(k, [])
        for k in SUMS: rep[k] += r.get(k, 0) or 0
        rep['gave_up'] += r.get('gave_up', [])
        rep['parts'][name] = {'pages': r.get('pages', 0), 'read': r.get('read', 0), 'minutes': r.get('minutes'),
                              'out_of_time': r.get('out_of_time', 0), 'gave_up': r.get('gave_up', [])}
        part_store = json.load(gzip.open(fp, 'rt', encoding='utf-8'))
        store.update(part_store); covered |= set(part_store)
    elif os.path.exists(up):
        urls = json.load(open(up)); bad += 1; rep['parts_stopped'].append(name)
        rep['unread'] += [{'url': u, 'status': 'part-stopped', 'boxes': 0} for u in urls]
        rep['pages'] += len(urls); covered |= set(urls)
        rep['parts'][name] = {'pages': len(urls), 'read': 0, 'stopped': True}
    else:
        bad += 1; rep['parts_missing'].append(name)
# every page a part did not save keeps its last fingerprint, so the next run still compares
for u, v in old.items():
    if u not in store: store[u] = dict(v, kept=True) if v.get('status') == '200' else v
rep['gave_up'] = sorted(set(rep['gave_up']))

import ukwr_notice
notice_for = ukwr_notice.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ukwr-page-watch.py'))['notice_for']   # one source: the page watch script
ukwr_notice.attach(rep, 'page-watch', notice_for)
json.dump(store, gzip.open(os.path.join(OUT, 'fingerprints.json.gz'), 'wt', encoding='utf-8'))
json.dump(rep, open(os.path.join(OUT, 'report.json'), 'w'), ensure_ascii=False, indent=1)
print('pages', rep['pages'], 'read', rep['read'], 'baseline' if rep['baseline'] else 'compared', 'changed', len(rep['changed']),
      'with lost boxes', sum(1 for c in rep['changed'] if c.get('boxes_no_longer_on_page')), 'gone', len(rep['gone']),
      'unread', len(rep['unread']), 'new', len(rep['new_pages']))
for n, p in sorted(rep['parts'].items()): print('part', n, json.dumps(p))
if rep['gave_up']: print('gave up on (timed out again and again):', ', '.join(rep['gave_up']))
if bad:
    why = 'Page watch part %s did not finish (GitHub stopped it or it never started). The other parts were read and saved; their findings are in report-latest.json. The check runs again at its next time.' % ', '.join(rep['parts_stopped'] + rep['parts_missing'])
    open(os.path.join(OUT, 'why.txt'), 'w').write(why)
    print('::warning::' + why)
sys.exit(1 if bad else 0)
