#!/usr/bin/env python3
"""UKWR page watch v4 (30 Nov 2026: compares whole boxes; v3 28 Nov, v1 27 Nov 2026). Spots any change on the official pages the guides quote.
Usage: ukwr-page-watch.py PAGES_DIR|live OUT_DIR [PREVIOUS_FINGERPRINTS.json.gz] [--list]
Reads guide-*.html ("live" = download the guides named in the live sitemap first) and collects every source link on a
quote box (q-src lines), except legislation.gov.uk (the weekly law watch reads the laws). For each official page it saves
a fingerprint: a short hash of every paragraph of the page's main text (GOV.UK: the content API text and its
public_updated_at date). Compared with the previous fingerprints it lists, per page: paragraphs added (with their text),
paragraphs removed (count), and which of our quote boxes are no longer on the page, word for word.
v4 (30 Nov 2026): a box is checked whole, every piece (list items, lines, parts either side of "..." or of our own " and "
joins), not only its longest piece's first 60 letters (v3 named 3 of the 8 changed boxes on the housing protocol, 30 Nov).
A box whose words are all still there is also named when a new paragraph on the page holds its words plus more (6.4 on
30 Nov: "proceedings." became "proceedings (but also see paragraph 1.6).").
5 Dec 2026 (phone-first plan part 9): the official pages our help entries link to (helplines.html and each guide's "Where to get
help" section) are watched as well, with no boxes: a change or a gone page is listed under help_changed / help_gone in the
report for the monthly help line check to read. Never an alert, never a wake.
Footnote numbers and list letters between words are allowed, as in the quote check. A piece only counts as gone if it was on
the page at the last run, so a piece that never matched here (the quote check owns those) cannot raise a false alert.
Writes OUT_DIR/fingerprints.json.gz (keep it for next week) and OUT_DIR/report.json. Prints counts only.
--list: only collect and print the source pages (no fetching)."""
import re,sys,os,glob,html,json,gzip,hashlib,subprocess,time,unicodedata,concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules
args=[a for a in sys.argv[1:] if not a.startswith('--')]; LIST='--list' in sys.argv
P,O=args[0],args[1]; PREV=args[2] if len(args)>2 else None
os.makedirs(O,exist_ok=True)
UA='UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
SKIP=('legislation.gov.uk',)
def norm(s):
    s=unicodedata.normalize('NFKC',html.unescape(s)).replace(chr(173),'')
    return re.sub(r'[^a-z0-9£%]+','',s.lower())
def strip(h):
    h=re.sub(r'(?is)<(script|style|noscript|svg|nav|header|footer|form|button|select|iframe)\b[^>]*>.*?</\1>',' ',h)
    h=re.sub(r'(?is)<!--.*?-->',' ',h)
    h=re.sub(r'(?i)</?(p|li|h[1-6]|tr|td|th|dd|dt|div|section|article|blockquote|br|table|ul|ol)\b[^>]*>','\n',h)
    return re.sub(r'(?s)<[^>]+>',' ',h)
def paras(text):
    out=[]
    for l in text.split('\n'):
        l=' '.join(html.unescape(l).split())
        n=norm(l)
        if len(n)<25: continue
        if re.search(r'(?i)cookie|javascript|skip to (main )?content|share this page|print this page|is this page useful',l): continue
        out.append(l)
    return out
def get(url):
    code='000'; body=''
    if not polite.allowed(url):   # 9 Dec 2026: the site's robots.txt says no: listed as unread
        hb=polite.home_copy(url) if polite.closed(url) else None   # 10 Dec 2026: robots.txt unreadable from GitHub only (read again at home)
        return ('200',hb) if hb is not None else ('robots',b'')
    for a in range(3):
        with polite.slot(url): r=subprocess.run(['curl','-sL','--compressed','-m','60','-A',UA,'-H','Accept-Language: en-GB,en','-w','\n%{http_code}',url],capture_output=True)
        b=r.stdout; i=b.rfind(b'\n'); code=b[i+1:].decode(errors='ignore').strip(); body=b[:i]
        if r.returncode!=0 and code=='200': code='000'   # v3: a cut-off download (timeout) is not a read page
        if code in('200','202','403','404','410'): break
        time.sleep(4*(a+1))
    if code in('202','403','000'):   # 10 Dec 2026: GitHub was turned away; use the copy read from the owner's home connection if it is fresh
        hb=polite.home_copy(url)
        if hb is not None: code,body='200',hb
    return code,body
