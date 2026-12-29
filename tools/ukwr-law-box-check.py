#!/usr/bin/env python3
"""UKWR law box check v2 (29 Nov 2026; part_quote and long boxes 3 Dec 2026). Runs every night on GitHub, free. It only LOOKS: it never changes the site.
Checks the quote boxes whose source is legislation.gov.uk (the boxes the guidance quote check and the page watch skip).
Usage: ukwr-law-box-check.py PAGES_DIR|live OUT_DIR STATUS_DIR [max_requests]
Every night, with no fetching (all law boxes):
  name_link    the source line names one provision ("Article 84(1)") and the link goes to another (article/100)
  made_link    the link goes straight to a /made or /enacted version and the box has no note saying so
Every night, with fetching (the next max_requests law links, default 300, one request every 2 seconds, carrying on
the next night from where it stopped, so the whole list is covered about every 26 nights):
  dead_link    the link answers 404 or 410 (tried twice)
  not_in_law   a piece of the box is not in the law as legislation.gov.uk shows it today. If the piece is in the as made
               or as enacted text, it says so ("as_made": true).
  prospective  the provision the words sit in (or a part it sits in) is marked Prospective
  extent       the provision the words sit in has an extent that leaves out the guide's nation
  outstanding  legislation.gov.uk lists a change to this provision not yet applied, and that change reaches the guide's nation
  part_quote   (JOB 4, 3 Dec 2026) the box quotes only part of the subsection (or SI paragraph) its words sit in, and the missing
               words are not in any other quote box on the same guide (owner's rules: whole subsection, numbered paragraphs
               whole, no repeats). Provisions over 5,000 letters (long interpretation lists) are not flagged (long-list exception).
               Findings are questions for the owner (wording file via task C), never an automatic change.
Long boxes (class "q-text q-long", since v796) are read too (3 Dec 2026: v1 matched only class="q-text" and skipped them).
part_quote findings, and any finding from a long box, stay quiet (open, no alert) until one whole trip after this change.
A finding is NEW the first night it is seen. The run only counts as "findings" when there is a new one.
The first trip through the whole list is a baseline: everything it finds goes in the report as a backlog, with no alert.
Stops early, politely, if legislation.gov.uk asks it to slow down (429, 503, 403) or stops answering. Never retries a refusal.
Writes OUT_DIR/report.json and OUT_DIR/state.json (kept on the status branch as law-box-check/state.json).
10 Dec 2026 (owner's yes, "Can we start reading both"): before the round, in live runs only, it reads legislation.gov.uk's
Publication Log for each finished day since the last night it read (yesterday, up to 3 days back): the revised wording
published that day (legislation feed) and the changes recorded against each law (changes/affected feed). Every law link on
the guides whose Act or SI is in those feeds is read first tonight, after the dates check's links, so a change to a quoted
law is looked at the night after it is published, not up to 26 nights later. The feed pages count inside the same nightly
limit (max_requests), so legislation.gov.uk gets no more requests than before; at most UKWR_FEED_MAX pages (100) a night.
Links it could not reach tonight are kept in state.json (upd_left) and read first the next night.
15 Dec 2026 (owner's yes, "put extra scans in places for any other hidden knock-on change locations"):
  knock_on     a law in force today rewords a provision a guide quotes, legislation.gov.uk shows no sign of it yet (not applied,
               not on its list of changes to come) and the guide does not name that law. Found by reading each newly published
               instrument's own text (tools/ukwr_knock_on.py), back to 1 May 2026 the first time, at most KNOCK_MAX laws a run.
  not_in_law   no longer counts a box that joins whole passages with our own '" and "', nor list letters that
               legislation.gov.uk draws on the page but leaves out of its data file. Most of the first trip's list was these two.
  outstanding  now says when the change starts ("starts") and whether the guide already names the amending law ("named").
Every not_in_law and outstanding finding keeps its detail in state.json ("detail"), so the list can be sorted without reading
the law again; findings from before this change are read first, once, money and time limits before the rest."""
import re, sys, os, glob, html, json, subprocess, time, unicodedata, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules
import xml.etree.ElementTree as ET
import ukwr_knock_on as knock   # 15 Dec 2026: knock-on changes in a new law's own schedules

P, O, ST = sys.argv[1], sys.argv[2], sys.argv[3]
MAXR = int(sys.argv[4]) if len(sys.argv) > 4 else 300
PAUSE = float(os.environ.get('UKWR_PAUSE', '2.0'))
# 20 Dec 2026 (owner's yes): stop reading at a time budget and save, so a slow night is never cut off by the job's
# 4-hour limit with nothing saved (19 Dec 21:30 run). Counted from the script's start, guide downloads included.
T0 = time.monotonic(); BUDGET = float(os.environ.get('UKWR_BUDGET', '11700'))   # 3 hours 15 minutes
TIME_STOP = 'stopped at the 3 hours 15 minutes time budget: carries on from here next run'
os.makedirs(O, exist_ok=True)
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)

