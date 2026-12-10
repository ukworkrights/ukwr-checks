#!/usr/bin/env python3
"""UKWR whole passage check (1 Dec 2026, owner: "I want to make sure we're covering everything ... I don't want us giving
our stuff that's not a whole picture"). Usage: ukwr-whole-passage.py PAGES_DIR LIBRARY_DIR OUT_DIR

Reads the guides (PAGES_DIR, as saved by ukwr-library.py) and the source library (LIBRARY_DIR/index.json and its files).
For each guide heading and each official source its boxes quote, it finds the paragraphs and lists the boxes quote on that
source today and reports:
 - list: a list we quote (2+ of its items, or one long item) with items our boxes leave out;
 - paragraph: a paragraph we quote only part of.
Boxes under the same heading with the same source are taken together (a list may be split across boxes). A list whose
quoted items all belong to another list we quote in full is not counted (two lists sharing an item).
Owner's rule (29 Nov 2026): a LONG list (definitions, classes) may give its opening line plus only the items the section
needs: those findings are marked "long list" so they can be sorted, never hidden.
v2 (1 Dec 2026, owner: "I don't want loads of repeats of guides but I want the full copy, the header doesn't really matter"):
a box piece counts as a part-quote only when it starts a sentence in the official paragraph (or is 120+ letters), and
words quoted under ANY heading of the same guide count as covered (no repeats); pointer sentences still count.
Findings checked by hand and fine go in tools/ukwr-whole-passage-ok.json (key -> reason) and are left out next time.
Writes OUT_DIR/report.json. Prints counts only. Looks only: never changes a guide."""
import re, sys, os, json, glob, html, hashlib, unicodedata

P, L, O = sys.argv[1], sys.argv[2], sys.argv[3]; os.makedirs(O, exist_ok=True)
HERE = os.path.dirname(os.path.abspath(__file__))
SKIP = ('legislation.gov.uk', 'caa.co.uk', 'niassembly.gov.uk', 'nhsemployers.org')   # nhsemployers.org: 4 Dec 2026, Matt D6, until NHS Employers answers about public copies
LONG = 12   # a list of more than this many items counts as a long list


def norm(s):
    s = html.unescape(s); s = unicodedata.normalize('NFKC', s); s = s.replace(chr(173), '')
    return re.sub(r'[^a-z0-9£%]+', '', s.lower())


def strip(h):
    h = re.sub(r'(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>', ' ', h); return re.sub(r'(?s)<[^>]+>', ' ', h)


# near() and FOOTNUM: the quote check's own (v4), loaded from it so the two always agree
_qs = open(os.path.join(HERE, 'ukwr-guidance-quote-check.py'), encoding='utf-8').read()
_g = {}; exec('import re\nMARK=re.compile' + _qs.split('\nMARK=re.compile', 1)[1].split('\ndef nofoot')[0], _g); near = _g['near']

OK = {}
try: OK = json.load(open(os.path.join(HERE, 'ukwr-whole-passage-ok.json'), encoding='utf-8'))
except Exception: pass

# 1. the boxes, by guide heading and source
groups = {}
GUIDE = {}   # all box text on each guide (owner 1 Dec 2026: no repeats; words quoted under any heading of the guide count)
for f in sorted(glob.glob(P + '/guide-*.html') + glob.glob(P + '/letter-*.html')):
    s = open(f, encoding='utf-8', errors='ignore').read(); g = os.path.basename(f)
    heads = [(m.start(), html.unescape(re.sub('<[^>]+>', '', m.group(1)))) for m in re.finditer(r'<h2[^>]*>(.*?)</h2>', s, re.S)]
    last = None
    for m in re.finditer(r'<div class="q-box[^"]*"[^>]*>(.*?)<p class="q-src(?! q-commence)[^"]*">(.*?)</p>', s, re.S):
        bq = re.search(r'<blockquote class="q-text[^"]*">(.*?)</blockquote>', m.group(1), re.S)
        if not bq: continue
        urls = [html.unescape(u).split('#')[0] for u in re.findall(r'href="(https?://[^"]+)"', m.group(2))]
        if not urls: urls = last or []
        else: last = urls
        if not urls or any(k in urls[0] for k in SKIP): continue
        h2 = [t for p, t in heads if p < m.start()]; hd = h2[-1] if h2 else ''
        raw = re.sub(r'(?is)<summary\b[^>]*>.*?</summary>', ' ', html.unescape(bq.group(1)))
        allt = norm(strip(raw))
        parts = re.sub(r'(?i)</?(?:li|p|ul|ol|table|div|h[1-6]|dt|dd|t[dhr]|thead|tbody|caption|details)\b[^>]*>|<br\s*/?>', '\x00', raw)
        pieces = [norm(x) for x in re.split(r'\x00|\.\.\.|…', strip(parts))]
        GUIDE[g] = GUIDE.get(g, '') + allt
        e = groups.setdefault((g, hd, urls[0]), {'all': '', 'pieces': []})
        e['all'] += allt; e['pieces'] += [x for x in pieces if len(x) >= 30]

