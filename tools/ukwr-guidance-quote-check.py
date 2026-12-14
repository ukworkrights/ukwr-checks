#!/usr/bin/env python3
"""UKWR guidance quote check v6 (14 Dec 2026: the link label "(external link opens in a new window / tab)" never counts); v5 (7 Dec 2026: footnote marks and "Show this section" labels never count); v4 (1 Dec 2026: footnote numbers and footnotes at page breaks never count; v3 29 Nov: honest checker name, where the words were found). Usage: ukwr-guidance-quote-check.py PAGES_DIR|live OUT_DIR [max_urls]
Reads guide-*.html in PAGES_DIR ("live" = download the guides named in the live sitemap first). Checks every quote box
whose source is NOT covered by the law watch against today's official page: every piece of the box (list items, lines,
parts either side of "..." or of our own " and " joins) must be on the page, word for word, with spacing, case and
punctuation ignored. Footnote numbers and list letters between words are allowed; in PDFs so are page headers, footers
and footnotes. A page that fails gets a second look at its attachments (GOV.UK) or its other pages (gov.scot).
Writes OUT_DIR/report.json {boxes, urls, checked, ok, changed:[...], gone:[...], unread:[...]}. Prints counts only.
Re-running is cheap: fetched pages are kept in OUT_DIR/cache."""
import re,sys,os,glob,html,json,subprocess,hashlib,unicodedata,time,collections,concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules
P,O=sys.argv[1],sys.argv[2]; MAXU=int(sys.argv[3]) if len(sys.argv)>3 else 10**9
os.makedirs(O+'/cache',exist_ok=True)
UA='UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
SKIP=('legislation.gov.uk','caa.co.uk','niassembly.gov.uk')  # covered by the weekly law watch
KNOWN=set()  # boxes checked by hand and fine: (guide file name, first 40 letters of the piece after norm())
if P=='live':
    P=O+'/pages'; os.makedirs(P,exist_ok=True)
    sm=subprocess.run(['curl','-sL','-m','60','-A',UA,'https://ukworkrights.co.uk/sitemap.xml'],capture_output=True).stdout.decode('utf-8',errors='ignore')
    gl=sorted(set(re.findall(r'<loc>\s*(https://ukworkrights\.co\.uk/(?:guide|letter)-[^<\s]+)',sm)))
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
# v5 (7 Dec 2026, owner's yes): page furniture never counts, on the page or in a box: GOV.UK footnote marks ("[footnote 1]",
# which sat inside the first 15 letters of the right to work checklist box) and accordion button labels ("Show this section",
# which mygov.scot puts inside step headings, bankruptcy and DAS pages). The footnote's own words still count.
# v6 (14 Dec 2026, owner's yes "fix it all"): the link label "(external link opens in a new window / tab)" that hseni.gov.uk
# and other Northern Ireland sites now print inside link text never counts either (quote check 12 and 13 Dec 2026, ukwr-checks
# #132 and #134: one HSENI box flagged two days running with every word still on the page).
FURNITURE=re.compile(r'\[footnote \d{1,3}\]|\b(?:show|hide) (?:this|all) sections?\b|\(\s*external link opens in a new window\s*/\s*tab\s*\)',re.I)
def norm(s):
    s=html.unescape(s); s=unicodedata.normalize('NFKC',s)
    s=FURNITURE.sub(' ',s)
    s=s.replace(chr(173),'')
    return re.sub(r'[^a-z0-9£%]+','',s.lower())   # letters, digits, the pound sign and % only: spacing and punctuation never matter
def strip(h):
    h=re.sub(r'(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>',' ',h); return re.sub(r'(?s)<[^>]+>',' ',h)
def get(url,binary=False):
    code='000'; body=b''
    if not polite.allowed(url):   # 9 Dec 2026: the site's robots.txt says no: listed as unread
        hb=polite.home_copy(url) if polite.closed(url) else None   # 10 Dec 2026: robots.txt unreadable from GitHub only (read again at home)
        if hb is not None: return '200',(hb if binary else hb.decode('utf-8',errors='ignore'))
        return 'robots',(b'' if binary else '')
    for a in range(3):
        with polite.slot(url): r=subprocess.run(['curl','-sL','--compressed','-m','60','-A',UA,'-H','Accept-Language: en-GB,en','-w','\n%{http_code}',url],capture_output=True)
        b=r.stdout; i=b.rfind(b'\n'); code=b[i+1:].decode(errors='ignore').strip(); body=b[:i]
        if code in('200','202','404','410','403'): break   # 202 = a bot check page: do not hammer it
        time.sleep(4*(a+1))
    if code in('202','403','000'):   # 10 Dec 2026: GitHub was turned away; use the copy read from the owner's home connection if it is fresh
        hb=polite.home_copy(url)
        if hb is not None: code,body='200',hb
    return code,(body if binary else body.decode('utf-8',errors='ignore'))