def norm(s):
    s = unicodedata.normalize('NFKC', html.unescape(s)).replace(chr(173), '')
    return re.sub(r'[^a-z0-9£%]+', '', s.lower())
def strip(h):
    h = re.sub(r'(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>', ' ', h)
    return re.sub(r'(?s)<[^>]+>', ' ', h)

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
    print('guides in sitemap', len(gl), 'downloaded', got)
    if got < len(gl) * 0.95: print('STOP: could not download the guides'); sys.exit(1)

# 2. the law boxes
NATION = [('-northern-ireland', {'N.I.'}), ('-england-wales', {'E', 'W'}), ('-scotland', {'S'}), ('-wales', {'W'}), ('-england', {'E'}), ('-gb', {'E', 'W', 'S'})]
def nations(g):
    for suffix, n in NATION:
        if g.endswith(suffix + '.html'): return n
    return set()   # an all-UK guide: no extent finding (the box may be for any nation)
KIND = {'section': r'(?:sections?|s\.|ss\.)', 'regulation': r'(?:regulations?|regs?\.)', 'article': r'(?:articles?|arts?\.)',
        'rule': r'(?:rules?|r\.)', 'paragraph': r'(?:paragraphs?|paras?\.)'}
NOTE = re.compile(r'(?i)as (originally )?(made|enacted)|original version|not (yet )?(been )?updated|only (holds|has) (this|the original)')
boxes = []
for f in sorted(glob.glob(P + '/guide-*.html') + glob.glob(P + '/letter-*.html')):
    s = open(f, encoding='utf-8').read(); g = os.path.basename(f)
    heads = [(m.start(), re.sub('<[^>]+>', '', m.group(1))) for m in re.finditer(r'<h2[^>]*>(.*?)</h2>', s, re.S)]
    for m in re.finditer(r'<div class="q-box[^"]*"[^>]*>(.*?)<p class="q-src(?! q-commence)[^"]*">(.*?)</p>', s, re.S):
        a = re.search(r'<a\b[^>]*href="(https?://(?:www\.)?legislation\.gov\.uk/[^"]+)"[^>]*>(.*?)</a>', m.group(2), re.S)
        bq = re.search(r'<blockquote class="q-text( q-long)?">(.*?)</blockquote>', m.group(1), re.S)
        if not a or not bq: continue
        raw = re.sub(r'(?is)<summary\b[^>]*>.*?</summary>', ' ', html.unescape(bq.group(2)))
        raw = re.sub(r'(?i)</?(?:li|p|ul|ol|table|div|h[1-6]|dt|dd|t[dhr]|thead|tbody|caption|details)\b[^>]*>|<br\s*/?>', '\x00', raw)
        rp = [' '.join(x.split()) for x in re.split(r'\x00|\.\.\.|…', strip(raw))]
        rp = [x for x in rp if len(norm(x)) >= 20]
        if not rp: continue
        h2 = [t for p, t in heads if p < m.start()]
        outside = ' '.join(strip(m.group(0).replace(bq.group(0), ' ')).split())
        boxes.append(dict(guide=g, heading=html.unescape(h2[-1]) if h2 else '', url=html.unescape(a.group(1)).split('#')[0].rstrip('/'),
                          name=' '.join(html.unescape(re.sub('<[^>]+>', '', a.group(2))).split()), rp=rp, frs=[norm(x) for x in rp],
                          note=bool(NOTE.search(outside)), long=bool(bq.group(1))))
print('law boxes', len(boxes), 'law links', len({b['url'] for b in boxes}))
if len(boxes) < 1000: print('STOP: fewer than 1,000 law boxes found (guides not read?)'); sys.exit(1)

found = []   # every finding: {key, kind, guide, heading, url, name, detail}
def add(kind, b, detail, piece=''):
    found.append(dict(key='|'.join([kind, b['guide'], b['url'], norm(piece)[:40]]), kind=kind, guide=b['guide'], heading=b['heading'][:120],
                      url=b['url'], name=b['name'][:160], detail=detail, quiet=bool(b.get('long')) or kind == 'part_quote'))
guide_pieces = {}                                           # every quoted piece on each guide (any source): "no repeats"
for b in boxes: guide_pieces.setdefault(b['guide'], []).extend(b['frs'])

