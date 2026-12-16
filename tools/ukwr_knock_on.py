"""UKWR knock-on changes (15 Dec 2026, the owner: "Can we try and put extra scans in places for any other hidden knock-on change locations?").

A new law often rewords other laws in its schedules. S.S.I. 2026/276 (police conduct, 26 Nov 2026) also reworded rule 6 of
S.S.I. 2025/384; legislation.gov.uk had not recorded it yet, so nothing flagged it and a guide stayed out of date for 19 days.
This file reads a new law's OWN text (its /made/data.xml) and says which provisions of which other laws it changes. The law box
check (tools/ukwr-law-box-check.py) uses it: it keeps the ones our guides quote, waits for the start date, reads the quoted
provision, and raises a finding only when legislation.gov.uk shows no sign of the change and the guide does not name the new law.

Nothing here reads the web or writes a file. Test: python3 tools/ukwr-knock-on-test.py
Limits: Acts of a parliament start by later commencement regulations, so their changes are left to legislation.gov.uk's own
"changes not yet applied" list (the check's "outstanding" findings); a change the new law words in an unusual way can be missed."""
import re, html
import xml.etree.ElementTree as ET

TYPES = ('uksi', 'ssi', 'wsi', 'nisr')                      # instruments: they carry their own start date
# local orders that never touch a rights law (same idea as tools/ukwr-coming-up.py)
NOISE = re.compile(r'(?i)(road traffic|trunk road|\(a\d+|\ba\d+\b|\bm\d+\b|motorway|speed limit|temporary (prohibition|restriction)|parking places|waiting restrictions|'
                   r'air navigation|restriction of flying|harbour|pipeline|railway|tramway|drainage|tree preservation|sea fish|fishing|'
                   r'street works|generating station|offshore wind|wind farm|solar|substation|electoral changes|plant health|animal|'
                   r'development consent|compulsory purchase|stopping[- ]up|roads? \(|bridge|reservoir|marine conservation|nature conservation)')
KINDS = {'section': 'section', 'sections': 'section', 'regulation': 'regulation', 'regulations': 'regulation', 'article': 'article',
         'articles': 'article', 'rule': 'rule', 'rules': 'rule', 'paragraph': 'paragraph', 'paragraphs': 'paragraph', 'schedule': 'schedule'}
VERB = re.compile(r'(?i)\b(amended|substitute[ds]?|insert(?:ed)?|omit(?:ted)?|repealed|revoked|for the words|at the end add|renumber)')
REF = re.compile(r'\b((?i:sections?|regulations?|articles?|rules?|paragraphs?|schedule))\s+((?:(?:[0-9]+[A-Za-z]{0,3}|[A-Z](?:\.[0-9]+[A-Z]?)?)(?:\([^)\s]{1,5}\))*(?:\s*(?:,|and|or|to)\s*)?)+)(?![A-Za-z])')
# 16 Dec 2026: the first night raised 82 findings and none was real. A reference counts only where the new law acts on it
# ("In rule 6(3)(b)", "After section 12", "Omit regulation 4", "section 12 is repealed"), not where it only mentions it
# ("under section 116A of the Police Act 1997", "amended in accordance with regulations 3 to 10", "article 2(1) of this Order").
ACTS = re.compile(r'(?:^|[—:;,.]|\band|\]|\b[0-9]{1,3}[A-Z]?|\s[a-z]{1,2}|\([0-9a-z]{1,4}\))\s*(?:In|in|After|after|Before|before|For|for|Omit|omit)\s+(?:the (?:heading (?:to|of)|table in|entry for) )?$')
DONE = re.compile(r'^[^.;]{0,60}?\b(?:is|are) (?:further )?(?:amended|omitted|repealed|revoked|substituted)\b')
OWN = re.compile(r'^\s*(?:\([^)]{0,80}\)\s*)?(?:of|to) (?:this|these) (?:Order|Regulations|Rules|Scheme|Act)\b')
TITLE = re.compile(r'((?:[A-Z(][^,;:“”"]{3,220}?)\b(?:Act|Order|Regulations|Rules|Measure|Scheme)\b(?:\s*\([^)]{2,40}\))*\s+(?:18|19|20)\d\d)')


def item_of(u):
    m = re.search(r'legislation\.gov\.uk/(?:id/)?([a-z]{2,6})/([0-9]{4}|[A-Z][A-Za-z]+[0-9]*/[0-9-]+)/([0-9]+)', u or '')
    return '/'.join(m.groups()) if m else ''


def tname(t):
    """A law's title as a key: small letters and digits only, no leading "the"."""
    return re.sub(r'^the(?=[a-z0-9])', '', re.sub(r'[^a-z0-9]+', '', html.unescape(t or '').lower()))


def title_in(name):
    """The law's title in a source line ("Employment Rights Act 1996, section 124(1A)")."""
    m = TITLE.search(html.unescape(name or ''))
    return m.group(1).strip() if m else ''


