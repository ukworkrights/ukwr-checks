#!/usr/bin/env python3
"""Offline test of the knock-on scan and the sorting of "not in law" (15 Dec 2026). Reads nothing from the web.
The first case is the one that was missed: S.S.I. 2026/276 rewords rule 6 of S.S.I. 2025/384 in its schedule 1."""
import os, re, sys, json, html, shutil, tempfile, unicodedata, datetime
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import ukwr_knock_on as K
n = [0, 0]
def ok(c, m):
    n[0 if c else 1] += 1
    if not c: print('FAIL', m)
ID = 'http://www.legislation.gov.uk/id/'
def law(body, date='2026-11-26', foot=''):
    return ('<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation" xmlns:ukm="m" xmlns:dc="d"><ukm:Metadata><dc:title>The Test Amendment Regulations 2026</dc:title>'
            '<ukm:ComingIntoForce><ukm:DateTime Date="%s"/></ukm:ComingIntoForce></ukm:Metadata>%s<Footnotes>%s</Footnotes></Legislation>' % (date, body, foot))
FOOT = '<Footnote id="f1"><FootnoteText><Para><Text><Citation URI="' + ID + 'ssi/2025/384" id="c1">S.S.I. 2025/384</Citation> as amended by <Citation URI="' + ID + 'ssi/2026/34" id="c2">S.S.I. 2026/34</Citation></Text></Para></FootnoteText></Footnote>'
SCHED = ('<Body><P1 IdURI="' + ID + 'ssi/2026/276/regulation/3"><Pnumber>3</Pnumber><P1para><Text>Regulation 6 applies to a constable.</Text></P1para></P1></Body>'
         '<Schedule id="schedule-1"><ScheduleBody><P1group><Title>Amendment of the Test Tribunal (Procedure) Regulations 2025</Title>'
         '<P1 IdURI="' + ID + 'ssi/2026/276/schedule/1/paragraph/2"><Pnumber>2</Pnumber><P1para><P2><Pnumber>1</Pnumber><P2para><Text>The rules in the schedule of the Test Tribunal (Procedure) Regulations 2025<FootnoteRef Ref="f1"/> are amended as follows.</Text></P2para></P2>'
         '<P2><Pnumber>2</Pnumber><P2para><Text>In rule 6(3)(b) (notice of appeal), in head (i), for “regulation 23(1)”, substitute <InlineAmendment>“regulation 23(1) or, as the case may be, regulation 23M(1)”</InlineAmendment>,</Text></P2para></P2></P1para></P1></P1group></ScheduleBody></Schedule>')
x = law(SCHED, foot=FOOT); known = {'ssi/2025/384', 'ukpga/1996/18'}; names = {K.tname('Employment Rights Act 1996'): 'ukpga/1996/18'}
c = K.changes(x, names, known); got = {(a['law'], a['kind'], a['num']) for a in c}
ok(got == {('ssi/2025/384', 'rule', '6')}, 'the missed case: rule 6 only, not regulation 23 or the year: %s' % got)
U6 = 'https://www.legislation.gov.uk/ssi/2025/384/schedule/paragraph/6'
ok(any(K.touches(a, U6) for a in c) and not any(K.touches(a, U6.replace('/6', '/7')) for a in c), 'rule 6 is schedule paragraph 6, not 7')
ok(K.starts(x) == ['2026-11-26'], 'start date')
P = lambda i, t: '<P1 IdURI="%suksi/2026/9/schedule/paragraph/%d"><Pnumber>%d</Pnumber><P1para><Text>%s</Text></P1para></P1>' % (ID, i, i, t)
c = K.changes(law('<Schedule id="s"><ScheduleBody>' + P(1, 'The Employment Rights Act 1996 is amended as follows.') + P(2, 'In section 98 (general), after subsection (2) insert <InlineAmendment>“(2A) section 12”</InlineAmendment>.') + P(3, 'Omit section 124A.') + '</ScheduleBody></Schedule>'
                  '<Schedule id="t"><ScheduleBody>' + P(4, 'In section 50, omit paragraph (b).') + '</ScheduleBody></Schedule>'), names, known)