# 3. checks with no fetching
for b in boxes:
    segs = re.findall(r'/(section|regulation|article|rule|paragraph)/([0-9]+[A-Za-z]*)(?=/|$)', b['url'])
    if segs and not re.search(r'[0-9]n[0-9]+$', b['url']):   # "paragraph/2n1": legislation.gov.uk's own numbering, cannot be compared
        k, num = segs[-1]
        named = []
        for m_ in re.finditer(r'(?i)\b' + KIND[k] + r'\s*((?:[0-9]+[A-Z]*(?:\([^)]{1,6}\))*(?:\s*(?:,|and|&|or)\s*)?)+)', b['name']):
            named += [x.upper() for x in re.findall(r'(?i)(?:^|,|and|&|or|\s)\s*([0-9]+[A-Z]*)', m_.group(1))]
        named = [x for x in named if not re.fullmatch(r'(19|20)\d\d', x)]   # "Regulations 2017" is a year, not a regulation
        if named and num.upper() not in named:
            rng = re.search(r'(?i)\b' + KIND[k] + r'\s*([0-9]+)[A-Z]*\s*(?:to|-|–)\s*([0-9]+)', b['name'])
            if not (rng and int(rng.group(1)) <= int(re.match(r'\d+', num).group()) <= int(rng.group(2))):
                add('name_link', b, 'source line names %s %s, the link goes to %s/%s' % (k, ', '.join(named[:3]), k, num))
    if re.search(r'/(made|enacted)(/|$)', b['url']) and not b['note']:
        add('made_link', b, 'links straight to the original version with no note')

# 4. checks with fetching: tonight's share of the links
state = {}
try: state = json.load(open(os.path.join(ST, 'law-box-check', 'state.json'), encoding='utf-8'))
except Exception: pass
urls = sorted({b['url'] for b in boxes})
after = state.get('after', '')
todo = [u for u in urls if u > after] or urls           # carry on after last night's last link; at the end, start again
# 2 Dec 2026 (owner's yes, dated lines plan): law boxes whose quoted words hold a date from 3 days ago to tomorrow (the dates
# check's law_soon list) are read first tonight, outside the round, so a law that starts on a date is looked at that night.
try: soon = [u for u in json.load(open(os.path.join(ST, 'dated-lines', 'report-latest.json'), encoding='utf-8')).get('law_soon', []) if u in set(urls)]
except Exception: soon = []
todo = soon + [u for u in todo if u not in set(soon)]
requests = 0; stopped = ''; checked = []; fails = 0
def get(url):
    global requests
    if not polite.allowed(url): return 'robots', ''   # 9 Dec 2026: legislation.gov.uk robots.txt says no
    time.sleep(PAUSE); requests += 1
    with polite.slot(url): r = subprocess.run(['curl', '-sL', '--compressed', '-m', '60', '-A', UA, '-w', '\n%{http_code}', url], capture_output=True)
    b = r.stdout; i = b.rfind(b'\n'); code = b[i + 1:].decode(errors='ignore').strip()
    return ('000' if r.returncode != 0 else code), b[:i].decode('utf-8', 'ignore')
# 10 Dec 2026: the Publication Log (see the top of this file). Live runs only, never in the smoke test.
def item_of(u):   # "ukpga/1996/18": the Act or SI a law link or a feed identifier belongs to
    m = re.search(r'legislation\.gov\.uk/(?:id/)?([a-z]{2,6})/([0-9]{4}|[A-Z][A-Za-z]+[0-9]*/[0-9-]+)/([0-9]+)', u)
    return '/'.join(m.groups()) if m else ''
FEED_MAX = int(os.environ.get('UKWR_FEED_MAX', '100'))
feed_last = state.get('feed_done', '')
feed_days = []; feed_done = feed_last; feed_pages = 0; feed_note = ''; updated = {}
if sys.argv[1] == 'live' and FEED_MAX > 0:
    d_ = now.date() - datetime.timedelta(days=1)
    while len(feed_days) < 3 and d_.isoformat() > feed_last:
        feed_days.insert(0, d_.isoformat()); d_ -= datetime.timedelta(days=1)
    quoted = {item_of(u) for u in urls} - {''}
    for day in feed_days:
        whole = True
        for kind, path in (('wording', 'legislation/data.feed?format=xml&event=published'), ('changes', 'changes/affected/data.feed?event=published')):
            page = 1
            while whole:
                if feed_pages >= FEED_MAX: whole = False; feed_note = 'feed cut short at %d pages on %s: carries on tomorrow' % (feed_pages, day); break
                code, x = get('https://www.legislation.gov.uk/update/%s/%s&page=%d' % (day, path, page)); feed_pages += 1
                if code != '200' or '<feed' not in x[:1000]:
                    whole = False; feed_note = 'the feed answered %s on %s: carries on tomorrow' % (code, day)
                    if code in ('429', '503', '403'): stopped = 'legislation.gov.uk answered %s on the Publication Log: stopped for tonight' % code
                    break
                ids = re.findall(r'<dc:identifier>([^<]+)</dc:identifier>', x)
                for i_ in ids:
                    k_ = item_of(i_)
                    if k_ in quoted: updated.setdefault(k_, kind)
                if len(ids) < 20: break
                page += 1
            if not whole: break
        if not whole: break
        feed_done = day
