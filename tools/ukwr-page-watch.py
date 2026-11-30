#!/usr/bin/env python3
"""UKWR page watch v4 (30 Nov 2026; v2 28 Nov 2026; v1 27 Nov 2026). Spots any change on the official pages the guides quote.
Usage: ukwr-page-watch.py PAGES_DIR|live OUT_DIR [PREVIOUS_FINGERPRINTS.json.gz] [--list]
Reads guide-*.html ("live" = download the guides named in the live sitemap first) and collects every source link on a
quote box (q-src lines), except legislation.gov.uk (the weekly law watch reads the laws). For each official page it saves
a fingerprint: a short hash of every paragraph of the page's main text (GOV.UK: the content API text and its
public_updated_at date). Compared with the previous fingerprints it lists, per page: paragraphs added (with their text),
paragraphs removed (count), and which of our quote boxes are no longer on the page.
Writes OUT_DIR/fingerprints.json.gz (keep it for next week) and OUT_DIR/report.json. Prints counts only.
--list: only collect and print the source pages (no fetching).
--boxtest[=N]: test mode. Reads N source pages (default all) and reports every box not word for word on its page, changed or
not, in OUT_DIR/boxtest.json. Writes no fingerprints.
v4 (30 Nov 2026, owner: "Yes the whole boxes"): a box counts as no longer on the page when ANY part of it is missing, not only
its first 60 letters. v3 compared a 60-letter key from the start of the box, so on 30 Nov it named 3 of the 8 changed housing
conditions protocol boxes. Each box is split at its own lines (br, list items, paragraphs, table cells) and every part must be
on the page (letters and numbers only, so spacing, case and quote marks don't count). Long boxes (q-long) are read too: v3
skipped them."""
import re,sys,os,glob,html,json,gzip,hashlib,subprocess,time,unicodedata,concurrent.futures as cf
args=[a for a in sys.argv[1:] if not a.startswith('--')]; LIST='--list' in sys.argv
BT=next((a for a in sys.argv if a.startswith('--boxtest')),None); BTN=int(BT.split('=')[1]) if BT and '=' in BT else 0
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
    for a in range(3):
        r=subprocess.run(['curl','-sL','--compressed','-m','60','-A',UA,'-H','Accept-Language: en-GB,en','-w','\n%{http_code}',url],capture_output=True)
        b=r.stdout; i=b.rfind(b'\n'); code=b[i+1:].decode(errors='ignore').strip(); body=b[:i]
        if r.returncode!=0 and code=='200': code='000'   # v3: a cut-off download (timeout) is not a read page
        if code in('200','202','403','404','410'): break
        time.sleep(4*(a+1))
    return code,body
# 1. the guides
if P=='live':
    P=O+'/pages'; os.makedirs(P,exist_ok=True)
    code,sm=get('https://ukworkrights.co.uk/sitemap.xml'); sm=sm.decode('utf-8','ignore')
    gl=sorted(set(re.findall(r'<loc>\s*(https://ukworkrights\.co\.uk/guide-[^<\s]+)',sm)))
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
def box_parts(h):
    """v4: the box's own lines, each as letters and numbers only."""
    h=re.sub(r'(?is)<span class="q-rep">.*?</span>',' ',h)
    # our joining word between two quoted pieces ("X" and "Y") is not official text: split there
    h=re.sub(r'(?is)(["\u201d])((?:\s|</?[a-z][^>]*>)*)\band\b((?:\s|<[^>]+>)*)(["\u201c])',r'\1\2\n\3\4',h)
    out=[]
    for l in strip(h).split('\n'):
        for x in re.split(r'\.\.\.|\u2026',l):   # a "..." of the official text itself splits too (ours were removed in v796)
            n=norm(x)
            if len(n)>=4: out.append(n)   # 1-3 letters alone ("(a)", a lone number) would be on any page: not checked
    return out
def box_text(text,is_pdf):
    """v4: the page text boxes are looked for in (the paragraph fingerprints are not changed by this). A PDF loses its
    running headers and footers (any line seen 3 or more times), which pdftotext puts in the middle
    of a sentence at a page break (page numbers there count as footnote marks, see tolerant). Accordion buttons ("Show this section") are taken out."""
    if is_pdf:
        ls=[' '.join(l.split()) for l in text.split('\n')]
        cnt={}
        for l in ls:
            if l: cnt[l]=cnt.get(l,0)+1
        text='\n'.join(l for l in ls if l and cnt[l]<3)
    t=norm(text)
    for w in ('showthissection','hidethissection','showallsections','hideallsections'): t=t.replace(w,'')
    return t
def tolerant(x,pagetxt):
    """v4: a part is also found when the page only adds footnote marks: 1 or 2 digits straight after a letter
    ("sooner10", "nuisance2"). Digits after a digit are never skipped, so a changed figure (2 years -> 24 years) is caught."""
    if len(x)>3000: return False
    pat=''.join(re.escape(ch)+('(?:\\d{1,2})?' if ch.isalpha() else '') for ch in x)
    try: return re.search(pat,pagetxt) is not None
    except re.error: return False
def missing(parts,pagetxt):
    """v4: the first part of a box that is not on the page (None = the whole box is there)."""
    for x in parts:
        if x not in pagetxt and not tolerant(x,pagetxt): return x
    return None