def prov_of(url):
    """What a law link points to: (item, kind, number, in a schedule?)."""
    p = re.findall(r'/(section|regulation|article|rule|paragraph)/([0-9]+[A-Za-z]*)', url)
    s = re.search(r'/schedule(?:/([0-9]+[A-Za-z]*))?', url)
    if p: return item_of(url), p[0][0], p[0][1].lower(), bool(s)
    q = re.search(r'/paragraph/([A-Z](?:\.[0-9]+[A-Z]?)?)$', url)  # planning classes: paragraph A.1 of Part 1
    if q: return item_of(url), 'paragraph', q.group(1).lower(), True
    if re.search(r'/schedule/[^/]+/.+', url): return item_of(url), '', '', True   # a part or heading of a schedule: too wide to match by number
    if s: return item_of(url), 'schedule', (s.group(1) or '').lower(), True
    return item_of(url), '', '', False


def _tag(e): return e.tag.rsplit('}', 1)[-1] if isinstance(e.tag, str) else ''


def feed_entries(x):
    """[(item, title, published day)] and whether the feed has more pages."""
    out = []
    for e in re.findall(r'(?s)<entry>.*?</entry>', x):
        i = re.search(r'<id>([^<]+)</id>', e); t = re.search(r'(?s)<title[^>]*>(.*?)</title>', e); d = re.search(r'<published>(\d{4}-\d\d-\d\d)', e)
        if i and item_of(i.group(1)):
            out.append((item_of(i.group(1)), ' '.join(html.unescape(re.sub(r'<[^>]+>', '', t.group(1) if t else '')).split()), d.group(1) if d else ''))
    m = re.search(r'<leg:morePages>(\d+)', x); p = re.search(r'<leg:page>(\d+)', x)
    return out, bool(m and p and int(m.group(1)) > int(p.group(1)))


def wanted(item, title):
    return item.split('/')[0] in TYPES and not NOISE.search(title or '')


def starts(x):
    """The start dates the law's own metadata gives, earliest first."""
    m = re.search(r'(?s)<ukm:ComingIntoForce>(.*?)</ukm:ComingIntoForce>', x)
    return sorted(set(re.findall(r'Date="(\d{4}-\d\d-\d\d)"', m.group(1)))) if m else []


def changes(x, names, known):
    """Read a law's made text. known = every law (item) our guides quote; names = {tname(title): item} for those with a title.
    Returns [{law, kind, num, at, words}]: the quoted laws it changes, the provision named, where in the new law, its words."""
    foot = {}
    for m in re.finditer(r'(?s)<Footnote id="([^"]+)"[^>]*>(.*?)</Footnote>', x):
        c = re.search(r'<Citation [^>]*URI="([^"]+)"', m.group(2))
        if c and item_of(c.group(1)): foot[m.group(1)] = item_of(c.group(1))
    body = re.sub(r'(?s)<ukm:Metadata\b.*?</ukm:Metadata>|<(Footnotes|Commentaries|ExplanatoryNotes|EarlierOrders)\b.*?</\1>', ' ', x)
    root = ET.fromstring(body.encode('utf-8'))

    def words(e, own=False):
        """Text of e: the new words being put in (amendment blocks) left out, footnote marks turned into the law they name."""
        out = []
        def go(n):
            t = _tag(n)
            if t in ('BlockAmendment', 'InlineAmendment'): out.append(' [new words] ')
            elif t == 'FootnoteRef': out.append(' [[%s]] ' % foot.get(n.get('Ref', ''), '?'))
            else:
                if n.text: out.append(n.text)
                for c in n:
                    go(c)
                    if c.tail: out.append(c.tail)
                if t in ('Text', 'Title', 'Pnumber'): out.append(' ')
        go(e); return ' '.join(''.join(out).split())

    whole = words(root); short = {}
    for m in re.finditer(r'“\s*([^”]{3,80}?)\s*”\s*(?:\[\[[^\]]*\]\]\s*)?means\s+(?:the\s+)?(.{10,260}?)(?:;|\.|“)', whole):
        law = named(m.group(2), names, {}, known)
        if law: short[tname(m.group(1))] = law[0]
    out = []; seen = set(); cur = [None, None]                # cur = (law carried forward by "amended as follows", its schedule or body)

    def walk(e, title, part):
        t = _tag(e)
        if t == 'Schedule': part = e.get('id') or id(e)
        for c in e:
            if _tag(c) == 'Title' or _tag(c) == 'TitleBlock': title = words(c) or title
        if t == 'P1':
            w = words(e); laws = acted_on(w, names, short, known)
            other = [m for m in TITLE.finditer(w) if not named(m.group(0), names, short, known) and re.match(r'[^.;]{0,90}\b(?:is|are) (?:further )?amended', w[m.end():])]
            if not laws and title and not other: laws = named(title, names, short, known) if re.search(r'(?i)amend|revo|repeal|modif', title) else []
            if laws: cur[0], cur[1] = (laws[0], part) if len(laws) == 1 else (None, None)
            elif other or (title and TITLE.search(title) and re.search(r'(?i)amend', title)): cur[0] = None   # another law, one we do not quote
            elif cur[1] == part and cur[0]: laws = [cur[0]]
            if laws and VERB.search(w):
                clean = re.sub(r'“[^”]{0,400}”', '“…”', re.sub(r'\[\[[^\]]*\]\]', ' ', w))   # words being taken out are not provisions being changed
                parts_ = re.findall(r'\bPart ([0-9]+[A-Z]?)\b', clean)
                for m in REF.finditer(clean):
                    if OWN.match(clean[m.end():]) or not (ACTS.search(clean[:m.start()]) or DONE.match(clean[m.end():])): continue
                    k = KINDS[m.group(1).lower()]
                    for n in re.findall(r'(?:^|[\s,])([0-9]+[A-Za-z]{0,3}|[A-Z](?:\.[0-9]+[A-Z]?)?)(?=[\s,(]|$)', m.group(2)):
                        if re.fullmatch(r'(18|19|20)\d\d', n): continue     # "Regulations 2025" is a year
                        for law in laws:
                            key = (law, k, n.lower())
                            if key in seen: continue
                            seen.add(key)
                            out.append({'law': law, 'kind': k, 'num': n.lower(), 'parts': parts_, 'at': (e.get('IdURI') or '').split('/id/')[-1],
                                        'words': clean[max(0, m.start() - 20):m.end() + 180].strip()})
            return
        for c in e: walk(c, title, part)
    walk(root, '', 'body')
    return out