url_set = set(urls)
upd = [u for u in state.get('upd_left', []) if u in url_set and u not in set(soon)]
upd += [u for u in urls if item_of(u) in updated and u not in set(soon) and u not in set(upd)]
todo = soon + upd + [u for u in todo if u not in set(soon) and u not in set(upd)]
# 15 Dec 2026: knock-on changes. Read each new instrument's own text once; keep the ones that change a provision we quote.
KNOCK_MAX = int(os.environ.get('UKWR_KNOCK_MAX', '250')); KNOCK_FROM = '2026-05-01'
KNOCK_V = 2                                                  # 16 Dec 2026: the reader got stricter, so the laws read by the first version are read once more
kn = state.get('knock') or {'queue': [], 'read': [], 'lists': {}, 'day': '', 'hits': [], 'v': KNOCK_V}
if kn.get('v') != KNOCK_V: kn['queue'] = kn['queue'] + kn['read']; kn['read'] = []; kn['hits'] = []; kn['v'] = KNOCK_V
kn_read = 0; kn_note = ''
def knock_list(url):
    global kn_note
    page = 1; got = []
    while True:
        code, x = get(url + ('&page=%d' % page if page > 1 else ''))
        if code != '200' or '<feed' not in x[:1500]: kn_note = 'the list of new laws answered %s' % code; return None
        rows, more = knock.feed_entries(x); got += rows
        if not more or (rows and rows[-1][2] and rows[-1][2] < KNOCK_FROM) or page >= 20: return got
        page += 1
if sys.argv[1] == 'live' and KNOCK_MAX > 0:
    known = {item_of(u) for u in urls} - {''}; names = {}
    for b in boxes:
        t_ = knock.title_in(b['name'])
        if t_ and item_of(b['url']): names.setdefault(knock.tname(t_), item_of(b['url']))
    inq = set(kn['queue']) | set(kn['read'])
    def queue(rows):
        for i_, t_, d_ in rows:
            if d_ >= KNOCK_FROM and i_ not in inq and knock.wanted(i_, t_): kn['queue'].append(i_); inq.add(i_)
    yday = (now.date() - datetime.timedelta(days=1)).isoformat()
    for typ in knock.TYPES:                                  # the first time: every instrument published since KNOCK_FROM
        if kn['lists'].get(typ): continue
        rows = knock_list('https://www.legislation.gov.uk/%s/%d/data.feed?results-count=100' % (typ, now.year))
        if rows is None: break
        queue(rows); kn['lists'][typ] = now.date().isoformat()
    if all(kn['lists'].get(t) for t in knock.TYPES):
        day = kn['day'] or min(kn['lists'].values())         # then each day's new laws, once the day is over
        d_ = datetime.date.fromisoformat(day) - datetime.timedelta(days=0 if kn['day'] else 1)
        while d_.isoformat() < yday and not kn_note:
            d_ += datetime.timedelta(days=1)
            rows = knock_list('https://www.legislation.gov.uk/new/%s/data.feed?results-count=100' % d_.isoformat())
            if rows is None: break
            queue(rows); kn['day'] = d_.isoformat()
    while kn['queue'] and kn_read < KNOCK_MAX and not kn_note:
        i_ = kn['queue'][0]; code, x = get('https://www.legislation.gov.uk/%s/made/data.xml' % i_); kn_read += 1
        if code in ('404', '410') or (code == '200' and '<Legislation' not in x[:3000]): kn['queue'].pop(0); kn['read'].append(i_); continue   # only a PDF, or gone
        if code != '200': kn_note = 'stopped at %s: legislation.gov.uk answered %s' % (i_, code); break
        kn['queue'].pop(0); kn['read'].append(i_)
        try: ch = knock.changes(x, names, known)
        except Exception as ex: kn.setdefault('unread', []).append(i_); continue
        st_ = knock.starts(x); ti = re.search(r'<dc:title>([^<]*)</dc:title>', x)
        for c_ in ch:
            for u in urls:
                if knock.touches(c_, u): kn['hits'].append({'url': u, 'by': i_, 'title': html.unescape(ti.group(1)) if ti else '', 'starts': st_, 'at': c_['at'], 'words': c_['words']})
    if kn_note and not stopped and re.search(r'(202|403|429|503)$', kn_note): stopped = 'legislation.gov.uk asked us to slow down while reading new laws (%s): stopped for tonight' % kn_note
