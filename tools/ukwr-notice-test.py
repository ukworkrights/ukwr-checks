#!/usr/bin/env python3
"""Test for single source plan step 4 (10 Dec 2026): the check says what it found, one reporter says it. Sends nothing.

For EVERY check, sample reports (clean, finding, broken, failed, and the special cases: carried findings, the waiting
list, baseline runs, the quote check's heads-up, re-check and "not on the linked page", an open issue already there) go
through the whole path a check's save step takes: tools/ukwr-status-write.py writes the status row and the files on the
status branch, then tools/ukwr-notify.py writes the issue (or a comment on the open one), the findings mark and the wake.

The pin (key "step4" in tools/ukwr-registry-pin.json) was written by the code BEFORE step 4, from the report each check
wrote then. The test gives today's code the report each check writes NOW (its own notice block, and its own result for
the checks that decide it, made by the check's notice_for and verdict_for, read from the check script without running it)
and asks for byte-identical output: the status row, the status-write line, every file on the status branch (reports
compared without the new keys), the issue title and body, the findings mark, who is woken and with what text.

Usage: ukwr-notice-test.py                    (the test)
       ukwr-notice-test.py --pin OLD_TOOLS     (write the pin from the tools folder as it was before step 4)
"""
import json, os, re, subprocess, sys, tempfile, shutil, copy

HERE = os.path.dirname(os.path.abspath(__file__))
PIN = os.path.join(HERE, 'ukwr-registry-pin.json')
sys.path.insert(0, HERE)
import ukwr_wake, ukwr_registry as R, ukwr_notice as N
P = F = 0
def check(name, ok, why=''):
    global P, F
    if ok: P += 1; print('ok  ', name)
    else: F += 1; print('FAIL', name, str(why)[:900])

URL_A = ukwr_wake.URL_START + 'trig_a/fire'
URL_C = ukwr_wake.URL_START + 'trig_c/fire'

# Runs a script with: the clock fixed (UKWR_FAKE_NOW), GitHub answered by a stand-in (open issues from UKWR_FAKE_OPEN, every
# other list empty, every write recorded), and the AI summary answered with a hash of the question (so the items it is
# given are pinned too).
RUNNER = r'''
import sys, os, json, io, hashlib, datetime, urllib.request, runpy
FIX = datetime.datetime.fromisoformat(os.environ['UKWR_FAKE_NOW'])
class FDT(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return FIX.astimezone(tz) if tz else FIX.replace(tzinfo=None)
datetime.datetime = FDT
posts = []
class R(io.BytesIO):
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False
def fake(rq, timeout=None):
    url = rq.full_url if hasattr(rq, 'full_url') else str(rq)
    data = rq.data if hasattr(rq, 'data') else None
    path = url.split('/repos/', 1)[-1].split('/', 2)[-1]
    if data is not None:
        posts.append({'path': path, 'method': rq.get_method(), 'data': json.loads(data.decode())})
        return R(json.dumps({'html_url': 'https://github.com/test/issues/1', 'number': 1}).encode())
    if path.startswith('issues?state=open'):
        return R(os.environ.get('UKWR_FAKE_OPEN', '[]').encode())
    return R(b'[]')
urllib.request.urlopen = fake
out = sys.argv[1]; sys.argv = sys.argv[2:]
sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])))
import ukwr_ai
ukwr_ai.ask = lambda p, n=300, tag='': 'SUMMARY ' + hashlib.sha1(p.encode()).hexdigest()[:12]
code = 0
try:
    runpy.run_path(sys.argv[0], run_name='__main__')
except SystemExit as e:
    code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
json.dump({'posts': posts, 'code': code}, open(out, 'w'))
'''

T = '2026-12-10T04:47:00+00:00'            # a Thursday
MON = '2026-12-07T08:05:00+00:00'          # a Monday (the coming up heads-up)
G = 'https://www.gov.uk/'


def pw_rep(**k):
    r = {'pages': 4100, 'read': 4000, 'changed': [], 'gone': [], 'unread': [], 'new_pages': [], 'baseline': False}
    r.update(k); return r


def gq_rep(**k):
    r = {'seen': 40, 'changed': [], 'since': '2026-12-10T04:30:00Z', 'until': '2026-12-10T04:45:00Z', 'ourGovukPages': 900,
         'box_check': {'checked': 0, 'ok': 0, 'changed': [], 'gone': [], 'unread': []}}
    r.update(k); return r


def qc_rep(**k):
    r = {'boxes': 37000, 'urls': 2100, 'checked': 36000, 'ok': 36000, 'changed': [], 'gone': [], 'unread': [],
         'not_on_linked_page': [], 'only_in_child_page': []}
    r.update(k); return r


def lb_rep(**k):
    r = {'at': T, 'boxes': 12000, 'links': 3000, 'checked_tonight': 300, 'requests': 310, 'left_this_round': 2700, 'stopped': '',
         'kinds': {}, 'read_first_for_dates': 0, 'open': 4, 'baseline': False, 'new': [], 'new_count': 0, 'found_tonight': []}
    r.update(k); return r