def pdftext(fn):
    out=[]
    for mode in ([],['-raw'],['-layout']):
        t=subprocess.run(['pdftotext']+mode+[fn,'-'],capture_output=True).stdout.decode('utf-8',errors='ignore')
        out.append(t)
        # a copy without running headers/footers and page numbers (lines that repeat on 3+ pages)
        pages=t.split('\f'); c=collections.Counter()
        for p in pages:
            for l in set(x.strip() for x in p.split('\n')): c[l]+=1
        out.append('\n'.join(l for p in pages for l in p.split('\n') if not (c[l.strip()]>=3 or re.fullmatch(r'\s*(page\s*)?\d+(\s*of\s*\d+)?\s*',l,re.I))))
        out.append(nofoot(t))   # v4 (1 Dec 2026): without the footnotes at the bottom of each page
    return '\n'.join(out)
def fetch(u):
    fn=O+'/cache/'+hashlib.md5(u.encode()).hexdigest()
    if os.path.exists(fn): return open(fn,encoding='utf-8',errors='ignore').read()
    txt=''; base=u.split('#')[0]; why=''
    try:
        m=re.match(r'https?://(?:www\.)?gov\.uk(/[^?]*)',base)
        if m and not m.group(1).startswith(('/api/','/government/uploads')) and not base.lower().endswith('.pdf'):
            code,j=get('https://www.gov.uk/api/content'+m.group(1).rstrip('/'))
            if code=='200':
                try:
                    d=json.loads(j); parts=[]
                    def walk(x):
                        if isinstance(x,dict):
                            for k,v in x.items():
                                if isinstance(v,str):
                                    if k not in('base_path','api_path','api_url','web_url','url','href','content_id','schema_name','document_type','locale','public_updated_at','first_published_at','updated_at','analytics_identifier','content_type','filename','id','type'): parts.append(v)
                                else: walk(v)
                        elif isinstance(x,list):
                            for v in x: walk(v)
                    walk(d.get('details',{})); parts.append(d.get('title','')); parts.append(d.get('description') or '')
                    txt=strip(' '.join(parts))
                    open(fn+'.api','w',encoding='utf-8').write(txt)
                except Exception: txt=''
        if base.lower().endswith('.docx'):
            code,b=get(base,True)
            if code=='200' and b[:2]==b'PK':
                import zipfile,io
                x=zipfile.ZipFile(io.BytesIO(b)).read('word/document.xml').decode('utf-8',errors='ignore')
                txt=strip(re.sub(r'</w:p>','\n',x))
            else: why='__HTTP_'+code
        elif base.lower().endswith('.pdf'):
            code,b=get(base,True)
            if code=='200' and b[:5]==b'%PDF-':
                open(fn+'.pdf','wb').write(b); txt=pdftext(fn+'.pdf'); os.remove(fn+'.pdf')
                if len(norm(txt))<200: why='__PDF_NO_TEXT'
            else: why='__HTTP_'+code
        else:
            code,h=get(base)
            if code=='200':
                open(fn+'.shown','w',encoding='utf-8').write(strip(h)); txt=txt+' '+strip(h)
            elif not txt: why='__HTTP_'+code
    except Exception as e: why='__ERR'
    if why: txt=why
    if not why.startswith('__HTTP_000') and why!='__ERR': open(fn,'w',encoding='utf-8').write(txt)
    return txt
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
def extras(u):
    """Second look for a page whose box did not match: GOV.UK publication attachments, gov.scot publication pages."""
    fn=O+'/cache/'+hashlib.md5(u.encode()).hexdigest()+'.x'
    if os.path.exists(fn): return open(fn,encoding='utf-8',errors='ignore').read()
    base=u.split('#')[0]; out=[]; links=[]
    try:
        code,h=get(base)
        if code=='200':
            hs=re.findall(r'href="([^"#]+)',h)
            if re.match(r'https?://(www\.)?gov\.uk/',base):
                path=re.sub(r'https?://(www\.)?gov\.uk','',base).rstrip('/')
                for x in hs:
                    x=html.unescape(x)
                    if x.startswith(path+'/') and x.count('/')==path.count('/')+1: links.append('https://www.gov.uk'+x)
                    elif re.match(r'https://assets\.publishing\.service\.gov\.uk/.+\.pdf$',x,re.I): links.append(x)
            elif re.match(r'https?://(www\.)?gov\.scot/publications/',base):
                for x in hs:
                    if re.search(r'/publications/[^/]+/pages/[^/]+/?$',x): links.append(x if x.startswith('http') else 'https://www.gov.scot'+x)
            seen=[]
            for l in links:
                if l not in seen and l.split('#')[0]!=base: seen.append(l)
            for l in seen[:25]:
                t=fetch(l)
                if not t.startswith('__'): out.append(t)
    except Exception: pass
    t='\n'.join(out); open(fn,'w',encoding='utf-8').write(t); return t