today_ = now.date().isoformat(); due = {}
for h_ in kn['hits']:                                        # looked at on each start date it has; with no date, once, now
    looked = h_.get('looked', '')
    if h_['url'] in url_set and (any(looked < d_ <= today_ for d_ in h_['starts']) if h_['starts'] else not looked): due.setdefault(h_['url'], []).append(h_)
MONEY = re.compile(r'£|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|[0-9]+)[ -](?:clear |working |calendar )?(?:days?|weeks?|months?|years?|hours?)\b|per cent|%')
resort = {}
for k in state.get('open', {}):                              # once: findings from before 15 Dec 2026 that have no detail yet
    if k.split('|')[0] in ('not_in_law', 'outstanding') and k not in state.get('detail', {}) and k.split('|')[2] in url_set: resort[k.split('|')[2]] = 1
mt = {u_ for u_ in resort for b in boxes if b['url'] == u_ and MONEY.search(' '.join(b['rp']))} if len(resort) < 3000 else set()
resort = sorted(resort, key=lambda u_: (u_ not in mt, u_))
first = list(due) + [u for u in resort if u not in due]
todo = soon + [u for u in first if u not in set(soon)] + [u for u in upd if u not in set(first)] + [u for u in todo if u not in set(soon) and u not in set(first) and u not in set(upd)]
def body_text(x):
    x = re.sub(r'(?s)<ukm:Metadata\b.*?</ukm:Metadata>', ' ', x)
    x = re.sub(r'(?s)<Commentaries\b.*?</Commentaries>', ' ', x)
    return x
def label(u):   # "reg. 3", "s. 12", "art. 84", "sch. 12" + "para. 7": how legislation.gov.uk names the provision in its change lists
    out = []
    m = re.search(r'/schedule/([0-9]+[A-Za-z]*)', u)
    if m: out.append('sch. ' + m.group(1).lower())
    m = re.search(r'/(section|regulation|article|rule|paragraph)/([0-9]+[A-Za-z]*)', u)
    if m: out.append({'section': 's. ', 'regulation': 'reg. ', 'article': 'art. ', 'rule': 'rule ', 'paragraph': 'para. '}[m.group(1)] + m.group(2).lower())
    return out
def hits(affected, labs):
    a = affected.lower()
    # 15 Dec 2026: rules of court sit in a schedule; our link says paragraph/6, legislation.gov.uk's list says "Sch. rule 6"
    def one(l): return re.search(r'(^|[^a-z0-9])' + re.escape(l) + r'($|[^a-z0-9])', a)
    return bool(labs) and all(one(l) or (l.startswith('para. ') and one(l.replace('para. ', 'rule '))) for l in labs)
def where(root, piece):
    """The smallest part of the law that holds the piece, with the Status and RestrictExtent that apply to it."""
    memo = {}
    def nt(e):
        if id(e) not in memo: memo[id(e)] = norm(''.join(e.itertext()))
        return memo[id(e)]
    status = set(); extent = ''; e = root
    while True:
        if e.get('Status'): status.add(e.get('Status'))
        if e.get('RestrictExtent'): extent = e.get('RestrictExtent')
        nxt = next((c for c in e if piece in nt(c)), None)
        if nxt is None: return status, extent
        e = nxt
UNIT = ('P2', 'P1')
def unit_of(root, piece):
    """The smallest subsection (P2) or, failing that, section / SI paragraph (P1) that holds the piece."""
    memo = {}
    def nt(e):
        if id(e) not in memo: memo[id(e)] = norm(''.join(e.itertext()))
        return memo[id(e)]
    best = None; e = root
    while True:
        tag = e.tag.rsplit('}', 1)[-1]
        if tag in UNIT and (best is None or tag == 'P2'): best = e
        nxt = next((c for c in e if piece in nt(c)), None)
        if nxt is None: return best
        e = nxt
def uncovered(U, pieces):
    """The longest run of U (normalised text of the unit) that no piece covers."""
    mask = bytearray(len(U))
    for p in set(pieces):
        if len(p) < 12: continue
        i = U.find(p)
        while i >= 0:
            mask[i:i + len(p)] = b'\x01' * len(p); i = U.find(p, i + 1)
    # 29 Dec 2026: a paragraph of a box that runs over two or more subsections is longer than this one, so it is never found
    # inside it. A run of words that stands whole inside one paragraph on the guide is shown (524 of 1,669 findings were this).
    wide = [p for p in set(pieces) if len(p) >= 40]
    i = 0
    while i < len(U):
        if mask[i]: i += 1; continue
        j = i
        while j < len(U) and not mask[j]: j += 1
        if j - i >= 40 and any(U[i:j] in p for p in wide): mask[i:j] = b'\x01' * (j - i)
        i = j
    best = (0, 0); i = 0
    while i < len(U):
        if not mask[i]:
            j = i
            while j < len(U) and not mask[j]: j += 1
            if j - i > best[1] - best[0]: best = (i, j)
            i = j
        else: i += 1
    return best