def pieces(bqh):
    """v4: the box's pieces, split exactly as the quote check splits them: (norm, readable) pairs of 20+ letters."""
    raw=re.sub(r'(?is)<summary\b[^>]*>.*?</summary>',' ',html.unescape(bqh))
    raw=re.sub(r'(?i)(?:["\u201d]|</(?:ul|ol|table|p|div)>)\s*and\s*(?:["\u201c]|(?=<(?:ul|ol|table|p|div)\b))|</?(?:li|p|ul|ol|table|div|h[1-6]|dt|dd|t[dhr]|thead|tbody|caption|details)\b[^>]*>|<br\s*/?>','\x00',raw)
    rp=[' '.join(x.split()) for x in re.split(r'\x00|\.\.\.|\u2026',re.sub(r'(?s)<[^>]+>',' ',raw))]
    return [(norm(x),x) for x in rp if len(norm(x))>=20]
# near(), MARK, FOOTNUM and nofoot() copied word for word from ukwr-guidance-quote-check.py (v4, 1 Dec 2026), so both checks agree
MARK=re.compile(r'(?:footnote)?\d{1,3}|[a-z]|[ivx]{1,4}')
FOOTNUM=re.compile(r'\d{1,3}')
def near(f,t,pdf):
    """The words are all there in order; the page only has footnote numbers or list letters between them
    (or, in a PDF, short page headers and footers).
    v4 (1 Dec 2026, owner: footnotes and page breaks should not count): a footnote number stuck straight after a word is
    skipped even when the next one comes soon after ('Regulations95 and must96 be'); never after a digit, so 5 and 56
    still differ. A footnote number inside the first words ('An attendance contract11 is') is found from a shorter start."""
    G=600 if pdf else 12   # 29 Nov 2026 (owner W24): was 3,000, which let sentences a page apart count as one quote
    def longest(r,lo_i,hi_i):
        lo,hi=0,len(r)
        while lo<hi:
            mid=(lo+hi+1)//2
            if t.find(r[:mid],lo_i,(hi_i+mid) if hi_i is not None else len(t))>=0: lo=mid
            else: hi=mid-1
        return lo
    p=longest(f,0,None)
    if p<(8 if pdf else 15): return False
    def tryat(i,a):
        cur=i+a; rest=f[a:]; breaks=0
        while rest:
            n=0; m=min(len(rest),len(t)-cur)          # first carry straight on from where we are
            while n<m and rest[n]==t[cur+n]: n+=1
            cur+=n; rest=rest[n:]
            if not rest: break
            fn_=FOOTNUM.match(t,cur)                  # a footnote number stuck to the word before it
            if fn_ and cur>0 and t[cur-1].isalpha() and not rest[0].isdigit():
                e=fn_.end(); q=0; L=min(len(rest),len(t)-e)
                while q<L and rest[q]==t[e+q]: q+=1
                if q>=min(6,len(rest)):
                    cur=e; breaks+=1
                    if breaks>3+len(f)//60: return False
                    continue
            k=longest(rest,cur,cur+G)                 # then allow one short gap
            if k<min(15,len(rest)): return False
            j=t.find(rest[:k],cur,cur+G+k); gap=t[cur:j]
            if not gap or (not pdf and not MARK.fullmatch(gap)): return False
            cur=j+k; rest=rest[k:]; breaks+=1
            if breaks>3+len(f)//60: return False
        return True
    for a,cap in ((min(p,25),30),(min(10,p),1000)):   # v4: then a shorter start, for a footnote number in the first words
        i=t.find(f[:a]); tries=0
        while i>=0 and tries<cap:
            tries+=1
            if tryat(i,a): return True
            i=t.find(f[:a],i+1)
    return False
def nofoot(t):
    """v4 (1 Dec 2026): the same PDF text without the footnotes at the bottom of each page (from the first line in the lower
    part of a page that starts with a footnote number, to the end of that page), so a sentence split by a page break joins
    up. Only ever ADDED as an extra copy: it can help a box be found, never stop one being found."""
    out=[]
    for pg in t.split('\f'):
        ls=pg.split('\n'); cut=len(ls)
        for i in range(int(len(ls)*0.4),len(ls)):
            if re.match(r'\s*\d{1,3}\s+[A-Za-z(\u201c"\u2018\']',ls[i]) or (re.fullmatch(r'\s*\d{1,3}\s*',ls[i]) and i+1<len(ls) and re.match(r'\s*[A-Z(\u201c"\u2018\']',ls[i+1])): cut=i; break   # '54 Text' or '54' then 'Text'
        out.append('\n'.join(ls[:cut]))
    return '\f'.join(out)
