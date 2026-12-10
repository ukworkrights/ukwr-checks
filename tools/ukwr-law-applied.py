#!/usr/bin/env python3
"""UKWR 30 Nov law changes applied? v1 (5 Dec 2026, owner's yes: phone-first plan part 7a). Runs on Mondays on GitHub, free.
It only LOOKS: it never changes the site.

Four laws changed on 30 Nov 2026 before legislation.gov.uk applied the changes to its text. The guides show the old box as
legislation.gov.uk shows it, with a second box quoting the amending provision (owner's choice C). This check reads each
provision's data.xml on legislation.gov.uk every Monday: while legislation.gov.uk still lists the amending instrument as
"yet to be applied" (RequiresApplied="true"), nothing has changed. The Monday it no longer does, the change has been applied:
that is a finding, and task A ("UKWR build from GitHub finding (API)", secrets ROUTINE_FIRE_URL and ROUTINE_FIRE_TOKEN) is
woken with the item's plan from the table: re-quote the old box from today's text word for word and take the amending box
off, as one change in the waiting preview, for the owner's Merge. A Claude task used to do this reading every Monday itself.
Item 4 is a nidirect page the guide quotes in an "Official sources differ" block: when nidirect no longer says the watched
words, that is an ASK item: task C ("UKWR site and law findings (API)", ROUTINE_C_URL and ROUTINE_C_TOKEN) is woken to put
it to the owner as a wording file, never an automatic change. Only a NEW state wakes anyone (one try, no retry); the finding
issue (opened by ukwr-notify.py) carries the plan, and the status row records which items are done.

Usage: ukwr-law-applied.py OUT_DIR STATUS_DIR [--dry-run] [--max-requests N]
  OUT_DIR     where report.json is written
  STATUS_DIR  a checkout of the status branch (the previous report is read from law-applied/report-latest.json)
The table of what is watched: tools/ukwr-law-applied.json (next to this script).
One request every 2 seconds (UKWR_PAUSE), the honest user agent, and it stops for the day if a site asks it to slow down.
States per item: not_yet (still listed as yet to be applied), applied_todo (applied, guide still carries the amending box),
done (applied and the guide no longer links the amending instrument), changed (nidirect page no longer says the words),
still_says (nidirect page unchanged), unread (page could not be read today).
Result: "findings" when any item is applied_todo or changed; "ok" otherwise; "check looks broken" when nothing could be read."""
import sys, os, re, json, html, time, datetime, subprocess, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules
import xml.etree.ElementTree as ET

VERSION = 'law-applied v1 (5 Dec 2026)'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
PAUSE = float(os.environ.get('UKWR_PAUSE', '2.0'))
args = [a for a in sys.argv[1:] if not a.startswith('--')]
DRY = '--dry-run' in sys.argv
if len(args) < 2:
    print(__doc__); sys.exit(1)
OUT, ST = args[0], args[1]
os.makedirs(OUT, exist_ok=True)
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
HERE = os.path.dirname(os.path.abspath(__file__))
table = json.load(open(os.path.join(HERE, 'ukwr-law-applied.json'), encoding='utf-8'))

def norm(s):
    s = unicodedata.normalize('NFKC', html.unescape(s or '')).replace(chr(173), '')
    return re.sub(r'[^a-z0-9£%]+', '', s.lower())
def strip(h):
    h = re.sub(r'(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>', ' ', h)
    return re.sub(r'(?s)<[^>]+>', ' ', h)

requests = 0; stopped = ''
def get(url):
    global requests, stopped
    if stopped: return '000', ''
    if not polite.allowed(url): return 'robots', ''   # 9 Dec 2026: the site's robots.txt says no
    time.sleep(PAUSE); requests += 1
    with polite.slot(url): r = subprocess.run(['curl', '-sL', '--compressed', '-m', '60', '-A', UA, '-w', '\n%{http_code}', url], capture_output=True)
    b = r.stdout; i = b.rfind(b'\n'); code = b[i + 1:].decode(errors='ignore').strip()
    code = '000' if r.returncode != 0 else code
    if code in ('429', '503', '403'):
        stopped = '%s answered %s: stopped for today' % (url.split('/')[2], code)
    return code, b[:i].decode('utf-8', 'ignore')

prev = {}
try:
    prev = json.load(open(os.path.join(ST, 'law-applied', 'report-latest.json'), encoding='utf-8'))
except Exception:
    pass
prev_states = {x.get('id'): x.get('state') for x in prev.get('items', [])}