boxes=[]
for f in sorted(glob.glob(P+'/guide-*.html')+glob.glob(P+'/letter-*.html')):
    s=open(f,encoding='utf-8').read(); g=os.path.basename(f)
    heads=[(m.start(),re.sub('<[^>]+>','',m.group(1))) for m in re.finditer(r'<h2[^>]*>(.*?)</h2>',s,re.S)]
    last=None
    for m in re.finditer(r'<div class="q-box[^"]*"[^>]*>(.*?)<p class="q-src(?! q-commence)[^"]*">(.*?)</p>',s,re.S):
        bq=re.search(r'<blockquote class="q-text[^"]*">(.*?)</blockquote>',m.group(1),re.S)   # 4 Dec 2026: long boxes (q-text q-long) read too; they were skipped
        if not bq: continue
        urls=re.findall(r'href="(https?://[^"]+)"',m.group(2))
        if not urls: urls=last or []
        else: last=urls
        if not urls or any(k in urls[0] for k in SKIP): continue
        raw=re.sub(r'(?is)<summary\b[^>]*>.*?</summary>',' ',html.unescape(bq.group(1)))
        raw=re.sub(r'(?i)(?:["”]|</(?:ul|ol|table|p|div)>)\s*and\s*(?:["“]|(?=<(?:ul|ol|table|p|div)\b))|</?(?:li|p|ul|ol|table|div|h[1-6]|dt|dd|t[dhr]|thead|tbody|caption|details)\b[^>]*>|<br\s*/?>','\x00',raw)
        rp=[' '.join(x.split()) for x in re.split(r'\x00|\.\.\.|…',strip(raw))]
        rp=[x for x in rp if len(norm(x))>=20]; frs=[norm(x) for x in rp]
        if not frs: continue
        h2=[t for p,t in heads if p<m.start()]
        boxes.append(dict(guide=g,heading=html.unescape(h2[-1]) if h2 else '',url=urls[0].split('#')[0],frs=frs,rp=rp,first=' '.join(html.unescape(strip(bq.group(1))).split()[:10])))
if os.environ.get('ONLY_URLS'):   # 28 Nov 2026: the hourly GOV.UK quick check checks only the pages GOV.UK says changed
    _only={l.strip() for l in open(os.environ['ONLY_URLS']) if l.strip()}; boxes=[b for b in boxes if b['url'] in _only]
ul=sorted({b['url'] for b in boxes})[:MAXU]; us=set(ul)
mixed=polite.spread(ul)   # 9 Dec 2026: sites mixed, one page at a time per site
with cf.ThreadPoolExecutor(6) as ex: txt=dict(zip(mixed,ex.map(fetch,mixed)))
for u in ul:   # 202/429 = the site asked us to slow down: one at a time, with a pause
    if txt[u][:10] in('__HTTP_202','__HTTP_429','__HTTP_503','__HTTP_000'):
        fn=O+'/cache/'+hashlib.md5(u.encode()).hexdigest()
        if os.path.exists(fn): os.remove(fn)
        time.sleep(3); txt[u]=fetch(u)
nt={u:norm(t) for u,t in txt.items()}
xt={}
def missing(b,t): return [r for x,r in zip(b['frs'],b['rp']) if x not in t and (b['guide'],x[:40]) not in KNOWN and not near(x,t,b['url'].lower().endswith('.pdf'))]
bad=sorted({b['url'] for b in boxes if b['url'] in us and not txt[b['url']].startswith('__') and len(nt[b['url']])>=200 and missing(b,nt[b['url']])})
with cf.ThreadPoolExecutor(4) as ex:
    for u,t in zip(bad,ex.map(extras,bad)): nt[u]=nt[u]+' '+norm(t); xt[u]=t
def now(piece,u):
    """The official page's words today at the point where our piece stops matching (readable text)."""
    raw=' '.join(html.unescape(txt[u]+' '+xt.get(u,'')).split()); idx=[]; nn=[]
    for i,ch in enumerate(raw):
        c=norm(ch)
        for k in c: nn.append(k); idx.append(i)
    t=''.join(nn); f=norm(piece); lo,hi=0,len(f)
    while lo<hi:
        mid=(lo+hi+1)//2
        if f[:mid] in t: lo=mid
        else: hi=mid-1
    if lo<15:
        for k in range(10,max(11,len(f)-25),10):      # try the middle of the piece
            j=t.find(f[k:k+25])
            if j>=0: return '(start not found) ...'+raw[max(0,idx[j]-80):idx[j]+220]
        return 'NOT ON THE PAGE'
    j=t.find(f[:lo])+lo
    return '...'+raw[idx[max(0,j-45)]:idx[min(len(idx)-1,j)]]+' >>> '+raw[idx[min(len(idx)-1,j)]:idx[min(len(idx)-1,j)]+220]