def sp_rep(**k):
    r = {'at': T, 'pages': 900, 'guides': 700, 'kinds': {}, 'nation_mix_sections': 3, 'differ_blocks_marked': 2, 'help_links': 80,
         'help_unread': 1, 'help_dead_once': 0, 'internal_links': 9000, 'redirects': 0, 'open': 2, 'new_count': 0, 'new': [],
         'found': [], 'baseline': False, 'reviewed_count': 0, 'reviewed': []}
    r.update(k); return r


def su_rep(**k):
    r = {'mode': 'up', 'at': T, 'liveBuild': 'v945', 'pages': [{'url': 'https://ukworkrights.co.uk/', 'status': '200', 'ms': 300, 'ok': True}] * 5,
         'failed': [], 'failedBefore': 0, 'down': False, 'slowestMs': 300}
    r.update(k); return r


def sl_rep(**k):
    r = {'mode': 'links', 'at': T, 'pages': 900, 'pagesBad': [], 'linksChecked': 9000, 'pdfsChecked': 400, 'pdfList': [], 'broken': [], 'brokenPdfs': []}
    r.update(k); return r


def ss_rep(**k):
    r = {'mode': 'seo', 'at': T, 'pages': 900, 'issues': [], 'issueCount': 0, 'certDaysLeft': 60}
    r.update(k); return r


def cu_rep(**k):
    r = {'at': T, 'items': [{'id': 'x'}] * 12, 'new_7d': 0, 'added_today': 0, 'sources_failed': 1, 'sources_total': 9,
         'ai_usage': {'calls': 3, 'input_tokens': 900, 'output_tokens': 80}, 'ai_dropped': 0}
    r.update(k); return r


def dl_rep(due=(), guides=700, boxes=9000, nxt='2026-12-19', n7=0):
    due = [dict(x) for x in due]
    counts = {'guides': guides, 'boxes': boxes, 'dates': 30, 'today': len(due), 'today_table_rows': 0, 'changed': len(due),
              'next_7_days': n7, 'law_dates': 2, 'next': nxt}
    return {'at': T, 'today': '2026-12-10', 'guides': guides, 'boxes': boxes, 'dates': [], 'due': due, 'due_table': [],
            'new': [dict(x, key=x['id'] + '|2026-12-10') for x in due], 'told': [x['id'] for x in due], 'law_soon': [], 'counts': counts}


def wp_rep(lists=(), paras=(), headings=5100, complete=5000):
    return {'headings': headings, 'complete': complete, 'unread': 3, 'ok_skipped': 1,
            'list': [dict(x) for x in lists], 'paragraph': [dict(x) for x in paras]}


LOST = {'url': G + 'a', 'boxes_no_longer_on_page': [['guide-a.html', 'Our quoted words on page a']], 'added': ['new line 1', 'new line 2']}
OTHER = {'url': G + 'b', 'added': ['menu']}
GONE = {'url': G + 'c'}
QBOX = {'url': G + 'd', 'guide': 'guide-d.html', 'ours': 'Quoted words in box d', 'first': 'Quoted words in box d', 'now': 'Now different'}
WAIT = {'items': [{'url': G + 'a', 'guide': 'guide-a.html', 'first': 'Our quoted words on page a', 'kind': 'box', 'pr': 300,
                   'build': 'v946', 'status': 'waiting', 'added': '2026-12-09T10:00:00+00:00'}]}
WP_L = {'key': 'list|guide-w|h|u', 'guide': 'guide-w.html', 'heading': 'H', 'url': G + 'w', 'quoted': 2, 'of': 4, 'long_list': False, 'left_out': ['x']}
WP_P = {'key': 'para|guide-w|h|u', 'guide': 'guide-w.html', 'heading': 'H', 'url': G + 'w', 'whole': 'words'}
OPEN_PW = [{'number': 77, 'title': 'Page watch 2026-12-09: 1 official pages changed, 0 gone', 'body': 'old\n\nFindings mark: 0000000000'}]
OPEN_GQ = [{'number': 78, 'title': 'GOV.UK quick check 2026-12-10 04:00: 1 of our boxes no longer match, 0 pages gone', 'body': 'x'}]