ok({(a['kind'], a['num']) for a in c} == {('section', '98'), ('section', '124a')}, 'carried forward by "amended as follows", only inside that schedule: %s' % [(a['kind'], a['num']) for a in c])
c = K.changes(law('<Body>' + P(1, 'In these Regulations “the 1996 Act” means the Employment Rights Act 1996.') + P(2, 'In section 47C of the 1996 Act, for “six” substitute “nine”.') + '</Body>'), names, known)
ok(('section', '47c') in {(a['kind'], a['num']) for a in c}, 'a short name the new law gives')
ok(K.wanted('ssi/2026/276', 'The Police Service of Scotland (Conduct) Amendment Regulations 2026') and not K.wanted('uksi/2026/5', 'The A12 Trunk Road (Temporary Speed Limit) Order 2026') and not K.wanted('ukpga/2026/3', 'Some Act 2026'), 'which laws are read')
# 16 Dec 2026: the kinds of mention the first night took for changes (82 findings, none real)
N2 = {K.tname('Police Act 1997'): 'ukpga/1997/50', K.tname('Electricity Act 1989'): 'ukpga/1989/29', K.tname('Town and Country Planning (General Permitted Development) (England) Order 2015'): 'uksi/2015/596',
      K.tname('Trade Union and Labour Relations (Consolidation) Act 1992'): 'ukpga/1992/52', K.tname('Parliamentary Commissioner Act 1967'): 'ukpga/1967/13'}; K2 = set(N2.values())
def got2(*t): return {(a['law'], a['kind'], a['num']) for a in K.changes(law('<Schedule id="s"><ScheduleBody>' + ''.join(P(i + 1, x_) for i, x_ in enumerate(t)) + '</ScheduleBody></Schedule>'), N2, K2)}
ok(not got2('In the Schedule (fees for information under section 116A of the Police Act 1997), in sub-paragraph (a), for “x” substitute “y”.'), 'a section only mentioned')
ok(not got2('The Town and Country Planning (General Permitted Development) (England) Order 2015 is amended in accordance with articles 3 to 9.'), 'the new law\'s own articles')
ok(not got2('“the undertaking” has the meaning given in article 2(1) of this Order and paragraph 2 of Schedule 6 to the Electricity Act 1989, substituted by this Order.'), 'a definition')
ok(not got2('In Schedule A2 (tribunal jurisdictions to which section 207A applies) to the Trade Union and Labour Relations (Consolidation) Act 1992, after the entry relating to section 189 of that Act insert “x”.') & {('ukpga/1992/52', 'section', '207a'), ('ukpga/1992/52', 'section', '189')}, 'a heading in brackets')
ok(got2('In Schedule 2 to the Parliamentary Commissioner Act 1967, omit paragraph 4.', 'The Hallmarking Act 1973 is amended as follows.', 'In section 6(3) (standard trial plates), for “x” substitute “y”.') == {('ukpga/1967/13', 'paragraph', '4'), ('ukpga/1967/13', 'schedule', '2')} or ('ukpga/1967/13', 'section', '6') not in got2('In Schedule 2 to the Parliamentary Commissioner Act 1967, omit paragraph 4.', 'The Hallmarking Act 1973 is amended as follows.', 'In section 6(3) (standard trial plates), for “x” substitute “y”.'), 'another law that starts in between')
G1 = 'https://www.legislation.gov.uk/uksi/2015/596/schedule/2/part/1/crossheading/class-d-porches/paragraph/D.1'
c = K.changes(law('<Schedule id="s"><ScheduleBody>' + P(1, 'In the Town and Country Planning (General Permitted Development) (England) Order 2015, Class D of Part 2 of Schedule 2 is amended as follows.') + P(2, 'In paragraph D.1 of Part 2, omit “x”.') + '</ScheduleBody></Schedule>'), N2, K2)
ok(not any(K.touches(a, G1) for a in c) and any(K.touches(a, G1.replace('part/1', 'part/2')) for a in c), 'the right Part of a schedule: %s' % [(a['kind'], a['num'], a['parts']) for a in c])
rows, more = K.feed_entries('<leg:page>1</leg:page><leg:morePages>2</leg:morePages><entry><id>' + ID + 'uksi/2026/7</id><title>The X Regulations 2026</title><published>2026-12-14T10:00:00Z</published></entry>')
ok(rows == [('uksi/2026/7', 'The X Regulations 2026', '2026-12-14')] and more, 'the list of new laws')