def hp(x): return hashlib.sha1(x.encode()).hexdigest()[:10]
def found(x,t,pdf): return x in t or near(x,t,pdf)
# 1. the guides
if P=='live':
    P=O+'/pages'; os.makedirs(P,exist_ok=True)
    code,sm=get('https://ukworkrights.co.uk/sitemap.xml'); sm=sm.decode('utf-8','ignore')
    gl=sorted(set(re.findall(r'<loc>\s*(https://ukworkrights\.co\.uk/(?:guide|letter)-[^<\s]+)',sm)))
    gl.append('https://ukworkrights.co.uk/helplines.html')   # 5 Dec 2026: the help line pages are watched too (help pages, no boxes)
    def dl(u):
        fn=P+'/'+u.rsplit('/',1)[1]; fn=fn if fn.endswith('.html') else fn+'.html'
        for a in range(3):
            subprocess.run(['curl','-sL','-m','60','-A',UA,'-o',fn,u if u.endswith('.html') else u+'.html'])
            if os.path.exists(fn) and os.path.getsize(fn)>5000: return 1
            time.sleep(3)
        return 0
    with cf.ThreadPoolExecutor(8) as ex: got=sum(ex.map(dl,gl))
    print('guides in sitemap',len(gl),'downloaded',got)
    if got<len(gl)*0.95: print('STOP: could not download the guides'); sys.exit(1)
# 2. the source pages and our boxes on each
src={}
for f in sorted(glob.glob(P+'/guide-*.html')+glob.glob(P+'/letter-*.html')):
    s=open(f,encoding='utf-8').read(); g=os.path.basename(f)
    for m in re.finditer(r'<div class="q-box[^"]*"[^>]*>(.*?)<p class="q-src(?! q-commence)[^"]*">(.*?)</p>',s,re.S):
        urls=re.findall(r'href="(https?://[^"]+)"',m.group(2))
        if not urls or any(k in urls[0] for k in SKIP): continue
        u=html.unescape(urls[0]).split('#')[0]
        bq=re.search(r'<blockquote class="q-text[^"]*">(.*?)</blockquote>',m.group(1),re.S)   # 3 Dec 2026: long boxes (class "q-text q-long", behind "Show the full text") too; they were skipped
        if not bq: continue
        first=' '.join(html.unescape(strip(bq.group(1))).split()[:12])
        src.setdefault(u,[]).append([g,first,pieces(bq.group(1))])   # v4: every piece of the box, as the quote check splits it
print('source pages',len(src),'quote boxes',sum(len(v) for v in src.values()),'guides',len({b[0] for v in src.values() for b in v}))
# 2b. 5 Dec 2026 (phone-first plan part 9; the monthly help line check reads page watch first): the official pages our help
# entries link to are watched as well, with no boxes to check: helplines.html's outside links, and on each guide the links in
# the "Where to get help" section (p.q-note and the ukwr-ways blocks). A change on one of these is never an alert and never
# wakes a Claude task: it is listed under help_changed in the report, and the monthly help line check reads that.
helpsrc={}
def addhelp(u,g):
    u=html.unescape(u).split('#')[0]
    if u.startswith('https://ukworkrights.co.uk') or any(k in u for k in SKIP) or u in src: return
    helpsrc.setdefault(u,set()).add(g)
hl=P+'/helplines.html'
if os.path.exists(hl):
    for u in re.findall(r'href="(https?://[^"]+)"',open(hl,encoding='utf-8').read()): addhelp(u,'helplines.html')
for f in sorted(glob.glob(P+'/guide-*.html')):
    s=open(f,encoding='utf-8').read(); g=os.path.basename(f)
    m=re.search(r'id="where-to-get-help".*?(?=<h2\b|<footer\b|$)',s,re.S)
    if not m: continue
    for u in re.findall(r'href="(https?://[^"]+)"',m.group(0)): addhelp(u,g)