# 15 Dec 2026: is the piece in the law, whatever joins or list letters differ?
JOIN = re.compile(r'["”]\s*[,;]?\s*(?:and|or|then)?\s*["“]')
LAB = re.compile(r'\(([0-9]{1,3}[A-Za-z]{0,2}|[a-z]{1,2}|[ivxl]{1,6}|[A-Z]{1,2})\)')
def unlabel(t):
    """List letters off ("(a) in relation to"), references kept ("regulation 23(1)", "paragraph (4)")."""
    def one(m):
        before = t[max(0, m.start() - 24):m.start()]
        return m.group(0) if re.search(r'(?i)([0-9a-z)]|\b(sub-?paragraphs?|sub-?sections?|paragraphs?|heads?) |\) (and|or|to) )$', before) else ' '
    return LAB.sub(one, t)
def loose(root):
    out = []
    def go(e):
        t = e.tag.rsplit('}', 1)[-1] if isinstance(e.tag, str) else ''
        if t != 'Pnumber':
            if e.text: out.append(e.text)
            for c in e:
                go(c)
                if c.tail: out.append(c.tail)
        if t in ('Text', 'Title', 'Pnumber', 'Number'): out.append(' ')
    go(root); return norm(unlabel(' '.join(''.join(out).split())))
def in_law(shown, T, TL):
    shown = re.sub(r'^\s*(?:and|or|that|the \w+)\s*(?=["“])', '', shown)                              # our own word before the quote
    parts = [x.strip(' "“”') for x in JOIN.split(shown)]
    for x in parts:
        n_ = norm(x)
        if len(n_) < 12 or n_ in T or norm(unlabel(x)) in TL: continue
        y = re.sub(r'^\(?[0-9]{1,4}[A-Z]{0,3}\)?[.\s]+(?:[—-]\s*)?', '', x)                      # "94 Right to ...": the number sits after the heading in the data
        if y != x and len(norm(y)) >= 12 and (norm(y) in T or norm(unlabel(y)) in TL): continue
        z = re.sub(r'^[a-z]{1,3}\s+(?=[A-Z])', '', x)                                                   # "b In calculating": a bare list letter
        if z != x and norm(unlabel(z)) in TL: continue
        return False
    return True