def named(w, names, short, known):
    """The quoted laws a piece of text names: by footnote, by full title, or by the short name the new law gives it."""
    got = []
    def put(i):
        if i in known and i not in got: got.append(i)
    for i in re.findall(r'\[\[([^\]]+)\]\]', w): put(i)
    k = tname(re.sub(r'\[\[[^\]]*\]\]', ' ', w))
    for m in re.finditer(r'(?:act|order|regulations|rules|measure|scheme)[a-z]{0,40}(?:18|19|20)\d\d', k):
        for n, i in names.items():
            if len(n) > 12 and k.endswith(n, 0, m.end()): put(i)
    for s, i in short.items():
        if len(s) >= 7 and s in k: put(i)
    return got


def acted_on(w, names, short, known):
    """The quoted laws this paragraph changes, not those it only mentions: "X is amended as follows", "In section 47C of X", "X is revoked"."""
    t = re.sub(r'\s*\[\[([^\]]+)\]\]', lambda m: ' ⟦%s⟧' % m.group(1), w); got = []
    ends = [(m.start(), m.end(), named(m.group(0), names, short, known)) for m in TITLE.finditer(t)]
    ends += [(m.start(), m.end(), [m.group(1)] if m.group(1) in known else []) for m in re.finditer('⟦([^⟧]+)⟧', t)]
    for m in re.finditer(r'\bthe ([0-9]{4} [A-Z][A-Za-z ]{2,50}|[A-Z][A-Za-z ]{2,50})', t):
        k = tname(m.group(1)); hit = [i for s_, i in short.items() if k.startswith(s_)]
        if hit: ends.append((m.start(), m.end(), hit[:1]))
    for a, b, laws in ends:
        if not laws: continue
        after = re.sub('⟦[^⟧]*⟧', '', t[b:b + 200]); before = t[max(0, a - 260):a]
        acts = re.match(r'[^.;]{0,90}?\b(?:is|are) (?:further )?(?:amended|revoked|repealed)', after)
        if not acts:
            refs = [m for m in REF.finditer(before)]
            acts = any(ACTS.search(before[:m.start()]) and re.match(r'\s*(?:\([^)]{0,120}\)\s*)?(?:of|to) ', before[m.end():]) and not re.search(r'[.;]', before[m.end():]) for m in refs)
        if acts:
            for i in laws:
                if i not in got: got.append(i)
    return got


def touches(change, url):
    """Does this change name the provision the link points to?"""
    item, kind, num, sched = prov_of(url)
    if item != change['law'] or not num or num != change['num']: return False
    pt = re.search(r'/part/([0-9]+[A-Z]?)', url)
    if pt and change.get('parts') and pt.group(1) not in change['parts']: return False     # another Part of the same schedule
    return kind == change['kind'] or (sched and kind == 'paragraph' and change['kind'] == 'rule')


def shown(x, amending):
    """Does a provision's page (data.xml) name the amending law anywhere: in a footnote (applied) or in its list of changes to come?"""
    t, y, n = amending.split('/')
    return bool(re.search(r'legislation\.gov\.uk/(?:id/)?%s/%s/%s(?![0-9])' % (t, y, n), x))