# the whole check, with a made-up site and law site
src = open(os.path.join(HERE, 'ukwr-law-box-check.py'), encoding='utf-8').read()
def put(a, b):
    global src
    assert src.count(a) == 1, (src.count(a), a); src = src.replace(a, b)
put('if len(boxes) < 1000:', 'if len(boxes) < 1:'); put("if rep['boxes'] < 10000:", "if rep['boxes'] < 1:"); put("if P == 'live':", 'if False:')
put("# 10 Dec 2026: the Publication Log (see", "def get(url):\n    global requests\n    requests += 1; FETCHED.append(url); return FAKE(url)\n# 10 Dec 2026: the Publication Log (see")
src = src.replace("P, O, ST = sys.argv[1], sys.argv[2], sys.argv[3]", "P, O, ST = SITE, sys.argv[2], sys.argv[3]")
put("if sys.argv[1] == 'live' and FEED_MAX > 0:", 'if False:')
# 1 Jan 2027: the made-up laws are from 2026, so the test's clock stays on 16 Dec 2026 (the test broke when the year turned)
put('now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)', 'now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0); now = now.replace(year=2026, month=12, day=16)')
BOX = '<div class="q-box"><p class="q-label">The law says</p><blockquote class="q-text">%s</blockquote><p class="q-src"><a href="%s">%s</a></p></div>'
WORDS = 'where the disputed decision was made under regulation 23(1) of those Regulations'
def page(text, mark=''):
    return '<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation" xmlns:ukm="m"><ukm:Metadata>%s</ukm:Metadata><Body><P1><Pnumber>6</Pnumber><P1para><Text>%s</Text></P1para></P1></Body></Legislation>' % (mark, text)
FEED = '<feed><leg:page>1</leg:page><entry><id>' + ID + 'ssi/2026/276</id><title>The Police Amendment Regulations 2026</title><published>2026-09-30T10:00:00Z</published></entry></feed>'
def run(rule_page, guide_extra='', state=None, start='2026-11-26', boxwords=WORDS):
    d = tempfile.mkdtemp(); site = d + '/site'; st = d + '/st'; os.makedirs(site); os.makedirs(st + '/law-box-check'); os.makedirs(d + '/out')
    open(site + '/guide-police-officers-scotland.html', 'w').write('<h2>How do I appeal?</h2>' + BOX % (boxwords, U6, 'Test Tribunal (Procedure) Regulations 2025, rule 6') + guide_extra)
    if state: json.dump(state, open(st + '/law-box-check/state.json', 'w'))
    def fake(u):
        if u.endswith('/ssi/2026/276/made/data.xml'): return '200', law(SCHED, date=start, foot=FOOT)
        if '/ssi/2026/data.feed' in u: return '200', FEED
        if 'data.feed' in u: return '200', '<feed></feed>'
        if u.startswith(U6): return '200', rule_page
        return '404', ''
    f = []; old = sys.argv; sys.argv = ['x', 'live', d + '/out', st, '2000']; so = sys.stdout; sys.stdout = open(os.devnull, 'w')
    try: exec(compile(src, 'law-box-check', 'exec'), {'__name__': 'x', '__file__': os.path.join(HERE, 'ukwr-law-box-check.py'), 'SITE': site, 'FAKE': fake, 'FETCHED': f})
    finally: sys.stdout = so; sys.argv = old
    r = json.load(open(d + '/out/report.json')); s = json.load(open(d + '/out/state.json')); shutil.rmtree(d); return r, s, f
