#!/usr/bin/env python3
"""UKWR dates check (2 Dec 2026, owner's yes to the dated lines plan D1, D2). Runs every day on GitHub, free.
It only LOOKS: it never changes the site.
Reads every quote box on the live guides and lists every full date in the official words ("21 December 2026") that is
today or later, with the guide, heading, box title, the words around the date and the source link. The list updates
itself: a build that adds a date puts it on the list the next morning; a box whose date changes or goes drops off.
Usage: ukwr-dated-lines.py PAGES_DIR|live OUT_DIR STATUS_DIR
Writes OUT_DIR/report.json:
  {at, today, guides, boxes, dates:[item], due:[item], new:[item], law_soon:[url], counts}
  item = {id, date, days_left, kind, guide, guide_title, heading, box_title, label, words, url, law, first_seen}
  due_table = the same for rows of a table or schedule (a box with 4 or more dates): shown, never wakes Claude.
  due  = dates that are today, plus any date between the last run and today that a missed run never reached.
         The run is "findings" when due is not empty: the build from finding task is woken to check those pages today.
  new  = the same as due (the notify step uses it for its findings mark).
The 7-day heads-up and its one phone buzz are made by the Netlify watcher from this list (it keeps the "seen" list).
law_soon = legislation.gov.uk links of law boxes with a date from 3 days ago to tomorrow: the law box check reads these
first that night. Whether law is in force still comes only from legislation.gov.uk."""
import re, sys, os, glob, html, json, subprocess, time, hashlib, datetime

P, O, ST = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(O, exist_ok=True)
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
try:
    from zoneinfo import ZoneInfo
    today = now.astimezone(ZoneInfo('Europe/London')).date()
except Exception:
    today = now.date()
if os.environ.get('UKWR_TODAY'): today = datetime.date.fromisoformat(os.environ['UKWR_TODAY'])   # tests only

# 1. the guides
if P == 'live':
    P = O + '/pages'; os.makedirs(P, exist_ok=True)
    sm = subprocess.run(['curl', '-sL', '-m', '60', '-A', UA, 'https://ukworkrights.co.uk/sitemap.xml'], capture_output=True).stdout.decode('utf-8', 'ignore')
    gl = sorted(set(re.findall(r'<loc>\s*(https://ukworkrights\.co\.uk/(?:guide|letter)-[^<\s]+)', sm)))
    got = 0
    for u in gl:
        fn = P + '/' + u.rsplit('/', 1)[1]; fn = fn if fn.endswith('.html') else fn + '.html'
        for a in range(3):
            subprocess.run(['curl', '-sL', '-m', '60', '-A', UA, '-o', fn, u if u.endswith('.html') else u + '.html'])
            if os.path.exists(fn) and os.path.getsize(fn) > 5000: got += 1; break
            time.sleep(3)
        time.sleep(0.3)
    print('guides in sitemap', len(gl), 'downloaded', got)
    if not gl or got < len(gl) * 0.95: print('STOP: could not download the guides'); sys.exit(1)

MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december']
DATE = re.compile(r'\b(\d{1,2})(?:st|nd|rd|th)?\s+(' + '|'.join(MONTHS) + r')\s*,?\s+(20\d\d)\b', re.I)
KINDS = [('in force', r'(?:into force|in force|commence|commencement|come into operation|comes into effect|takes effect)'),
         ('until', r'(?:until|till|up to and including|ends?|ending|expires?|expiry|no longer)'),
         ('deadline', r'(?:by|before|no later than|deadline|closes?|closing|due)'),
         ('from', r'(?:from|on or after|after|starting|starts?|begins?|beginning|effective|with effect)')]
def strip(x): return re.sub(r'<[^>]+>', ' ', x)
def clean(x): return ' '.join(html.unescape(strip(x)).split())
def kind_of(before):
    b = before.lower()[-60:]
    best = ('date', -1)
    for k, rx in KINDS:
        for m in re.finditer(r'\b' + rx + r'\b', b):
            if m.end() > best[1]: best = (k, m.end())
    return best[0]