helpsrc={u:sorted(v) for u,v in helpsrc.items()}
for u in helpsrc: src.setdefault(u,[])
print('help pages',len(helpsrc),'(watched, no boxes)')
if LIST: sys.exit(0)
# 3. fingerprints
def fp(u):
    try:
        upd=''; text=''
        m=re.match(r'https?://(?:www\.)?gov\.uk(/[^?]*)',u)
        if m and not m.group(1).startswith(('/api/','/government/uploads')) and not u.lower().endswith('.pdf'):
            code,j=get('https://www.gov.uk/api/content'+m.group(1).rstrip('/'))
            if code=='200':
                d=json.loads(j); upd=d.get('public_updated_at','') or ''
                parts=[]
                def walk(x):
                    if isinstance(x,dict):
                        for k,v in x.items():
                            if isinstance(v,str):
                                if k in('body','title','description','summary','content','govspeak','introduction','more_information') or '<' in v: parts.append(v)
                            else: walk(v)
                    elif isinstance(x,list):
                        for v in x: walk(v)
                parts.append(d.get('title','')); parts.append(d.get('description') or ''); walk(d.get('details',{}))
                text=strip('\n'.join(parts))
        if not text:
            code,b=get(u)
            if code!='200': return u,{'status':code}
            if u.lower().endswith('.pdf') or b[:5]==b'%PDF-':
                # v3 (28 Nov 2026): the PDF goes in through stdin. v2 wrote every PDF to one shared t.pdf from 6 threads at
                # once, so a page could be read as another page's PDF (47 false 'box gone' alerts on 28 Nov). No -layout:
                # columns came out interleaved and boxes could not be found.
                text=subprocess.run(['pdftotext','-','-'],input=b,capture_output=True).stdout.decode('utf-8','ignore')
            elif u.lower().split('?')[0].endswith('.docx') and b[:2]==b'PK':
                # 5 Dec 2026 (owner's card #229): a box can quote an official Word download (Acas templates). Read its words,
                # one line per paragraph, as the quote check and the library already do. The download watch watches the file too.
                import zipfile,io
                try: text=strip(re.sub(r'</w:p>','\n',zipfile.ZipFile(io.BytesIO(b)).read('word/document.xml').decode('utf-8','ignore')))
                except Exception: text=''
            else: text=strip(b.decode('utf-8','ignore'))
        ps=paras(text)
        if len(ps)<3: return u,{'status':'empty'}
        return u,{'status':'200','updated':upd,'txt':norm(text+'\n'+(nofoot(text) if u.lower().endswith('.pdf') or '\f' in text else '')),'paras':{hashlib.sha1(norm(p).encode()).hexdigest()[:10]:p[:600] for p in ps},'full':{hashlib.sha1(norm(p).encode()).hexdigest()[:10]:norm(p) for p in ps}}
    except Exception as e: return u,{'status':'error'}
urls=sorted(src)
with cf.ThreadPoolExecutor(6) as ex: now=dict(ex.map(fp,polite.spread(urls)))   # 9 Dec 2026: sites mixed, one page at a time per site
# v2 (28 Nov 2026): pages a site asked us to slow down on (429), or that timed out, get a second try one at a time with a
# pause, as the quote check already does (nidirect answered 300 pages with 429 on the first GitHub run). Robot checks (202,
# 403) are never retried: they stay unread.
slow=[u for u in urls if now[u]['status'] in ('429','000','503','error')]
for u in slow:
    time.sleep(3); now[u]=fp(u)[1]
if slow: print('second try one at a time',len(slow),'read now',sum(1 for u in slow if now[u]['status']=='200'))
old={}
if PREV and os.path.exists(PREV): old=json.load(gzip.open(PREV,'rt',encoding='utf-8'))
# v4: which box pieces are on each page today (saved, so the next run only reports pieces that were here and went)
okn={}
for u,v in now.items():
    if v['status']!='200': continue
    pdf=u.lower().endswith('.pdf')
    okn[u]={hp(x) for b in src[u] for x,_ in b[2] if found(x,v['txt'],pdf)}
store={u:{'status':v['status'],'updated':v.get('updated',''),'h':sorted(v.get('paras',{})),'ok':sorted(okn.get(u,())),'v':4} for u,v in now.items()}
# keep last week's fingerprint for a page that could not be read this time, so a later run still compares
for u,v in old.items():
    if u in store and store[u]['status']!='200' and v.get('status')=='200': store[u]=dict(v,kept=True)