items = []
for it in table['items']:
    row = {'id': it['id'], 'name': it['name'], 'guides': it.get('guides', []), 'state': 'unread', 'detail': '', 'plan': it.get('plan', ''), 'wakes': it.get('wakes', '')}
    if it.get('kind') == 'page':
        row['url'] = it['page']
        code, body = get(it['page'])
        if code != '200':
            row['detail'] = 'page answered %s' % code
        else:
            text = strip(body)
            if norm(it['words_now']) in norm(text):
                row['state'] = 'still_says'; row['detail'] = 'nidirect still says "%s"' % it['words_now']
            else:
                row['state'] = 'changed'
                m = re.search(r'(?i)[^.]{0,120}£\s?[0-9][0-9,]*[^.]{0,120}\.', re.sub(r'\s+', ' ', text))
                row['detail'] = 'nidirect no longer says "%s". Today the page says: %s' % (it['words_now'], (m.group(0).strip() if m else 'no pound figure found near a sentence; read the page'))
                row['note'] = it.get('note', '')
        items.append(row); continue
    row['url'] = it['law']; row['amending'] = it['amending']
    code, xml = get(it['law'].rstrip('/') + '/data.xml')
    if code != '200':
        row['detail'] = 'legislation.gov.uk answered %s' % code
        items.append(row); continue
    effects = [dict(re.findall(r'([A-Za-z]+)="([^"]*)"', t)) for t in re.findall(r'<ukm:UnappliedEffect\b([^>]*)>', xml)]
    outstanding = [e for e in effects if e.get('RequiresApplied') == 'true' and e.get('AffectingURI', '').rstrip('/').endswith('/' + it['amending'])]
    try:
        T = norm(''.join(ET.fromstring(re.sub(r'(?s)<ukm:Metadata\b.*?</ukm:Metadata>', ' ', xml).encode('utf-8')).itertext()))
    except Exception:
        T = norm(strip(xml))
    words_ok = all(norm(w) in T for w in it.get('new_words', [])) and not any(norm(w) in T for w in it.get('old_words_gone', []))
    row['effects_outstanding'] = len(outstanding); row['words_as_amended'] = words_ok
    pit = re.search(r'<dc:modified>([^<]+)', xml)
    row['legislation_modified'] = pit.group(1) if pit else ''
    if outstanding:
        row['state'] = 'not_yet'
        row['detail'] = '%s still listed as yet to be applied (%d effects on this provision)' % (it['amending_name'], len(outstanding))
        items.append(row); continue
    # applied on legislation.gov.uk: does the guide still carry the amending box? (it links the amending instrument)
    still = []
    for g in it.get('guides', []):
        c2, page = get('https://ukworkrights.co.uk/' + g)
        if c2 != '200':
            still.append(g + ' (guide answered %s)' % c2); continue
        if re.search(r'legislation\.gov\.uk/' + re.escape(it['amending']) + r'(/|"|\'|\s|$)', page):
            still.append(g)
    if still:
        row['state'] = 'applied_todo'
        row['detail'] = ('%s is no longer listed as yet to be applied%s. The guide%s still carr%s the amending box: re-quote the old box from today\'s '
                         'legislation.gov.uk text and take the amending box off, as one change (owner\'s plan, 30 Nov 2026).'
                         % (it['amending_name'], '' if words_ok else ' (but the expected words were not seen: read the text)', 's' if len(still) > 1 else '', 'y' if len(still) > 1 else 'ies'))
        row['guides_todo'] = still
    else:
        row['state'] = 'done'
        row['detail'] = '%s applied and the guide no longer links the amending instrument' % it['amending_name']
    items.append(row)

findings = [dict(x, key='law-applied|' + x['id'] + '|' + x['state'], first_seen=now.strftime('%Y-%m-%d')) for x in items if x['state'] in ('applied_todo', 'changed')]
new_findings = [x for x in findings if prev_states.get(x['id']) != x['state']]
counts = {'watched': len(items), 'not_yet': sum(1 for x in items if x['state'] == 'not_yet'), 'applied_todo': sum(1 for x in items if x['state'] == 'applied_todo'),
          'done': sum(1 for x in items if x['state'] == 'done'), 'still_says': sum(1 for x in items if x['state'] == 'still_says'),
          'changed_pages': sum(1 for x in items if x['state'] == 'changed'), 'unread': sum(1 for x in items if x['state'] == 'unread'),
          'changed': len(findings), 'new_this_run': len(new_findings), 'requests': requests,
          'states': {x['id']: x['state'] for x in items}}