# 2. the library
idx = json.load(open(L + '/index.json', encoding='utf-8'))
cache = {}
def source(u):
    if u in cache: return cache[u]
    r = None; i = idx.get(u)
    if i and i.get('status') == '200':
        try: r = json.load(open(L + '/' + i['file'], encoding='utf-8'))
        except Exception: r = None
    if r:
        paras = [(norm(b[2]), b[2], starts(b[2])) for b in r['blocks'] if b[0] == 'p' and len(norm(b[2])) >= 40]
        lists = {}
        for b in r['blocks']:
            if b[0] == 'li' and len(norm(b[2])) >= 4: lists.setdefault(b[1], []).append((norm(b[2]), b[2]))
        r = (paras, [v for v in lists.values() if len(v) >= 2])
    cache[u] = r; return r


def starts(t):
    """Where each sentence of an official paragraph starts, counted in norm() letters (v2, 1 Dec 2026): a box piece
    counts as a partial quote of a paragraph only when it starts a sentence there, so a short list item ("at work",
    "on an approved training scheme") found in the middle of an unrelated paragraph is not a finding."""
    out, n = {0}, 0
    for sen in re.split(r'(?<=[.;:!?])\s+', t):
        n += len(norm(sen)); out.add(n)
    return out


def key(g, hd, u, kind, text):
    return hashlib.sha1('|'.join([g, hd, u, kind, norm(text)[:200]]).encode()).hexdigest()[:12]


# 3. compare
rep = dict(headings=0, complete=0, unread=0, list=[], paragraph=[], ok_skipped=0)
for (g, hd, u), e in sorted(groups.items()):
    src = source(u)
    if src is None: rep['unread'] += 1; continue
    rep['headings'] += 1; paras, lists = src; allt = e['all']; bad = False
    gt = GUIDE.get(g, '')
    def inbox(x): return x in allt or near(x, allt, False)
    def covered(x): return inbox(x) or x in gt
    cand = []
    for items in lists:
        hit = [it for it in items if len(it[0]) >= 15 and inbox(it[0])]
        if not (len(hit) >= 2 or (hit and len(hit[0][0]) >= 60)): continue
        cand.append((items, {h[0] for h in hit}, [it for it in items if not covered(it[0])]))
    full = [h for items, h, miss in cand if not miss]
    for items, hit, miss in cand:
        if not miss or any(hit <= fh for fh in full): continue
        k = key(g, hd, u, 'list', ' '.join(m[0] for m in miss))
        if k in OK: rep['ok_skipped'] += 1; continue
        bad = True
        rep['list'].append(dict(key=k, guide=g, heading=hd, url=u, quoted=len(items) - len(miss), of=len(items),
                                long_list=len(items) > LONG, left_out=[m[1] for m in miss]))
    for pn, pt, st in paras:
        if covered(pn) or all(covered(norm(x)) for x in re.split(r'(?<=[.;:!?])\s+', pt) if len(norm(x)) >= 4): continue
        part = [x for x in e['pieces'] if x in pn and len(pn) - len(x) >= 25 and (pn.find(x) in st or len(x) >= 120)]
        if not part: continue
        k = key(g, hd, u, 'paragraph', pn)
        if k in OK: rep['ok_skipped'] += 1; continue
        bad = True
        rep['paragraph'].append(dict(key=k, guide=g, heading=hd, url=u, whole=pt))
    if not bad: rep['complete'] += 1
# 10 Dec 2026 (single source plan step 4): the check says what it found. Its notice block (the issue's words and what the
# findings mark is made from, moved here from ukwr-notify.py, same words) goes into report.json; the reporter only posts
# it (tools/ukwr_notice.py). Numbers in {braces} are filled from the status row when the issue is written (the status writer finds which are new since last week).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ukwr_notice


def notice_for(job, rep):
    return ukwr_notice.make('{changed} boxes leave out official words',
        ['{changed} new this week. In all: {lists} lists with items left out, {paragraphs} paragraphs only partly quoted (long lists, the kept exception, not counted: {long_lists}). {complete} of {headings} guide headings complete.'],
        mark={'first': ['new']})


ukwr_notice.attach(rep, 'whole-passage', notice_for)
json.dump(rep, open(O + '/report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('headings', rep['headings'], 'complete', rep['complete'], '| lists with items left out', len(rep['list']),
      '(long lists', sum(x['long_list'] for x in rep['list']), ') | paragraphs only partly quoted', len(rep['paragraph']),
      '| sources not in the library', rep['unread'], '| checked by hand and fine', rep['ok_skipped'])