json.dump(store,gzip.open(O+'/fingerprints.json.gz','wt',encoding='utf-8'))
changed=[];gone=[];unread=[];new_pages=[];help_changed=[];help_gone=[]
for u in urls:
    v=now[u]; o=old.get(u)
    if u in helpsrc:   # 5 Dec 2026: a help page: changed or gone is recorded for the help line check, never an alert
        if v['status'] in('404','410'): help_gone.append({'url':u,'status':v['status'],'guides':helpsrc[u]}); continue
        if v['status']!='200' or not o or o.get('status')!='200' or o.get('v') not in(3,4): continue
        if set(o['h'])!=set(v['paras']): help_changed.append({'url':u,'updated':v['updated'],'added_count':sum(1 for h in v['paras'] if h not in set(o['h'])),'removed_count':len(set(o['h'])-set(v['paras'])),'guides':helpsrc[u]})
        continue
    if v['status'] in('404','410'): gone.append({'url':u,'status':v['status'],'boxes':src[u]}); continue
    if v['status']!='200': unread.append({'url':u,'status':v['status'],'boxes':len(src[u])}); continue
    if not o or o.get('status')!='200': new_pages.append(u); continue
    if o.get('v') not in(3,4): continue   # saved by a script before v3 (other PDF reading); this run is its new baseline
    oh=set(o['h']); nh=set(v['paras'])
    if oh==nh: continue
    added=[v['paras'][h] for h in v['paras'] if h not in oh]; removed=len(oh-nh)
    pagetxt=v['txt']   # v3: the whole page (v2 joined paragraphs cut to 600 characters)
    addn=[v['full'][h] for h in v['full'] if h not in oh]
    was=set(o['ok']) if 'ok' in o else None   # v4 store: pieces on the page last run; v3 store: not known
    lost=[]
    for g,first,ps in src[u]:
        if was is None:   # first run after v4: the v3 rule for one day (pieces this page reads can't match on one GOV.UK page)
            key=max((x for x,_ in ps),key=len,default='')[:120]; miss=[r for x,r in ps if x.startswith(key)] if key and key[:60] not in pagetxt else []
        else: miss=[r for x,r in ps if hp(x) not in okn[u] and hp(x) in was]
        if miss: lost.append([g,first,len(miss),len(ps),miss[0][:200]])   # guide, box start, pieces gone, of, first piece gone
        else:   # v4: every word still there, but the paragraph holding it has new words (the box may no longer be the whole passage)
            grown=[r for x,r in ps if any(x in f and len(f)>len(x) for f in addn)]
            if grown: lost.append([g,first,0,len(ps),'still on the page, but its paragraph has new words: '+grown[0][:160]])
    changed.append({'url':u,'updated':v['updated'],'updated_before':o.get('updated',''),'added':added[:40],'added_count':len(added),'removed_count':removed,'boxes_no_longer_on_page':lost,'guides':sorted({b[0] for b in src[u]})})
rep={'baseline':not old,'pages':len(urls)-len(helpsrc),'read':sum(1 for u,v in now.items() if v['status']=='200' and u not in helpsrc),'changed':changed,'gone':gone,'unread':[x for x in unread if x['url'] not in helpsrc],'new_pages':[u for u in new_pages if u not in helpsrc],
     'help_pages':len(helpsrc),'help_read':sum(1 for u in helpsrc if now[u]['status']=='200'),'help_changed':help_changed,'help_gone':help_gone}   # 5 Dec 2026: help pages reported apart
# 10 Dec 2026 (single source plan step 4): the check says what it found. Its notice block (the issue's words and what the
# findings mark is made from, moved here from ukwr-notify.py, same words) goes into report.json; the reporter only posts
# it (tools/ukwr_notice.py). Numbers in {braces} are filled from the status row when the issue is written (after carried findings and the waiting list are sorted).
import ukwr_notice


def notice_for(job, rep):
    return ukwr_notice.make('{changed} official pages changed, {gone} gone',
        ['{read} pages read of {pages}.',
         '{changed} changed ({with_lost_boxes} where one of our boxes is no longer on the page), {gone} gone, {unread} could not be read.',
         'This only opens when one of our quoted boxes is no longer on its page, or a page has gone.'],
        mark={'all': ['changed?boxes_no_longer_on_page', 'gone']},
        summary={'from': 'changed?boxes_no_longer_on_page', 'pick': {'page': 'url', 'boxes_gone': 'boxes_no_longer_on_page:3', 'new_lines': 'added:5'}, 'limit': 10})


ukwr_notice.attach(rep, 'page-watch', notice_for)
json.dump(rep,open(O+'/report.json','w'),ensure_ascii=False,indent=1)
print('pages',len(urls),'read',rep['read'],'baseline' if not old else 'compared','changed',len(changed),'with lost boxes',sum(1 for c in changed if c['boxes_no_longer_on_page']),'gone',len(gone),'unread',len(unread),'new',len(new_pages))
