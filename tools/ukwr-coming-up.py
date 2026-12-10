#!/usr/bin/env python3
"""UKWR coming up watch (28 Nov 2026). Runs every day on GitHub. A heads-up list only: it never builds or changes anything.
Reads the official early-warning lists and keeps the items that touch a topic our guides cover:
  - legislation.gov.uk: newly published Acts and regulations (UK, Scotland, Wales, Northern Ireland), commencement orders
  - UK Parliament bills: bills that moved a stage
  - GOV.UK: consultations opened, closed or answered, and draft legislation
Matching uses the words in our guides' titles plus a fixed list of everyday rights words.
Usage: ukwr-coming-up.py OUT_DIR STATUS_DIR
Writes OUT_DIR/report.json {at, items:[{id, source, kind, title, url, date, matched, first_seen}], new_7d, sources:{name: ok|error}}.
Items stay on the list for 60 days. Prints one line."""
import sys, os, re, json, datetime, urllib.request, urllib.parse, time, html, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ukwr_ai   # 28 Nov 2026: optional small AI step (owner's API credit); no key = skipped

O, ST = sys.argv[1], sys.argv[2]
os.makedirs(O, exist_ok=True)
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
today = now.date().isoformat()

def get(url, accept='application/json'):
    err = None
    if not polite.allowed(url): raise Exception('robots.txt says no: ' + url)   # 9 Dec 2026
    for a in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': accept})
            with polite.slot(url), urllib.request.urlopen(req, timeout=60) as r: return r.read()
        except Exception as e:
            err = e; time.sleep(5 * (a + 1))
    raise err

# ── topic words ──
WORDS0 = set('''employment employer employee worker workers work working wage wages pay salary minimum living holiday leave
maternity paternity adoption parental shared sick sickness redundancy redundant dismissal dismissed tribunal tribunals acas
flexible zero hours agency apprentice apprenticeship apprenticeships pension pensions auto enrolment tax taxes income
national insurance council benefit benefits universal credit allowance carer carers disability disabled pip esa jsa
attendance housing tenant tenants tenancy tenancies landlord landlords rent rented renting renters eviction evictions
homeless homelessness leasehold leaseholders freehold deposit deposits mortgage repossession social equality discrimination
harassment victimisation race religion sex sexual orientation gender pregnancy age equal immigration immigrant visa visas
asylum nationality citizenship settlement sponsor right consumer consumers refund refunds energy gas electricity water
debt debts insolvency bankruptcy parking penalty penalties fines school schools education pupils exclusion
admissions special educational needs send child children childcare fostering foster adoption care social health nhs
safety police policing court courts small claims legal aid data protection privacy whistleblowing trade union unions strike
strikes picketing bereavement funeral divorce travel flight flights passenger passengers student
students loan loans vehicle driving licence mental capacity attorney wills probate renters abuse'''.split())
WORDS = set(WORDS0)
STOP = {'and', 'the', 'for', 'your', 'you', 'what', 'how', 'when', 'with', 'from', 'guide', 'england', 'wales', 'scotland',
        'northern', 'ireland', 'uk', 'rights', 'html', 'a', 'of', 'to', 'in', 'on', 'or', 'if', 'an', 'is', 'are', 'can', 'do',
        # too general to mean one of our topics on their own (28 Nov 2026 test run)
        'bill', 'bills', 'order', 'orders', 'state', 'public', 'scheme', 'schemes', 'protection', 'subject', 'service', 'services',
        'act', 'acts', 'regulations', 'general', 'local', 'authority', 'authorities', 'national', 'domestic', 'office', 'offices',
        'help', 'support', 'help', 'making', 'getting', 'paying', 'other', 'about', 'where', 'which', 'more', 'over', 'under',
        'after', 'before', 'during', 'standards', 'standard', 'rules', 'code', 'practice', 'body', 'bodies', 'board', 'review',
        'reviews', 'safety', 'requirements', 'products', 'subjects', 'level', 'levels', 'information', 'notice', 'notices',
        'system', 'claim', 'claims', 'cases', 'case', 'people', 'person', 'persons', 'new', 'changes', 'change', 'reform'}
GUIDES = []
try:   # add words from our guide addresses (the live sitemap)
    sm = get('https://ukworkrights.co.uk/sitemap.xml', 'application/xml').decode('utf-8', 'ignore')
    for slug in re.findall(r'<loc>\s*https://ukworkrights\.co\.uk/guide-([^<\s.]+)', sm):
        GUIDES.append(slug)
        for w in slug.split('-'):
            if len(w) > 3 and w not in STOP: WORDS.add(w)
    WORDS -= STOP
except Exception:
    pass