src={}
for f in sorted(glob.glob(P+'/guide-*.html')):
    s=open(f,encoding='utf-8').read(); g=os.path.basename(f)
    for m in re.finditer(r'<div class="q-box[^"]*">(.*?)<p class="q-src(?! q-commence)[^"]*">(.*?)</p>',s,re.S):
        urls=re.findall(r'href="(https?://[^"]+)"',m.group(2))
        if not urls or any(k in urls[0] for k in SKIP): continue
        u=html.unescape(urls[0]).split('#')[0]
        bq=re.search(r'<blockquote class="q-text[^"]*">(.*?)</blockquote>',m.group(1),re.S)   # v4: q-long boxes too
        if not bq: continue
        first=' '.join(html.unescape(strip(bq.group(1))).split()[:12])
        src.setdefault(u,[]).append([g,first,box_parts(bq.group(1))])   # v4: every part of the box, not a 60-letter key
print('source pages',len(src),'quote boxes',sum(len(v) for v in src.values()),'guides',len({b[0] for v in src.values() for b in v}))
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
        is_pdf=False
        if not text:
            code,b=get(u)
            if code!='200': return u,{'status':code}
            if u.lower().endswith('.pdf') or b[:5]==b'%PDF-':
                is_pdf=True
                # v3 (28 Nov 2026): the PDF goes in through stdin. v2 wrote every PDF to one shared t.pdf from 6 threads at
                # once, so a page could be read as another page's PDF (47 false 'box gone' alerts on 28 Nov). No -layout:
                # columns came out interleaved and boxes could not be found.
                text=subprocess.run(['pdftotext','-','-'],input=b,capture_output=True).stdout.decode('utf-8','ignore')
            else: text=strip(b.decode('utf-8','ignore'))
        ps=paras(text)
        if len(ps)<3: return u,{'status':'empty'}
        return u,{'status':'200','updated':upd,'txt':box_text(text,is_pdf),'paras':{hashlib.sha1(norm(p).encode()).hexdigest()[:10]:p[:600] for p in ps}}
    except Exception as e: return u,{'status':'error'}
urls=sorted(src)
if BT:
    import random; random.seed(30); urls=random.sample(urls,BTN) if BTN and BTN<len(urls) else urls
with cf.ThreadPoolExecutor(6) as ex: now=dict(ex.map(fp,urls))
if BT:
    res=[]; nb=0; nr=0
    for u in urls:
        v=now[u]
        if v['status']!='200': continue
        nr+=1
        for g,first,parts in src[u]:
            nb+=1; mx=missing(parts,v['txt'])
            if mx: res.append({'url':u,'guide':g,'first':first,'missing':mx[:120]})
    json.dump({'pages':len(urls),'read':nr,'boxes':nb,'not_on_page':res},open(O+'/boxtest.json','w'),ensure_ascii=False,indent=1)
    print('boxtest pages',len(urls),'read',nr,'boxes',nb,'not word for word',len(res),'on pages',len({r['url'] for r in res})); sys.exit(0)
# v2 (28 Nov 2026): pages a site asked us to slow down on (429), or that timed out, get a second try one at a time with a
# pause, as the quote check already does (nidirect answered 300 pages with 429 on the first GitHub run). Robot checks (202,
# 403) are never retried: they stay unread.
slow=[u for u in urls if now[u]['status'] in ('429','000','503','error')]
for u in slow:
    time.sleep(3); now[u]=fp(u)[1]
if slow: print('second try one at a time',len(slow),'read now',sum(1 for u in slow if now[u]['status']=='200'))
old={}
if PREV and os.path.exists(PREV): old=json.load(gzip.open(PREV,'rt',encoding='utf-8'))
store={u:{'status':v['status'],'updated':v.get('updated',''),'h':sorted(v.get('paras',{})),'v':3} for u,v in now.items()}
# keep last week's fingerprint for a page that could not be read this time, so a later run still compares
for u,v in old.items():
    if u in store and store[u]['status']!='200' and v.get('status')=='200': store[u]=dict(v,kept=True)
json.dump(store,gzip.open(O+'/fingerprints.json.gz','wt',encoding='utf-8'))
changed=[];gone=[];unread=[];new_pages=[]
for u in urls:
    v=now[u]; o=old.get(u)
    if v['status'] in('404','410'): gone.append({'url':u,'status':v['status'],'boxes':src[u]}); continue
    if v['status']!='200': unread.append({'url':u,'status':v['status'],'boxes':len(src[u])}); continue
    if not o or o.get('status')!='200': new_pages.append(u); continue
    if o.get('v')!=3: continue   # v3: saved by an older script (other PDF reading); this run is its new baseline
    oh=set(o['h']); nh=set(v['paras'])
    if oh==nh: continue
    added=[v['paras'][h] for h in v['paras'] if h not in oh]; removed=len(oh-nh)
    pagetxt=v['txt']   # v3: the whole page (v2 joined paragraphs cut to 600 characters)
    lost=[[g,first,mx[:80]] for g,first,parts in src[u] for mx in [missing(parts,pagetxt)] if mx]   # v4: whole box
    changed.append({'url':u,'updated':v['updated'],'updated_before':o.get('updated',''),'added':added[:40],'added_count':len(added),'removed_count':removed,'boxes_no_longer_on_page':lost,'guides':sorted({b[0] for b in src[u]})})
rep={'baseline':not old,'pages':len(urls),'read':sum(1 for v in now.values() if v['status']=='200'),'changed':changed,'gone':gone,'unread':unread,'new_pages':new_pages}
json.dump(rep,open(O+'/report.json','w'),ensure_ascii=False,indent=1)
print('pages',len(urls),'read',rep['read'],'baseline' if not old else 'compared','changed',len(changed),'with lost boxes',sum(1 for c in changed if c['boxes_no_longer_on_page']),'gone',len(gone),'unread',len(unread),'new',len(new_pages))