items = []; boxes = 0; guides = 0
for f in sorted(glob.glob(P + '/guide-*.html') + glob.glob(P + '/letter-*.html')):
    s = open(f, encoding='utf-8', errors='ignore').read(); g = os.path.basename(f)
    if 'q-box' not in s: continue
    guides += 1
    t = re.search(r'<h1[^>]*>(.*?)</h1>', s, re.S); gt = clean(t.group(1)) if t else g
    heads = [(m.start(), m.group(1), clean(m.group(2))) for m in re.finditer(r'<(h2|h3)[^>]*>(.*?)</h\1>', s, re.S)]
    for m in re.finditer(r'<div class="q-box[^"]*"[^>]*>(.*?)<p class="q-src(?! q-commence)[^"]*">(.*?)</p>', s, re.S):
        bq = re.search(r'<blockquote class="q-text[^"]*">(.*?)</blockquote>', m.group(1), re.S)
        if not bq: continue
        boxes += 1
        a = re.search(r'<a\b[^>]*href="([^"]+)"', m.group(2))
        url = html.unescape(a.group(1)) if a else ''
        lab = re.search(r'<p class="q-label">(.*?)</p>', m.group(1), re.S)
        tit = re.search(r'<p class="q-title">(.*?)</p>', m.group(1), re.S)
        before = [h for h in heads if h[0] < m.start()]
        h2 = [h for h in before if h[1] == 'h2']
        heading = h2[-1][2] if h2 else ''
        if before and before[-1][1] == 'h3' and h2 and before[-1][0] > h2[-1][0]: heading += ' / ' + before[-1][2]
        raw = re.sub(r'(?is)<summary\b[^>]*>.*?</summary>', ' ', bq.group(1))
        text = clean(re.sub(r'(?i)<br\s*/?>|</(?:li|p|td|th|tr)>', ' ', raw))
        law = 'legislation.gov.uk/' in url
        for d in DATE.finditer(text):
            try: dt = datetime.date(int(d.group(3)), MONTHS.index(d.group(2).lower()) + 1, int(d.group(1)))
            except ValueError: continue
            if dt < today - datetime.timedelta(days=7): continue      # kept a week back so a missed run can still catch it
            words = text[max(0, d.start() - 140):d.end() + 100]
            words = ('... ' if d.start() > 140 else '') + words + (' ...' if d.end() + 100 < len(text) else '')
            bt = clean(tit.group(1)) if tit else ''
            key = '|'.join([g, dt.isoformat(), bt, text[max(0, d.start() - 60):d.start()]])
            items.append(dict(id=hashlib.sha1(key.encode()).hexdigest()[:12], date=dt.isoformat(), days_left=(dt - today).days,
                              kind=kind_of(text[:d.start()]), guide=g, guide_title=gt[:160], heading=heading[:200], box_title=bt[:200],
                              label=clean(lab.group(1))[:120] if lab else '', words=words[:400], url=url,
                              law=law, law_url=url.split('#')[0].rstrip('/') if law else ''))
print('guides', guides, 'boxes', boxes, 'dates', len(items))
seen_ids = set(); uniq = []
for x in items:
    if x['id'] in seen_ids: continue
    seen_ids.add(x['id']); uniq.append(x)
items = uniq
# a box with 4 or more dates is a table or schedule (payment dates, regional start dates, pension age tables): listed and shown
# on the day, but it does not wake Claude by itself (owner's plan: wake only for a dated line, not every row of a table)
per_box = {}
for x in items: per_box.setdefault((x['guide'], x['box_title'], x['url']), set()).add(x['date'])
for x in items: x['table'] = len(per_box[(x['guide'], x['box_title'], x['url'])]) >= 4

# 2. carry first_seen; find what is due today (and anything a missed run never reached)
prev = {}
try: prev = json.load(open(os.path.join(ST, 'dated-lines', 'report-latest.json'), encoding='utf-8'))
except Exception: prev = {}
first = {x['id']: x.get('first_seen') for x in prev.get('dates', []) + prev.get('due', [])}
for x in items: x['first_seen'] = first.get(x['id']) or today.isoformat()
last_day = prev.get('today') or (today - datetime.timedelta(days=1)).isoformat()
told = set(prev.get('told', [])) if prev.get('today') == today.isoformat() else set()   # a second run on the same day tells nothing new
due = [x for x in items if last_day < x['date'] <= today.isoformat() or x['date'] == today.isoformat()]
for x in prev.get('dates', []):        # a date passed while no run happened, and the box is no longer listed today
    if last_day < x['date'] < today.isoformat() and x['id'] not in {d['id'] for d in due}:
        y = dict(x); y['days_left'] = (datetime.date.fromisoformat(x['date']) - today).days; due.append(y)