NOISE = re.compile(r'(?i)\b(road traffic \(temporary|temporary (prohibition|restriction)|speed limit|trunk road|\(a\d+|a\d+ trunk|'
                   r'parking places|parking and waiting restrictions|waiting restrictions|prohibition of (waiting|driving|traffic|right turn|left turn)|one-way|bridge|harbour|pipeline|railway order|'
                   r'drainage|tree preservation|sea fisheries|street works|electricity generating station)')

STRONG = WORDS0 - STOP
def match(title):
    # kept if it has one of our everyday rights words, or two words from our guide addresses
    if NOISE.search(title): return []
    ws = set(re.findall(r'[a-z]+', title.lower()))
    strong, weak = ws & STRONG, (ws & WORDS) - STRONG
    return sorted(strong | weak) if strong or len(weak) >= 2 else []

items = []; sources = {}

# 1. legislation.gov.uk: newly published legislation (Atom)
for typ in ('ukpga', 'uksi', 'asp', 'ssi', 'asc', 'anaw', 'wsi', 'nia', 'nisr'):
    name = 'legislation.gov.uk ' + typ
    try:
        x = get('https://www.legislation.gov.uk/new/%s/data.feed' % typ, 'application/atom+xml')
        root = ET.fromstring(x); ns = {'a': 'http://www.w3.org/2005/Atom'}
        n = 0
        for e in root.findall('a:entry', ns):
            t = (e.findtext('a:title', '', ns) or '').strip()
            link = ''
            for l in e.findall('a:link', ns):
                if l.get('rel') in (None, 'alternate') and not l.get('type', '').endswith('xml'): link = l.get('href', ''); break
            link = link or e.findtext('a:id', '', ns)
            d = (e.findtext('a:published', '', ns) or e.findtext('a:updated', '', ns) or '')[:10]
            kind = 'commencement order' if re.search(r'(?i)commencement', t) else ('new Act' if typ in ('ukpga', 'asp', 'asc', 'anaw', 'nia') else 'new regulations')
            items.append({'id': 'leg:' + link, 'source': 'legislation.gov.uk', 'kind': kind, 'title': t, 'url': link, 'date': d})
            n += 1
        sources[name] = 'ok (%d)' % n
    except Exception as e:
        sources[name] = 'error: %s' % str(e)[:80]

# 2. UK Parliament bills that moved recently
try:
    d = json.loads(get('https://bills-api.parliament.uk/api/v1/Bills?SortOrder=DateUpdatedDescending&Take=100&CurrentHouse=All&IsDefeated=false&IsWithdrawn=false'))
    n = 0
    for b in d.get('items', []):
        up = (b.get('lastUpdate') or '')[:10]
        if not up or up < (now - datetime.timedelta(days=14)).date().isoformat(): continue
        st = (b.get('currentStage') or {}).get('description', '') or ''
        house = (b.get('currentStage') or {}).get('house', '') or b.get('currentHouse', '')
        stage = (st + (' (' + house + ')' if house else '')).strip()
        items.append({'id': 'bill:%s:%s' % (b.get('billId'), stage), 'source': 'UK Parliament', 'kind': 'bill: ' + (stage or 'updated'),
                      'title': b.get('shortTitle', ''), 'url': 'https://bills.parliament.uk/bills/%s' % b.get('billId'), 'date': up})
        n += 1
    sources['UK Parliament bills'] = 'ok (%d)' % n
except Exception as e:
    sources['UK Parliament bills'] = 'error: %s' % str(e)[:80]

# 3. GOV.UK consultations and draft legislation (last 14 days)
since = (now - datetime.timedelta(days=14)).date().isoformat()
for dt, kind in (('open_consultation', 'consultation opened'), ('closed_consultation', 'consultation closed'),
                 ('consultation_outcome', 'consultation answered'), ('draft_legislation', 'draft legislation')):
    name = 'GOV.UK ' + kind
    try:
        q = urllib.parse.urlencode({'filter_content_store_document_type': dt, 'filter_public_timestamp': 'from:' + since,
                                    'order': '-public_timestamp', 'count': 200, 'fields': 'link,title,public_timestamp'})
        d = json.loads(get('https://www.gov.uk/api/search.json?' + q))
        res = d.get('results', [])
        for r in res:
            link = 'https://www.gov.uk' + r.get('link', '')
            items.append({'id': 'govuk:%s:%s' % (dt, r.get('link', '')), 'source': 'GOV.UK', 'kind': kind, 'title': r.get('title', ''),
                          'url': link, 'date': (r.get('public_timestamp') or '')[:10]})
        sources[name] = 'ok (%d)' % len(res)
    except Exception as e:
        sources[name] = 'error: %s' % str(e)[:80]

# keep the ones that touch our topics, carry the list forward 60 days
keep = {}
prev = os.path.join(ST, 'coming-up', 'report-latest.json')
if os.path.exists(prev):
    try:
        for it in json.load(open(prev, encoding='utf-8')).get('items', []):
            if it.get('first_seen', today) >= (now - datetime.timedelta(days=60)).date().isoformat() and match(it['title']) \
                    and not (it.get('date') and it['date'] < (datetime.date.fromisoformat(it.get('first_seen', today)) - datetime.timedelta(days=30)).isoformat()):
                keep[it['id']] = it
    except Exception:
        pass