guide_laws = {}                                             # the laws each guide names in its source lines
for b in boxes: guide_laws.setdefault(b['guide'], set()).add(item_of(b['url']))
details = dict(state.get('detail', {}))
by_url = {}
for b in boxes: by_url.setdefault(b['url'], []).append(b)
for u in todo:
    if requests >= MAXR or stopped: break
    if time.monotonic() - T0 > BUDGET: stopped = TIME_STOP; break
    code, x = get(u + '/data.xml')
    if code in ('404', '410'):
        code2, _ = get(u)                                   # the page itself, once more, before calling it dead
        if code2 in ('404', '410'):
            for b in by_url[u]: add('dead_link', b, 'the link answers ' + code2)
            checked.append(u); fails = 0; continue
        code = code2 if code2 != '200' else 'no data file'
    if code != '200' or '<Legislation' not in x[:3000]:
        fails += 1
        if code in ('429', '503', '000', '403') or fails >= 5:
            stopped = 'legislation.gov.uk answered %s at %s: stopped for tonight' % (code, u); break
        continue                                            # not read: left for the next time round, never a finding
    fails = 0; checked.append(u)
    try: root = ET.fromstring(body_text(x).encode('utf-8'))
    except Exception: continue
    T = norm(''.join(root.itertext())); TL = loose(root)
    made_text = None
    eff = []
    for t, inner in re.findall(r'(?s)<ukm:UnappliedEffect\b([^>]*?)(?:/>|>(.*?)</ukm:UnappliedEffect>)', x):
        e = dict(re.findall(r'([A-Za-z]+)="([^"]*)"', t)); dates = re.findall(r'<ukm:InForce\b([^>]*)>', inner)
        e['_starts'] = sorted(set(re.findall(r'\bDate="(\d{4}-\d\d-\d\d)"', ' '.join(dates)))); e['_prospective'] = 'Prospective="true"' in ' '.join(dates)
        eff.append(e)
    labs = label(u)
    for b in by_url[u]:
        need = nations(b['guide'])
        for piece, shown in zip(b['frs'], b['rp']):
            if piece not in T and in_law(shown, T, TL): continue
            if piece not in T:
                as_made = False
                if not re.search(r'/(made|enacted)$', u):
                    if made_text is None:
                        mv = re.search(r'<atom:link[^>]*rel="http://purl\.org/dc/terms/hasVersion"[^>]*href="([^"]+)"[^>]*title="(?:made|enacted)"', x) \
                             or re.search(r'<atom:link[^>]*href="([^"]+)"[^>]*title="(?:made|enacted)"', x)
                        made_text = ''
                        if mv and requests < MAXR + 20:
                            c3, x3 = get(mv.group(1).replace('http://', 'https://') + '/data.xml')
                            if c3 == '200': made_text = norm(strip(body_text(x3)))
                    as_made = bool(made_text) and piece in made_text
                add('not_in_law', b, {'ours': shown[:300], 'as_made': as_made}, shown)
                continue
            status, extent = where(root, piece)
            un = unit_of(root, piece)
            if un is not None:
                U = norm(''.join(un.itertext()))
                if 0 < len(U) <= 5000:
                    a_, z_ = uncovered(U, guide_pieces.get(b['guide'], []))
                    if z_ - a_ >= 40:
                        add('part_quote', b, {'ours': shown[:160], 'missing_letters': z_ - a_, 'unit_letters': len(U),
                                              'missing_starts': U[a_:a_ + 60]}, 'unit' + U[:40])   # one finding per unit
            if 'Prospective' in status: add('prospective', b, {'ours': shown[:160]}, shown)
            have = set(extent.replace(' ', '').split('+')) if extent else set()
            if need and have and not need <= have:
                add('extent', b, {'ours': shown[:160], 'law_extent': extent, 'guide_nation': '+'.join(sorted(need))}, shown)
        for e in eff:
            if e.get('RequiresApplied') == 'true' and hits(e.get('AffectedProvisions', ''), labs):
                reach = set((e.get('AffectingEffectsExtent') or e.get('AffectedExtent') or '').replace(' ', '').split('+')) - {''}
                if not need or not reach or need & reach:
                    add('outstanding', b, {'change': e.get('Type', ''), 'by': e.get('AffectingURI', ''), 'provision': e.get('AffectedProvisions', ''),
                                           'reaches': '+'.join(sorted(reach)), 'starts': e['_starts'], 'prospective': e['_prospective'],
                                           'named': item_of(e.get('AffectingURI', '')) in guide_laws[b['guide']]}, e.get('AffectingURI', '') + e.get('AffectedProvisions', ''))

    for a_ in [h_ for h_ in kn['hits'] if h_['url'] == u and (not h_['starts'] or h_['starts'][0] <= today_)]:   # 15 Dec 2026: knock-on changes to this provision that have started
        if knock.shown(x, a_['by']): continue               # applied, or on the list of changes to come: the checks above see it
        for b in by_url[u]:
            if a_['by'] in guide_laws[b['guide']]: continue # the guide already quotes the new law
            add('knock_on', b, {'by': a_['by'], 'title': a_['title'], 'starts': a_['starts'], 'at': a_['at'], 'words': a_['words'][:300]}, a_['by'])

found = list({f_['key']: f_ for f_ in found}.values())   # one finding per key (two boxes with the same words and link count once)
# 12 Dec 2026 (owner's card ukworkrights-site#329): tools/ukwr-law-box-ok.json lists findings read by hand on legislation.gov.uk
# that need no change. They are left out of "open" and "new" and listed under "reviewed". The key holds the flagged words or
# change, so if the box words or the change move, the finding comes back as new.
try: OK = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ukwr-law-box-ok.json'), encoding='utf-8')).get('reviewed', {})
except Exception: OK = {}
reviewed = [dict(f_, reviewed=OK[f_['key']]) for f_ in found if f_['key'] in OK]
found = [f_ for f_ in found if f_['key'] not in OK]
# 5. what is new
seen = state.get('open', {})                                # key -> the day it was first seen
done = set(checked); keep = {}
done_ = set(checked)
details = {k: v for k, v in details.items() if k.split('|')[2] not in done_}
for f_ in found:
    if f_['kind'] in ('not_in_law', 'outstanding', 'knock_on'): details[f_['key']] = dict(f_['detail'], heading=f_['heading'], name=f_['name'])
for h_ in kn['hits']:                                       # looked at: the finding itself carries it from here
    if h_['url'] in done_ and h_ in due.get(h_['url'], []): h_['looked'] = today_
for k, day in seen.items():                                 # a finding on a link not read tonight stays open as it was
    kind, g, u = k.split('|')[:3]
    if kind in ('name_link', 'made_link') or u in done or k in OK: continue
    keep[k] = day