BASE = {'rounds': 2, 'pq_from': 0, 'open': {}}
r, s, f = run(page(WORDS), state=BASE)
ok([x_['kind'] for x_ in r['new']] == ['knock_on'] and r['result'] == 'findings', 'law site behind, guide silent: raised as new (%s)' % [x_['kind'] for x_ in r['new']])
ok(s['knock']['read'] == ['ssi/2026/276'] and s['knock']['queue'] == [] and any(k.startswith('knock_on|') for k in s['detail']), 'kept in state')
r2, s2, f2 = run(page(WORDS), state=s)
ok(not r2['new'] and r2['open'] == 1 and not any('/made/data.xml' in u for u in f2), 'the next night: still open, not new, the law not read again')
r, s, f = run(page(WORDS, '<ukm:UnappliedEffect RequiresApplied="true" AffectedProvisions="sch. rule 6" AffectingURI="' + ID + 'ssi/2026/276"/>'), state=BASE)
ok('knock_on' not in r['kinds'] and 'outstanding' in r['kinds'], 'on the law site\'s list of changes to come (as "rule 6"): raised as "outstanding"')
r, s, f = run(page(WORDS), guide_extra=BOX % ('In rule 6(3)(b) (notice of appeal), in head (i)', 'https://www.legislation.gov.uk/ssi/2026/276/schedule/1/paragraph/2/made', 'Police Amendment Regulations 2026'), state=BASE)
ok('knock_on' not in r['kinds'], 'the guide already quotes the new law')
r, s, f = run(page(WORDS), state=BASE, start='2999-01-01')
ok('knock_on' not in r['kinds'] and len(s['knock']['hits']) == 1, 'not started yet: kept for its day')
r, s, f = run(page('<Text>something else entirely is now said here</Text>'), state=BASE)
ok('not_in_law' in r['kinds'], 'changed words are still flagged')
L2 = page('<OrderedList><ListItem><Para><Text>in summary, the facts established</Text></Para></ListItem><ListItem><Para><Text>why that is so in the opinion of the chief constable</Text></Para></ListItem></OrderedList>')
r, s, f = run(L2, state=BASE, boxwords='"(a) in summary, the facts established" and "(b) why that is so in the opinion of the chief constable"')
ok('not_in_law' not in r['kinds'], 'joined quotes and list letters are not a mismatch')
r, s, f = run(page('where the decision was made under regulation 24(1) of those Regulations and not otherwise'), state=BASE, boxwords='where the decision was made under regulation 23(1) of those Regulations and not otherwise')
ok('not_in_law' in r['kinds'], 'a changed regulation number is flagged')
r, s, f = run(page('as mentioned in paragraph (5) the employer must give notice to the worker'), state=BASE, boxwords='as mentioned in paragraph (4) the employer must give notice to the worker')
ok('not_in_law' in r['kinds'], 'a changed paragraph reference is flagged')
r, s, f = run(page(WORDS, '<ukm:UnappliedEffect RequiresApplied="true" Type="words substituted" AffectedProvisions="para. 6 sch. " AffectingURI="' + ID + 'ssi/2026/999"><ukm:InForceDates><ukm:InForce Date="2027-01-01" Prospective="false"/></ukm:InForceDates></ukm:UnappliedEffect>'), state=BASE)
d_ = [x_['detail'] for x_ in r['found_tonight'] if x_['kind'] == 'outstanding']
ok(d_ and d_[0]['starts'] == ['2027-01-01'] and d_[0]['named'] is False, 'a change to come says when it starts and whether the guide names the law: %s' % d_)
print('knock-on test: %d passed, %d failed' % tuple(n)); sys.exit(1 if n[1] else 0)