added = 0; ai_calls = 0; ai_dropped = 0
def ai_check(it):
    """AI step (if the owner's API key is set): does it really touch a guide, and which ones? Returns False to drop it."""
    global ai_calls, ai_dropped
    if ai_calls >= 80 or 'ai' in it:
        return True
    j = ukwr_ai.ask_json('UK Work Rights is a free site of UK rights guides. Its guides (address slugs): ' + ', '.join(GUIDES[:400]) +
        '\n\nA new official item: ' + it['kind'] + ': "' + it['title'] + '" (' + it['source'] + ').\n'
        'Could this change what one of these guides says, now or later? Reply as {"relevant": true or false, "guides": [up to 3 slugs from the list], "why": "at most 15 plain words"}.', 400, tag=it['title'])
    ai_calls += 1
    if j is None:
        return True
    it['ai'] = True
    if not j.get('relevant'):
        ai_dropped += 1; return False
    it['guides'] = [g for g in (j.get('guides') or []) if g in GUIDES][:3]; it['why'] = str(j.get('why') or '')[:140]
    return True

for k in list(keep):   # items already on the list that the AI step has not looked at yet
    if not ai_check(keep[k]): del keep[k]
print('ai step:', json.dumps(ukwr_ai.USAGE))
for it in items:
    it['title'] = ' '.join(html.unescape(it['title']).split())
    m = match(it['title'])
    if it['id'] in keep: continue
    if it.get('date') and it['date'] < (now - datetime.timedelta(days=30)).date().isoformat(): continue   # the feeds also list older items
    if not m: continue
    it['matched'] = m[:6]; it['first_seen'] = today
    if not ai_check(it): continue
    keep[it['id']] = it; added += 1
lst = sorted(keep.values(), key=lambda i: (i['first_seen'], i.get('date', '')), reverse=True)
week = (now - datetime.timedelta(days=7)).date().isoformat()
bad = [k for k, v in sources.items() if v.startswith('error')]
rep = {'at': now.isoformat(), 'items': lst, 'added_today': added, 'new_7d': sum(1 for i in lst if i['first_seen'] > week),
       'sources': sources, 'sources_failed': len(bad), 'sources_total': len(sources), 'ai_checked': ai_calls, 'ai_dropped': ai_dropped, 'ai_usage': ukwr_ai.USAGE}
if ukwr_ai.SHADOW:   # 5 Dec 2026: free model shadow run (comparison only, never used)
    rep['ai_shadow'] = dict(ukwr_ai.shadow_summary('relevant'), rows=ukwr_ai.SHADOW)
    print('ai shadow:', json.dumps({k: v for k, v in rep['ai_shadow'].items() if k != 'rows'}))
# 10 Dec 2026 (single source plan step 4): the check decides its own result (moved here from ukwr-status-write.py, same
# rules) and writes result, why and counts into report.json (tools/ukwr_notice.py). It opens no issue, so it writes no notice.
import ukwr_notice


def verdict_for(job, rep, now):
    result, why = 'ok', ''
    counts = {'items': len(rep['items']), 'new_7d': rep['new_7d'], 'added_today': rep['added_today'],
              'sources_failed': rep['sources_failed'], 'sources_total': rep['sources_total']}
    au = rep.get('ai_usage') or {}
    counts.update(ai_calls=au.get('calls', 0), ai_input_tokens=au.get('input_tokens', 0), ai_output_tokens=au.get('output_tokens', 0), ai_dropped=rep.get('ai_dropped', 0), ai_credit_low=bool(au.get('credit_low')))
    if au.get('credit_low'):
        result = 'check looks broken'; why = 'Claude API credit has run out: top it up at console.anthropic.com (Billing). The list still works without the AI step.'
    # A heads-up list only: never a finding. Mondays with new items get "heads-up" (one Monday alert on the Checks tab).
    if result == 'check looks broken':
        pass
    elif rep['sources_failed'] * 2 > rep['sources_total']:
        result = 'check looks broken'; why = 'more than half the official lists could not be read'
    elif now.weekday() == 0 and rep['new_7d']:
        result = 'heads-up'
    return result, why, counts


ukwr_notice.attach(rep, 'coming-up', None, verdict_for)
json.dump(rep, open(os.path.join(O, 'report.json'), 'w'), ensure_ascii=False, indent=1)
print('coming up: read', len(items), 'items, on our topics', len(lst), 'new today', added, 'new in 7 days', rep['new_7d'], 'sources failed', len(bad), bad[:5])
if len(bad) == len(sources): sys.exit(1)