due.sort(key=lambda x: (x['date'], x['guide']))
due_table = [x for x in due if x.get('table')]
due = [x for x in due if not x.get('table')]
upcoming = sorted([x for x in items if x['date'] > today.isoformat()], key=lambda x: (x['date'], x['guide'], x['heading']))
soon_lo, soon_hi = (today - datetime.timedelta(days=3)).isoformat(), (today + datetime.timedelta(days=1)).isoformat()
law_soon = sorted({x['law_url'] for x in items + due if x.get('law') and soon_lo <= x['date'] <= soon_hi})
counts = {'guides': guides, 'boxes': boxes, 'dates': len(upcoming), 'today': len(due), 'today_table_rows': len(due_table), 'changed': len(due),
          'next_7_days': sum(1 for x in upcoming if x['days_left'] <= 7), 'law_dates': sum(1 for x in upcoming if x['law']),
          'next': upcoming[0]['date'] if upcoming else ''}
rep = {'at': now.isoformat(), 'today': today.isoformat(), 'guides': guides, 'boxes': boxes, 'dates': upcoming, 'due': due, 'due_table': due_table,
       'new': [dict(x, key=x['id'] + '|' + today.isoformat()) for x in due], 'told': sorted(told | {x['id'] for x in due}),
       'law_soon': law_soon, 'counts': counts}
# 10 Dec 2026 (single source plan step 4): the check says what it found. Its result, why and counts (moved here from
# ukwr-status-write.py, same rules) and its notice block (the issue's words, moved here from ukwr-notify.py, same words)
# go into report.json; the reporters only pass them on (tools/ukwr_notice.py).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ukwr_notice


def verdict_for(job, rep, now):
    # 2 Dec 2026 (owner's yes, dated lines plan D1 D2): a finding only on the day (or for a date a missed run never reached):
    # the build from finding task is woken to check those official pages today.
    counts = dict(rep.get('counts') or {})
    result, why = 'ok', ''
    if counts.get('guides', 0) < 100 or counts.get('boxes', 0) < 5000:
        result = 'check looks broken'; why = 'fewer than 100 guides or 5,000 boxes read'
    elif rep.get('due'):
        result = 'findings'
        why = '%d dated line%s in our quote boxes reached today' % (len(rep['due']), '' if len(rep['due']) == 1 else 's')
    elif counts.get('next'):
        why = 'next date %s; %d in the next 7 days' % (counts['next'], counts.get('next_7_days', 0))
    return result, why, counts


def notice_for(job, rep):
    lines = ['These quote boxes have a date that is today (or one a missed run did not reach). Each official page should be read today to see whether its words have changed.']
    lines += [ukwr_notice.text('- %s: %s, "%s" (%s). %s' % (x.get('date', ''), x.get('guide', ''), x.get('box_title') or x.get('heading', ''), x.get('url', ''), x.get('words', '')[:220]))
              for x in (rep.get('due') or [])[:20]]
    # 9 Dec 2026 (the owner's yes, "no more surprises"): a dated line is the same finding all day, so the same findings mark on a
    # Dates check issue closed in the last 20 hours sends nothing and wakes nobody (only this check: for the others a finding
    # that comes back after its issue was closed can mean the fix did not work, and that must be raised).
    return ukwr_notice.make('{changed} dated line{s:changed} in our quote boxes reached today', lines, mark={'first': ['new']}, quiet_closed_hours=20)


ukwr_notice.attach(rep, 'dated-lines', notice_for, verdict_for)
json.dump(rep, open(O + '/report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('dates check: guides', guides, 'boxes', boxes, 'upcoming', len(upcoming), 'next 7 days', counts['next_7_days'], 'today', len(due), 'law soon', len(law_soon))
if guides < 100 or boxes < 5000: print('STOP: too few guides or boxes read'); sys.exit(1)
