#!/usr/bin/env python3
"""UKWR GOV.UK quick check v2 (28 Nov 2026). Runs every hour on GitHub.
GOV.UK publishes a list of every page it has changed (its search API, ordered by public_timestamp). This reads the
changes since the last run (a few requests, a few seconds) and matches them against the GOV.UK pages our guides quote
(the page watch's fingerprint list on the status branch). It only LOOKS: no fetching of our site, no edits.
GOV.UK only lists bigger edits ("major changes"); small corrections are caught by the daily page watch.
Usage: ukwr-govuk-quick.py OUT_DIR STATUS_DIR
v2: when one of our pages is on GOV.UK's list, the quote check is run on just those pages, so it only counts as a finding
when one of our quoted boxes no longer matches the page word for word, or the page has gone.
Writes OUT_DIR/report.json {since, until, seen, changed:[{url, link, title, public_timestamp}], box_check}. Prints one line."""
import sys, os, json, gzip, datetime, urllib.request, urllib.parse, time, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules

O, ST = sys.argv[1], sys.argv[2]
os.makedirs(O, exist_ok=True)
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)

fpf = os.path.join(ST, 'page-watch', 'fingerprints.json.gz')
if not os.path.exists(fpf):
    print('STOP: no page watch fingerprints on the status branch yet'); sys.exit(1)
ours = {}
for u in json.load(gzip.open(fpf, 'rt', encoding='utf-8')):
    p = urllib.parse.urlparse(u)
    if p.netloc in ('www.gov.uk', 'gov.uk') and not p.path.startswith(('/government/uploads', '/api/')):
        ours.setdefault(p.path.rstrip('/'), []).append(u)

since = now - datetime.timedelta(hours=24)
try:
    last = json.load(open(os.path.join(ST, 'status', 'govuk-quick.json'), encoding='utf-8'))
    if last.get('result') in ('ok', 'findings') and last.get('counts', {}).get('until'):
        since = datetime.datetime.fromisoformat(last['counts']['until']) - datetime.timedelta(minutes=10)   # small overlap
except Exception:
    pass

if os.environ.get('SINCE_HOURS'):   # test runs only (workflow_dispatch input): look further back
    since = now - datetime.timedelta(hours=float(os.environ['SINCE_HOURS']))

def get(url):
    if not polite.allowed(url): raise Exception('robots.txt says no: ' + url)   # 9 Dec 2026
    for a in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
            with polite.slot(url), urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
        except Exception as e:
            err = e; time.sleep(5 * (a + 1))
    raise err

seen = 0; changed = []; start = 0; done = False
while not done and start < 20000:
    q = urllib.parse.urlencode({'filter_public_timestamp': 'from:' + since.strftime('%Y-%m-%d'), 'order': '-public_timestamp',
                                'count': 1000, 'start': start, 'fields': 'link,public_timestamp,title'})
    d = get('https://www.gov.uk/api/search.json?' + q)
    res = d.get('results', [])
    if not res: break
    for r in res:
        ts = r.get('public_timestamp') or ''
        try: t = datetime.datetime.fromisoformat(ts.replace('Z', '+00:00'))
        except Exception: continue
        if t < since: done = True; break
        seen += 1
        link = (r.get('link') or '').rstrip('/')
        if not link.startswith('/'): continue
        for path, urls in ours.items():
            if path == link or path.startswith(link + '/'):
                for u in urls: changed.append({'url': u, 'link': link, 'title': r.get('title', ''), 'public_timestamp': ts})
    start += len(res)
    if len(res) < 1000: break

box_check = None
if changed:
    lst = os.path.join(O, 'only-urls.txt'); open(lst, 'w').write('\n'.join(sorted({c['url'] for c in changed})) + '\n')
    qc = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ukwr-guidance-quote-check.py'), 'live', os.path.join(O, 'qc')],
                        env=dict(os.environ, ONLY_URLS=lst), capture_output=True, text=True, timeout=1500)
    print(qc.stdout.strip()[-400:])
    try:
        q = json.load(open(os.path.join(O, 'qc', 'report.json'), encoding='utf-8'))
        box_check = {'checked': q['checked'], 'ok': q['ok'], 'changed': q['changed'], 'gone': q['gone'], 'unread': q['unread']}
    except Exception as e:
        box_check = {'error': 'box check did not run: %s' % e}
rep = {'box_check': box_check, 'since': since.isoformat(), 'until': now.isoformat(), 'ourGovukPages': sum(len(v) for v in ours.values()), 'seen': seen, 'changed': changed}
# 10 Dec 2026 (single source plan step 4): the check says what it found. Its notice block (the issue's words and what the
# findings mark is made from, moved here from ukwr-notify.py, same words) goes into report.json; the reporter only posts
# it (tools/ukwr_notice.py). Numbers in {braces} are filled from the status row when the issue is written (after carried findings and the waiting list are sorted).
import ukwr_notice


def notice_for(job, rep):
    return ukwr_notice.make('{changed} of our boxes no longer match, {gone} pages gone',
        ['GOV.UK changed {our_pages_changed} of our source pages since {since|}. Their boxes were checked word for word: {boxes_checked} checked, {changed} no longer match, {gone} pages gone.'],
        when='minute', mark={'all': ['box_check.changed', 'box_check.gone']},
        summary={'from': 'box_check.changed', 'pick': {'guide': 'guide', 'ours': 'ours', 'page_now': 'now'}, 'limit': 10})


ukwr_notice.attach(rep, 'govuk-quick', notice_for)
json.dump(rep, open(os.path.join(O, 'report.json'), 'w'), ensure_ascii=False, indent=1)
print('govuk quick: since', since.isoformat(), 'GOV.UK changes', seen, 'our pages', rep['ourGovukPages'], 'changed', len(changed), 'boxes no longer matching', len((box_check or {}).get('changed', [])))