ok=0;changed=[];unread={}
for b in boxes:
    if b['url'] not in us: continue
    t=txt[b['url']]
    if t.startswith('__') or len(nt[b['url']])<200: unread.setdefault(b['url'],[t[:14],0])[1]+=1; continue
    miss=missing(b,nt[b['url']])
    if not miss: ok+=1
    else: changed.append(dict(guide=b['guide'],heading=b['heading'],first=b['first'],url=b['url'],missing=len(miss),of=len(b['frs']),ours=miss[0][:300],now=now(miss[0],b['url'])))
# v3 (29 Nov 2026): WHERE the words were found. A box that passed may have its words only in GOV.UK's hidden data (a questionnaire
# outcome, another part of a multi-part guide) or only in a child page or attachment, not on the linked page as a visitor sees it.
elsewhere=[]; child=[]
for b in boxes:
    u=b['url']
    if u not in us or txt[u].startswith('__') or len(nt[u])<200 or missing(b,nt[u]): continue      # only boxes that passed
    fn=O+'/cache/'+hashlib.md5(u.encode()).hexdigest(); pdf=u.lower().endswith('.pdf')
    own=norm(txt[u])                                                            # the address itself, without child pages
    out=[r for x,r in zip(b['frs'],b['rp']) if x not in own and not near(x,own,pdf)]
    if out: child.append(dict(guide=b['guide'],heading=b['heading'],url=u,ours=out[0][:300])); continue
    if os.path.exists(fn+'.shown'):
        shown=norm(open(fn+'.shown',encoding='utf-8',errors='ignore').read())
        out=[r for x,r in zip(b['frs'],b['rp']) if x not in shown and not near(x,shown,False)]
        if out: elsewhere.append(dict(guide=b['guide'],heading=b['heading'],url=u,ours=out[0][:300]))
gone=[dict(url=u,why=w.replace('__HTTP_','HTTP '),boxes=n,guides=sorted({b['guide'] for b in boxes if b['url']==u})) for u,(w,n) in unread.items() if w[-3:] in('404','410')]
unr=[dict(url=u,why=w.replace('__HTTP_','HTTP ').replace('__',''),boxes=n) for u,(w,n) in unread.items() if w[-3:] not in('404','410')]
rep=dict(boxes=len(boxes),urls=len(ul),checked=ok+len(changed),ok=ok,changed=changed,gone=gone,unread=unr,not_on_linked_page=elsewhere,only_in_child_page=child)
# 10 Dec 2026 (single source plan step 4): the check says what it found. Its notice block (the issue's words and what the
# findings mark is made from, moved here from ukwr-notify.py, same words) goes into report.json; the reporter only posts
# it (tools/ukwr_notice.py). Numbers in {braces} are filled from the status row when the issue is written (after the waiting list is sorted).
import ukwr_notice


def notice_for(job, rep):
    return ukwr_notice.make('{changed} boxes no longer match, {gone} sources gone',
        ['{checked} boxes checked, {ok} matched.',
         '{changed} boxes on {changed_pages} pages no longer match, {gone} source pages gone, {unread} pages could not be read ({unread_boxes} boxes).'],
        variants=[
            {'if': {'result': 'heads-up'}, 'title': 'some official sites have not been read for 14 days',
             'lines': ['{row:why}', 'Nothing changed on the site. These boxes are simply not being checked until the site lets the checker read it.']},
            {'if': {'zero': ['changed', 'gone'], 'nonzero': ['new_not_on_linked_page']}, 'title': '{new_not_on_linked_page} boxes whose words are not on the page they link',
             'lines': ['{new_not_on_linked_page} boxes newly found whose words are in GOV.UK data or a child page, not on the linked page as a visitor sees it. A link may need moving to the right part (a chat job, never automatic).']}],
        mark={'all': ['changed', 'gone', 'not_on_linked_page', 'only_in_child_page']},
        summary={'from': 'changed', 'pick': {'guide': 'guide', 'ours': 'ours', 'page_now': 'now'}, 'limit': 10})


ukwr_notice.attach(rep, 'quote-check', notice_for)
json.dump(rep,open(O+'/report.json','w'),ensure_ascii=False,indent=1)
print('boxes',len(boxes),'source pages',len(ul),'checked',rep['checked'],'ok',ok,'changed',len(changed),'on',len({c['url'] for c in changed}),'pages; source gone',len(gone),'pages',sum(g['boxes'] for g in gone),'boxes; unread',len(unr),'pages',sum(g['boxes'] for g in unr),'boxes; not on the linked page',len(elsewhere),'only in a child page or attachment',len(child))