rounds = int(state.get('rounds', 0))                        # whole trips through the list so far
pq_from = int(state.get('pq_from', rounds))                 # 3 Dec 2026: the trip during which part_quote and long boxes started
pq_quiet = rounds < pq_from + 2                             # quiet until one whole trip after that trip
new = []
for f_ in found:
    f_['first_seen'] = seen.get(f_['key'], now.date().isoformat()); keep[f_['key']] = f_['first_seen']
    if f_['key'] not in seen and not (pq_quiet and f_.pop('quiet', False)): new.append(f_)
    f_.pop('quiet', None)
baseline = rounds == 0                                      # tonight is part of the first trip (even if it finishes it)
reg = [u for u in checked if u not in set(soon) and u not in set(upd) and u not in set(first)]   # the round carries on from the last link read in its own order
if stopped or requests >= MAXR: nxt = reg[-1] if reg else after     # carry on from here tomorrow
else: nxt = ''; rounds += 1                                 # reached the end of the list: start again tomorrow
upd_left = [u for u in upd if u not in done]               # 10 Dec 2026: updated laws not reached tonight go first tomorrow
state = {'after': nxt, 'open': keep, 'at': now.isoformat(), 'rounds': rounds, 'pq_from': pq_from, 'feed_done': feed_done, 'upd_left': upd_left,
         'detail': {k: v for k, v in details.items() if k in keep}, 'knock': kn}
json.dump(state, open(O + '/state.json', 'w'), ensure_ascii=False)
kinds = {}
for f_ in found: kinds[f_['kind']] = kinds.get(f_['kind'], 0) + 1
rep = {'at': now.isoformat(), 'boxes': len(boxes), 'links': len(urls), 'checked_tonight': len(checked), 'requests': requests,
       'left_this_round': len([u for u in urls if u > state['after']]) if state['after'] else 0, 'stopped': stopped,
       'kinds': kinds, 'read_first_for_dates': len(soon), 'minutes': round((time.monotonic() - T0) / 60),
       'law_updates': {'days': feed_days, 'feed_done': feed_done, 'feed_pages': feed_pages, 'laws_updated_quoted': sorted(updated),
                       'links_read_first': len([u for u in upd if u in done]), 'left_for_tomorrow': len(upd_left), 'note': feed_note},
       'knock_on': {'laws_read': kn_read, 'laws_waiting': len(kn['queue']), 'laws_read_in_all': len(kn['read']), 'matches': len(kn['hits']), 'day': kn['day'], 'note': kn_note},
       'resorting': len([u for u in resort if u not in done]), 'open': len(keep), 'baseline': baseline, 'new': new[:300], 'new_count': len(new), 'found_tonight': found[:1500], 'reviewed_count': len(reviewed), 'reviewed': reviewed[:300]}
# 10 Dec 2026 (single source plan step 4): the check says what it found. Its result, why and counts (moved here from
# ukwr-status-write.py, same rules) and its notice block (the issue's words, moved here from ukwr-notify.py, same words)
# go into report.json; the reporters only pass them on (tools/ukwr_notice.py).
import ukwr_notice


def verdict_for(job, rep, now):
    result, why = 'ok', ''
    counts = {'boxes': rep['boxes'], 'links': rep['links'], 'checked_tonight': rep['checked_tonight'], 'requests': rep['requests'],
              'left_this_round': rep['left_this_round'], 'open': rep['open'], 'changed': rep['new_count'], 'kinds': rep['kinds'], 'baseline': rep['baseline']}
    if rep['boxes'] < 10000:
        result = 'check looks broken'; why = 'fewer than 10,000 law boxes found'
    else:
        if rep.get('stopped'): why = rep['stopped']          # stopped politely for the night: still "ok", it carries on tomorrow
        if rep['baseline']: result = 'baseline'
        elif rep['new_count']: result = 'findings'
    return result, why, counts


def notice_for(job, rep):
    return ukwr_notice.make('{changed} new things to look at',
        ['{boxes} law boxes on {links} links. Read tonight: {checked_tonight}. New: {changed}. Open in all: {open}. By kind tonight: {kinds:json}.',
         'Every one of these is a question for the owner (a wording file), never an automatic change.'],
        mark={'first': ['new']})


ukwr_notice.attach(rep, 'law-box-check', notice_for, verdict_for)
json.dump(rep, open(O + '/report.json', 'w'), ensure_ascii=False, indent=1)
print('law box check: boxes', len(boxes), 'links', len(urls), 'read tonight', len(checked), 'requests', requests, 'new', len(new), 'open', len(keep), kinds, stopped)