# (case, job, report as the check wrote it BEFORE step 4 (None: no report), exit code, status branch files, extra env)
CASES = [
    ('page-watch clean', 'page-watch', pw_rep(changed=[OTHER]), 0, {}, {}),
    ('page-watch finding', 'page-watch', pw_rep(changed=[LOST, OTHER], gone=[GONE], unread=[{'url': G + 'u'}]), 0, {}, {}),
    ('page-watch finding, open issue (comment)', 'page-watch', pw_rep(changed=[LOST], gone=[]), 0, {}, {'UKWR_FAKE_OPEN': OPEN_PW}),
    ('page-watch finding built and waiting', 'page-watch', pw_rep(changed=[dict(LOST, carried='2026-12-09T08:00:00+00:00')], gone=[GONE]), 0, {'waiting/waiting.json': WAIT}, {}),
    ('page-watch carried finding', 'page-watch', pw_rep(changed=[], gone=[]), 0,
     {'page-watch/open-findings.json': {'items': [{'key': 'gone|' + G + 'c||""', 'kind': 'gone', 'item': GONE, 'first_seen': '2026-12-09T20:47:00+00:00', 'run_url': 'x'}]}},
     {'UKWR_FAKE_OPEN': OPEN_PW}),
    ('page-watch baseline', 'page-watch', pw_rep(baseline=True, changed=[LOST]), 0, {}, {}),
    ('page-watch broken', 'page-watch', pw_rep(read=100), 0, {}, {}),
    ('page-watch failed', 'page-watch', None, 1, {}, {'UKWR_FAIL_WHY': 'Page watch did not run: lock code'}),
    ('govuk-quick clean', 'govuk-quick', gq_rep(), 0, {}, {}),
    ('govuk-quick finding', 'govuk-quick', gq_rep(changed=[{'url': G + 'd'}], box_check={'checked': 4, 'ok': 3, 'changed': [QBOX], 'gone': [], 'unread': []}), 0, {}, {}),
    ('govuk-quick box check error', 'govuk-quick', gq_rep(changed=[{'url': G + 'd'}], box_check={'error': 'quote check failed'}), 0, {}, {}),
    ('govuk-quick carried, alert open', 'govuk-quick', gq_rep(), 0,
     {'govuk-quick/open-findings.json': {'items': [{'key': 'changed|' + G + 'd|Quoted words in box d|""', 'kind': 'changed', 'item': QBOX, 'first_seen': '2026-12-10T03:00:00+00:00', 'run_url': 'x'}]}},
     {'UKWR_FAKE_OPEN': OPEN_GQ}),
    ('govuk-quick failed', 'govuk-quick', gq_rep(), 1, {}, {}),
    ('quote-check clean', 'quote-check', qc_rep(), 0, {}, {}),
    ('quote-check finding', 'quote-check', qc_rep(ok=35997, changed=[QBOX, dict(QBOX, ours='Other box', first='Other box words here')], gone=[GONE]), 0, {}, {}),
    ('quote-check finding built and waiting', 'quote-check', qc_rep(changed=[dict(QBOX, url=G + 'a', guide='guide-a.html', first='Our quoted words on page a')]), 0, {'waiting/waiting.json': WAIT}, {}),
    ('quote-check not on linked page', 'quote-check', qc_rep(not_on_linked_page=[{'url': G + 'e', 'guide': 'guide-e.html', 'ours': 'Words e'}]), 0,
     {'quote-check/where-runs.json': {'runs': 3}, 'quote-check/report-latest.json': qc_rep()}, {}),
    ('quote-check heads-up', 'quote-check', qc_rep(unread=[{'url': 'https://www.sssc.uk.com/x', 'boxes': 9}]), 0,
     {'quote-check/unread-hosts.json': {'www.sssc.uk.com': {'since': '2026-11-20', 'told': False, 'boxes': 9}}}, {}),
    ('quote-check re-check all clear', 'quote-check', qc_rep(recheck={'at': T, 'live_build': 'v945', 'sources': 2, 'boxes': 5, 'ok': 5, 'changed': 0, 'gone': 0, 'unread': 0}), 0,
     {'status/quote-check.json': {'job': 'quote-check', 'ran_at': '2026-12-10T02:41:00+00:00', 'due_again_by': '2026-12-14T08:41:00+00:00', 'live_build': 'v944', 'last_full_run_at': '2026-12-10T02:41:00+00:00'}},
     {'UKWR_RECHECK': '1', 'UKWR_LIVE_BUILD': 'v945', 'UKWR_FAKE_OPEN': [{'number': 79, 'title': 'Quote check 2026-12-10: 1 boxes no longer match, 0 sources gone', 'body': 'x'}]}),
    ('quote-check re-check still flagged', 'quote-check', qc_rep(changed=[QBOX], recheck={'at': T, 'live_build': 'v945', 'sources': 1, 'boxes': 1, 'ok': 0, 'changed': 1, 'gone': 0, 'unread': 0}), 0,
     {}, {'UKWR_RECHECK': '1', 'UKWR_LIVE_BUILD': 'v945'}),
    ('quote-check broken', 'quote-check', qc_rep(checked=1000), 0, {}, {}),
    ('quote-check failed', 'quote-check', None, 1, {}, {}),
    ('site-up clean', 'site-up', su_rep(), 0, {}, {}),
    ('site-up finding', 'site-up', su_rep(failed=['https://ukworkrights.co.uk/'], down=True), 0, {}, {}),
    ('site-up broken', 'site-up', su_rep(pages=[{'url': 'x', 'status': '200', 'ms': 1, 'ok': True}]), 0, {}, {}),
    ('site-up failed', 'site-up', None, 1, {}, {}),
    ('site-links clean', 'site-links', sl_rep(), 0, {}, {}),
    ('site-links finding', 'site-links', sl_rep(pagesBad=[{'url': 'https://ukworkrights.co.uk/x.html'}], broken=[{'url': 'https://ukworkrights.co.uk/y.pdf', 'status': '404'}],
                                                brokenPdfs=[{'url': 'https://ukworkrights.co.uk/y.pdf'}]), 0, {}, {}),
    ('site-links finding, pages only', 'site-links', sl_rep(pagesBad=[{'url': 'https://ukworkrights.co.uk/x.html'}]), 0, {}, {}),
    ('site-links broken', 'site-links', sl_rep(pages=40), 0, {}, {}),
    ('site-links failed', 'site-links', sl_rep(), 1, {}, {}),
    ('site-seo clean', 'site-seo', ss_rep(), 0, {}, {}),
    ('site-seo finding', 'site-seo', ss_rep(issues=[{'url': 'https://ukworkrights.co.uk/z.html', 'detail': 'two h1'}], issueCount=1), 0, {}, {}),
    ('site-seo certificate', 'site-seo', ss_rep(certDaysLeft=12), 0, {}, {}),
    ('site-seo no certificate days', 'site-seo', dict(ss_rep(issues=[{'url': 'u', 'detail': 'd'}], issueCount=1), certDaysLeft=None), 0, {}, {}),
    ('site-seo failed', 'site-seo', None, 1, {}, {}),
    ('coming-up clean', 'coming-up', cu_rep(), 0, {}, {}),
    ('coming-up Monday heads-up', 'coming-up', cu_rep(new_7d=2, added_today=1), 0, {}, {'UKWR_FAKE_NOW': MON}),
    ('coming-up credit low', 'coming-up', cu_rep(ai_usage={'calls': 1, 'input_tokens': 1, 'output_tokens': 1, 'credit_low': True}), 0, {}, {}),
    ('coming-up broken', 'coming-up', cu_rep(sources_failed=6), 0, {}, {}),
    ('coming-up failed', 'coming-up', None, 1, {}, {}),
    ('dated-lines clean', 'dated-lines', dl_rep(n7=2), 0, {}, {}),
    ('dated-lines clean, no next date', 'dated-lines', dl_rep(nxt=''), 0, {}, {}),
    ('dated-lines finding', 'dated-lines', dl_rep(due=[{'id': 'd1', 'date': '2026-12-10', 'guide': 'guide-h.html', 'box_title': 'Pay', 'heading': 'Pay rates', 'url': G + 'h', 'words': 'from 10 December 2026 ' * 20},
                                                       {'id': 'd2', 'date': '2026-12-09', 'guide': 'guide-k.html', 'heading': 'Leave', 'url': G + 'k', 'words': 'from 9 December'}]), 0, {}, {}),
    ('dated-lines broken', 'dated-lines', dl_rep(guides=50), 0, {}, {}),
    ('dated-lines failed', 'dated-lines', dl_rep(guides=50), 1, {}, {}),
    ('law-box-check clean', 'law-box-check', lb_rep(stopped='stopped politely: 300 requests'), 0, {}, {}),
    ('law-box-check finding', 'law-box-check', lb_rep(new=[{'url': 'https://www.legislation.gov.uk/ukpga/1996/18/section/1', 'key': 'k1', 'detail': 'not in force', 'kind': 'not_in_force'}],
                                                      new_count=1, kinds={'not_in_force': 1}), 0, {}, {}),
    ('law-box-check baseline', 'law-box-check', lb_rep(baseline=True, new=[{'url': 'https://www.legislation.gov.uk/x', 'key': 'k2'}], new_count=1), 0, {}, {}),
    ('law-box-check broken', 'law-box-check', lb_rep(boxes=900), 0, {}, {}),
    ('law-box-check failed', 'law-box-check', None, 1, {}, {'UKWR_FAIL_WHY': 'Law box check did not run: lock code'}),
    ('site-pages clean', 'site-pages', sp_rep(), 0, {}, {}),
    ('site-pages finding', 'site-pages', sp_rep(new=[{'page': 'guide-f.html', 'key': 'dead_end|guide-f', 'detail': 'no help link', 'kind': 'dead_end'}], new_count=1, kinds={'dead_end': 1}), 0, {}, {}),
    ('site-pages baseline', 'site-pages', sp_rep(baseline=True, new=[{'page': 'guide-g.html', 'key': 'k'}], new_count=1), 0, {}, {}),
    ('site-pages broken', 'site-pages', sp_rep(pages=10), 0, {}, {}),
    ('site-pages failed', 'site-pages', sp_rep(), 1, {}, {}),
    ('whole-passage clean', 'whole-passage', wp_rep(lists=[WP_L]), 0, {'whole-passage/report-latest.json': wp_rep(lists=[WP_L])}, {}),
    ('whole-passage finding', 'whole-passage', wp_rep(lists=[WP_L, dict(WP_L, long_list=True, key='long')], paras=[WP_P]), 0, {'whole-passage/report-latest.json': wp_rep(lists=[WP_L])}, {}),
    ('whole-passage baseline', 'whole-passage', wp_rep(lists=[WP_L]), 0, {}, {}),
    ('whole-passage broken', 'whole-passage', wp_rep(headings=100), 0, {'whole-passage/report-latest.json': wp_rep()}, {}),
    ('whole-passage failed', 'whole-passage', None, 1, {}, {}),
    ('law-applied clean', 'law-applied', {'result': 'ok', 'why': '4 of 4 not yet applied', 'counts': {'not_yet': 4, 'done': 0, 'changed': 0}, 'new': [], 'woken': []}, 0, {}, {}),
    ('law-applied finding', 'law-applied', {'result': 'findings', 'why': 'item 1 applied: task A woken', 'counts': {'changed': 2, 'not_yet': 3, 'done': 0},
                                            'new': [{'name': 'Item 1', 'detail': 'applied', 'guides': ['guide-i.html'], 'url': 'https://www.legislation.gov.uk/i', 'plan': 're-quote'},
                                                    {'name': 'Item 4', 'detail': 'nidirect changed', 'guides': ['guide-j.html', 'guide-k.html'], 'url': 'https://www.nidirect.gov.uk/j', 'plan': 'owner decides'}],
                                            'woken': ['task A woken (test)', 'task C woken (test)']}, 0, {}, {}),
    ('law-applied broken', 'law-applied', {'result': 'check looks broken', 'why': 'legislation.gov.uk could not be read', 'counts': {}}, 0, {}, {}),
    ('law-applied failed', 'law-applied', None, 1, {}, {}),
    ('download-watch clean', 'download-watch', {'result': 'ok', 'why': '6 files read, none changed', 'counts': {'files': 6, 'changed': 0}, 'new': []}, 0, {}, {}),
    ('download-watch finding', 'download-watch', {'result': 'findings', 'why': '1 changed', 'counts': {'files': 6, 'changed': 1},
                                                  'new': [{'name': 'Acas letter', 'detail': 'changed', 'page': 'https://www.acas.org.uk/x', 'new_document': 'download-watch/files/x.docx',
                                                           'new_words': 'download-watch/files/x.txt', 'pages': ['letter-x.html'], 'taken_out': ['old line {name}'], 'added': ['new line']}],
                                                  'woken': ['task A woken (test)']}, 0, {}, {}),
    ('download-watch finding, nobody woken', 'download-watch', {'result': 'findings', 'why': '2 changed', 'counts': {'files': 6, 'changed': 2},
                                                                'new': [{'name': 'Form A', 'detail': 'changed', 'page': 'p', 'new_document': 'd', 'new_words': 'w', 'pages': []},
                                                                        {'name': 'Form B', 'detail': 'new', 'page': 'p2', 'new_document': 'd2', 'new_words': 'w2'}]}, 0, {}, {}),
    ('download-watch failed', 'download-watch', None, 1, {}, {}),
    ('inbox-look finding', 'inbox-look', {'result': 'findings', 'why': '2 new emails: inbox task woken', 'counts': {'new': 2}}, 0, {}, {}),
    ('inbox-look clean', 'inbox-look', {'result': 'ok', 'why': 'nothing new', 'counts': {'new': 0}}, 0, {}, {}),
    ('inbox-look failed', 'inbox-look', None, 1, {}, {}),
    ('part-quote-count finding', 'part-quote-count', {'result': 'findings', 'why': 'a count', 'counts': {'boxes': 9}}, 0, {}, {}),
    ('part-quote-count clean', 'part-quote-count', {'result': 'ok', 'why': 'a count', 'counts': {'boxes': 9}}, 0, {}, {}),
    ('part-quote-count failed', 'part-quote-count', None, 1, {}, {}),
    ('second-check finding', 'second-check', {'result': 'findings', 'why': 'shadow', 'counts': {'read': 40}}, 0, {}, {}),
    ('second-check clean', 'second-check', {'result': 'ok', 'why': 'shadow', 'counts': {'read': 40}}, 0, {}, {}),
    ('second-check failed', 'second-check', None, 1, {}, {}),
]
DUE = {'govuk-quick': '0.05', 'site-up': '0.0625', 'quote-check': '4', 'site-seo': '7', 'whole-passage': '7'}
NEW_KEYS = ('notice', 'result', 'why', 'counts')      # report keys the checks write now; compared through the status row