rep = {'version': VERSION, 'at': now.isoformat(), 'items': items, 'new': findings, 'counts': counts, 'stopped': stopped, 'dry_run': DRY}
if counts['unread'] == len(items):
    rep['result'] = 'check looks broken'; rep['why'] = 'nothing could be read today' + (': ' + stopped if stopped else '')
elif findings:
    rep['result'] = 'findings'
    rep['why'] = '; '.join('%s: %s' % (x['name'], x['state'].replace('_', ' ')) for x in findings)[:300]
else:
    rep['result'] = 'ok'
    done_all = all(x['state'] in ('done', 'still_says') for x in items) and items
    rep['why'] = ('All four 30 Nov law changes are dealt with: this workflow can be switched off.' if done_all
                  else '%d not yet applied, %d done; nidirect %s' % (counts['not_yet'], counts['done'], 'unchanged' if counts['still_says'] else 'not read'))
    if stopped: rep['why'] += ' (' + stopped + ')'
# wake Claude for NEW findings only (a state not seen last time): task A builds an applied law change, task C puts a
# changed nidirect page to the owner. One try each: the endpoint has no idempotency key, so a retry could start two runs.
repo = os.environ.get('GITHUB_REPOSITORY', 'ukworkrights/ukwr-checks')
run_url = '%s/%s/actions/runs/%s' % (os.environ.get('GITHUB_SERVER_URL', 'https://github.com'), repo, os.environ.get('GITHUB_RUN_ID', ''))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_wake   # 10 Dec 2026: single source plan step 2
def wake(target, text):
    return ukwr_wake.wake(target, text)['why']
rep['woken'] = []
a_items = [x for x in new_findings if x['state'] == 'applied_todo']
c_items = [x for x in new_findings if x['state'] == 'changed']
if DRY:
    rep['woken'] = ['dry run: %d for task A, %d for task C, nobody woken' % (len(a_items), len(c_items))]
else:
    if a_items:
        text = ('30 Nov law changes check: legislation.gov.uk has applied %d of the four 30 Nov 2026 changes. Job: law-applied. Run: %s. Report: status branch '
                'law-applied/report-latest.json. Follow the 30 NOV LAW CHANGES section of your instructions for each item (the owner\'s plan of 30 Nov 2026, '
                'also in the finding issue): ' % (len(a_items), run_url)
                + ' '.join('[%s] %s Plan: %s' % (x['id'], x['detail'], x['plan']) for x in a_items))
        rep['woken'].append(wake('A', text))
    if c_items:
        text = ('30 Nov law changes check: the nidirect page quoted on %s no longer says the watched words. Job: law-applied. Run: %s. Report: status branch '
                'law-applied/report-latest.json. This is an ASK item: ' % (', '.join(c_items[0].get('guides', [])), run_url)
                + ' '.join('[%s] %s Plan: %s' % (x['id'], x['detail'], x['plan']) for x in c_items))
        rep['woken'].append(wake('C', text))
# 10 Dec 2026 (single source plan step 4): the check says what it found. Its notice block (the issue's words and what the
# findings mark is made from, moved here from ukwr-notify.py, same words) goes into report.json; the reporter only posts
# it (tools/ukwr_notice.py). Numbers in {braces} are filled from the status row when the issue is written.
import ukwr_notice


def notice_for(job, rep):
    # 5 Dec 2026 (phone-first plan part 7a): the plan (owner's choice C, 30 Nov 2026): re-quote the old box from today's text and
    # take the amending box off, as one change; the nidirect item is for the owner to decide.
    lines = ['legislation.gov.uk (or nidirect, item 4) has moved on one of the four changes watched since 30 Nov 2026.']
    lines += [ukwr_notice.text('- %s: %s. Guide%s: %s. %s Plan (owner, 30 Nov 2026): %s' % (x.get('name', ''), x.get('detail', ''), 's' if len(x.get('guides', [])) > 1 else '', ', '.join(x.get('guides', [])), x.get('url', ''), x.get('plan', '')))
              for x in (rep.get('new') or [])[:6]]
    lines += [ukwr_notice.text('Woken by the check itself: ' + '; '.join(rep.get('woken') or ['nobody'])), '{not_yet} of 4 not yet applied, {done} done.']
    return ukwr_notice.make('{changed} to deal with', lines, mark={'first': ['new']})


ukwr_notice.attach(rep, 'law-applied', notice_for)
json.dump(rep, open(os.path.join(OUT, 'report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('law-applied', rep['result'], json.dumps(counts, sort_keys=True), rep['why'], '|', '; '.join(rep['woken']) or 'nobody to wake')
sys.exit(0 if rep['result'] != 'check looks broken' else 1)