def script_of(job):
    c = R.check(job)
    return os.path.join(HERE, os.path.basename(c['script'])) if c and c.get('script') else None


def now_report(job, rep, when):
    """The report the check writes now: the old report plus its own verdict and notice (from the check script)."""
    rep = copy.deepcopy(rep)
    s = script_of(job)
    if not s: return rep
    f = N.load(s)
    if f['verdict_for']:
        import datetime
        rep['result'], rep['why'], rep['counts'] = f['verdict_for'](job, rep, datetime.datetime.fromisoformat(when))
    if f['notice_for']:
        rep['notice'] = f['notice_for'](job, rep)
    return rep


def strip_report(t):
    try: d = json.loads(t)
    except Exception: return t
    if isinstance(d, dict):
        for k in NEW_KEYS: d.pop(k, None)
    return json.dumps(d, sort_keys=True, ensure_ascii=False)


def run_case(tmp, tools, case, job, rep, rc, files, env_x, now_shape):
    base = os.path.join(tmp, re.sub(r'\W+', '_', case))
    out, st = os.path.join(base, 'out'), os.path.join(base, 'st')
    os.makedirs(out); os.makedirs(st)
    when = env_x.get('UKWR_FAKE_NOW', T)
    if rep is not None:
        r_ = now_report(job, rep, when) if now_shape else rep
        json.dump(r_, open(os.path.join(out, 'report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for p, c in files.items():
        os.makedirs(os.path.dirname(os.path.join(st, p)), exist_ok=True)
        json.dump(c, open(os.path.join(st, p), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    runner = os.path.join(tmp, 'runner.py')
    if not os.path.exists(runner): open(runner, 'w').write(RUNNER)
    cap = os.path.join(base, 'wakes.jsonl')
    env = {k: v for k, v in os.environ.items() if not k.startswith(('ROUTINE_', 'ANTHROPIC', 'GROQ', 'UKWR_', 'GITHUB_'))}
    env.update(GITHUB_TOKEN='test', GITHUB_REPOSITORY='ukworkrights/ukwr-checks', UKWR_WAKE_TEST_FILE=cap, UKWR_FAKE_NOW=when,
               ROUTINE_FIRE_URL=URL_A, ROUTINE_FIRE_TOKEN='tok', ROUTINE_C_URL=URL_C, ROUTINE_C_TOKEN='tok', PYTHONDONTWRITEBYTECODE='1')
    for k, v in env_x.items(): env[k] = v if isinstance(v, str) else json.dumps(v)
    so = os.path.join(base, 'sw.json')
    a = subprocess.run([sys.executable, '-I', runner, so, os.path.join(tools, 'ukwr-status-write.py'), job, out, st, str(rc), 'local', DUE.get(job, '1'), 'test'],
                       capture_output=True, text=True, env=env, timeout=120)
    sw = json.load(open(so)) if os.path.exists(so) else {'posts': [], 'code': 'none'}
    res = {'sw_stdout': a.stdout.strip().splitlines(), 'sw_code': sw['code'], 'sw_posts': sw['posts']}
    if a.stderr.strip(): res['sw_stderr'] = a.stderr.strip()[-400:]
    no = os.path.join(base, 'nt.json')
    b = subprocess.run([sys.executable, '-I', runner, no, os.path.join(tools, 'ukwr-notify.py'), job, os.path.join(st, 'status', job + '.json')],
                       capture_output=True, text=True, env=env, timeout=120)
    nt = json.load(open(no)) if os.path.exists(no) else {'posts': [], 'code': 'none'}
    res.update(nt_stdout=b.stdout.strip().splitlines(), nt_posts=nt['posts'])
    if b.stderr.strip(): res['nt_stderr'] = b.stderr.strip()[-400:]
    res['wakes'] = [{'task': w['task'], 'text': w['body']['text']} for w in (json.loads(l) for l in open(cap))] if os.path.exists(cap) else []
    fl = {}
    for d, _, fs in os.walk(st):
        for f in fs:
            p = os.path.relpath(os.path.join(d, f), st)
            t = open(os.path.join(d, f), encoding='utf-8').read()
            fl[p] = strip_report(t) if re.match(r'[^/]+/(report-latest|reports/[^/]+)\.json$', p) else t
    res['files'] = fl
    return res


def run_all(tools, now_shape):
    tmp = tempfile.mkdtemp()
    try:
        return {c[0]: run_case(tmp, tools, *c, now_shape=now_shape) for c in CASES}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def mark_of(r):
    for p in r['nt_posts']:
        m = re.search(r'Findings mark: ([0-9a-f]{10})', p['data'].get('body', ''))
        if m: return m.group(1)
    return None


def main():
    if '--pin' in sys.argv:
        old = sys.argv[sys.argv.index('--pin') + 1]
        pin = json.load(open(PIN, encoding='utf-8')) if os.path.exists(PIN) else {}
        pin['step4'] = run_all(old, now_shape=False)
        json.dump(pin, open(PIN, 'w', encoding='utf-8'), indent=1, ensure_ascii=False, sort_keys=True)
        print('pin written (step4, %d cases):' % len(pin['step4']), PIN); return 0
    pin = json.load(open(PIN, encoding='utf-8'))['step4']
    now = run_all(HERE, now_shape=True)
    for name, *_ in CASES:
        a, b = pin.get(name), now[name]
        if a is None: check('%s: in the pin' % name, False, 'run --pin'); continue
        for part in ('sw_stdout', 'sw_code', 'sw_posts', 'nt_stdout', 'nt_posts', 'wakes'):
            check('%s: same %s as before step 4' % (name, part), a[part] == b[part], {'before': a[part], 'after': b[part]})
        check('%s: same findings mark' % name, mark_of(a) == mark_of(b), (mark_of(a), mark_of(b)))
        check('%s: same files on the status branch' % name, a['files'] == b['files'],
              {k: (a['files'].get(k, '-')[:300], b['files'].get(k, '-')[:300]) for k in set(a['files']) | set(b['files']) if a['files'].get(k) != b['files'].get(k)})
        check('%s: nothing written to stderr' % name, not b.get('sw_stderr') and not b.get('nt_stderr'), (b.get('sw_stderr'), b.get('nt_stderr')))
    # the pin covers what it should
    jobs = {c[1] for c in CASES}
    check('every check in the registry with a script has cases', all(c['id'] in jobs for c in R.checks() if c.get('script')), sorted(c['id'] for c in R.checks() if c.get('script') and c['id'] not in jobs))
    issues = [n for n in pin if pin[n]['nt_posts']]
    check('the pin opens issues, adds comments and closes issues (all three paths covered)',
          any(p['path'] == 'issues' for n in issues for p in pin[n]['nt_posts']) and any(p['path'].endswith('/comments') and 'New findings on this run' in p['data']['body'] for n in issues for p in pin[n]['nt_posts'])
          and any(p.get('method') == 'PATCH' for n in issues for p in pin[n]['nt_posts']), issues)
    check('the pin wakes task A and task C', {w['task'] for n in pin for w in pin[n]['wakes']} == {'A', 'C'})
    check('the pin carries a finding and moves one to the waiting list',
          any('"carried"' in pin[n]['files'].get(j + '/report-latest.json', '') for n in pin for j in ('page-watch', 'govuk-quick'))
          and any('"waiting_pr": 300' in pin[n]['files'].get(j + '/report-latest.json', '') for n in pin for j in ('page-watch', 'quote-check')))

    # the reporters hold no per-check branches any more
    nt = open(os.path.join(HERE, 'ukwr-notify.py'), encoding='utf-8').read()
    sw = open(os.path.join(HERE, 'ukwr-status-write.py'), encoding='utf-8').read()
    for j in [c['id'] for c in R.checks()]:
        check('notify: no branch of its own for %s' % j, "job == '%s'" % j not in nt and "job in ('%s'" % j not in nt)
    LEFT = ('page-watch', 'govuk-quick', 'quote-check', 'whole-passage')   # their result depends on the status branch (carried, waiting, earlier runs)
    for j in [c['id'] for c in R.checks()]:
        has = ("elif job == '%s'" % j) in sw      # a result branch (the page watch fingerprints and the download watch files are still copied by name)
        if j in LEFT: check('status writer: %s keeps its branch (its result needs the status branch)' % j, has)
        else: check('status writer: no branch of its own for %s' % j, not has)
    check('notify and status writer have no copy of gh()', 'def gh' not in nt and 'def gh' not in sw and 'urllib.request.Request(' not in nt and 'urllib.request.Request(' not in sw)
    # every check that opens an issue writes a notice; every self-reporting check writes its own result
    for c in R.checks():
        s = script_of(c['id'])
        if not s: continue
        f = N.load(s)
        if c['issue']: check('%s: its script writes a notice (notice_for and ukwr_notice.attach)' % c['id'], f['notice_for'] is not None and 'ukwr_notice.attach(' in open(s, encoding='utf-8').read())
        if c['self_report'] and c['id'] in ('site-up', 'site-links', 'site-seo', 'coming-up', 'dated-lines', 'law-box-check', 'site-pages'):
            check('%s: its script decides its own result (verdict_for)' % c['id'], f['verdict_for'] is not None)
    # the notice helper
    n = N.make('{changed} x{s:changed}', ['{a|-} {b:json} {row:why}', N.text('{literal}')], mark={'first': ['new']})
    t, ls = N.render(n, {'ran_at': T, 'why': 'W', 'counts': {'changed': 1, 'b': {'k': 1}}}, 'Pre')
    check('notice: templates are filled and literal lines are not', t == 'Pre 2026-12-10: 1 x' and ls == ['- {"k": 1} W', '{literal}'], (t, ls))
    check('notice: a bad mark is refused', _raises(lambda: N.make('t', [], mark={'any': []})))
    check('notice: attach never stops the check', 'notice' not in N.attach({}, 'x', lambda j, r: 1 / 0))
    gh_tests()
    print('ukwr-notice test: %d passed, %d failed' % (P, F))
    return 1 if F else 0


def gh_tests():
    """tools/ukwr_gh.py: the one GitHub helper, and no copies of it left in this repo."""
    import io, glob, urllib.request, urllib.error, ukwr_gh
    seen = []
    class Resp(io.BytesIO):
        status = 201
        def __enter__(self): return self
        def __exit__(self, *a): return False
    def fake(rq, timeout=None):
        seen.append((rq.get_method(), rq.full_url, dict(rq.header_items()), rq.data))
        if 'missing' in rq.full_url: raise urllib.error.HTTPError(rq.full_url, 404, 'Not Found', {}, io.BytesIO(b'{"message": "Not Found"}'))
        if 'down' in rq.full_url: raise OSError('no network')
        return Resp(b'' if 'empty' in rq.full_url else b'{"ok": 1}')
    real = urllib.request.urlopen; urllib.request.urlopen = fake
    old_env = {k: os.environ.get(k) for k in ('GITHUB_REPOSITORY', 'GITHUB_TOKEN', 'GH_TOKEN')}
    os.environ.update(GITHUB_REPOSITORY='o/r', GITHUB_TOKEN='t1'); os.environ.pop('GH_TOKEN', None)
    try:
        check('gh: GET this repo with the token, JSON back', ukwr_gh.gh('/issues?state=open') == {'ok': 1} and seen[-1][:2] == ('GET', 'https://api.github.com/repos/o/r/issues?state=open')
              and seen[-1][2].get('Authorization') == 'Bearer t1' and 'UKWorkRightsChecker' in seen[-1][2].get('User-agent', ''), seen[-1])
        ukwr_gh.gh('/issues', {'title': 'x'})
        check('gh: POST when data is given, as JSON', seen[-1][0] == 'POST' and json.loads(seen[-1][3]) == {'title': 'x'} and seen[-1][2].get('Content-type') == 'application/json')
        ukwr_gh.gh('/issues/7', {'state': 'closed'}, 'PATCH', repo='a/b', token='t2')
        check('gh: another method, repo and token', seen[-1][:2] == ('PATCH', 'https://api.github.com/repos/a/b/issues/7') and seen[-1][2]['Authorization'] == 'Bearer t2')
        check('gh: an empty answer is {}', ukwr_gh.gh('/empty') == {})
        check('gh: an HTTP error is raised, as the copies did', _raises(lambda: ukwr_gh.gh('/missing')))
        check('call: never raises: (status, JSON)', ukwr_gh.call('GET', '/x') == (201, {'ok': 1}) and ukwr_gh.call('GET', '/missing') == (404, {'message': 'Not Found'})
              and ukwr_gh.call('GET', '/down') == (0, None))
        B = _mod('ukwr-building.py'); B.token = lambda: 'tb'; B.git_contents = lambda m, p, d=None: ('git', p)
        check('building: api goes through the helper', B.api('GET', '/x') == (201, {'ok': 1}) and seen[-1][1].endswith('/repos/ukworkrights/ukwr-checks/x') and seen[-1][2]['Authorization'] == 'Bearer tb')
        check('building: a failed call on the status files still falls back to git', B.api('GET', '/contents/down') == ('git', '/contents/down') and B.api('GET', '/missing') == (404, {'message': 'Not Found'}))
        U = _mod('ukwr-usage.py'); U.token = lambda: 'tu'
        check('usage: api goes through the helper', U.api('PUT', '/contents/x', {'a': 1}) == (201, {'ok': 1}) and seen[-1][0] == 'PUT' and seen[-1][2]['Authorization'] == 'Bearer tu')
    finally:
        urllib.request.urlopen = real
        for k, v in old_env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    root = os.path.dirname(HERE)
    hits = []
    for f in glob.glob(os.path.join(HERE, '*.py')) + glob.glob(os.path.join(root, '.github', 'workflows', '*.yml')):
        if os.path.basename(f) in ('ukwr_gh.py', 'ukwr-notice-test.py', 'ukwr-auto-merge.py'): continue   # auto-merge: a protected file (single source plan step 8)
        t = open(f, encoding='utf-8').read()
        n = len(re.findall(r"urllib\.request\.Request\(\s*'https://api\.github\.com", t)) + len(re.findall(r'^\s*def gh\(', t, re.M))
        if os.path.basename(f) == 'ukwr-claude-watch.py' and 'return ukwr_gh.gh(' in t: n -= 1     # a thin wrapper that keeps its repo_/token names
        if os.path.basename(f) == 'ukwr-brief.py' and "subprocess.run(['gh', 'api'" in t: n -= 1    # the gh command line (a Claude task signed in to gh), not a copy
        if n: hits.append((os.path.relpath(f, root), n))
    # the watch the watcher status row step keeps its own few lines: it runs "always()", even when the checkout before it failed
    check('no copies of gh() left in this repo apart from the watcher\'s status row step', hits == [('.github/workflows/ukwr-watch-the-watcher.yml', 2)], hits)


def _mod(fn):
    import importlib.util
    spec = importlib.util.spec_from_file_location(fn.replace('-', '_')[:-3] + '_t', os.path.join(HERE, fn))
    m = importlib.util.module_from_spec(spec); old = sys.argv; sys.argv = [fn]
    try: spec.loader.exec_module(m)
    finally: sys.argv = old
    return m


def _raises(f):
    try: f(); return False
    except Exception: return True


if __name__ == '__main__':
    sys.exit(main())
