#!/usr/bin/env python3
"""UKWR page watch v2 (28 Nov 2026; v1 27 Nov 2026). Spots any change on the official pages the guides quote.
Usage: ukwr-page-watch.py PAGES_DIR|live OUT_DIR [PREVIOUS_FINGERPRINTS.json.gz] [--list]
Reads guide-*.html ("live" = download the guides named in the live sitemap first) and collects every source link on a
quote box (q-src lines), except legislation.gov.uk (the weekly law watch reads the laws). For each official page it saves
a fingerprint: a short hash of every paragraph of the page's main text (GOV.UK: the content API text and its
public_updated_at date). Compared with the previous fingerprints it lists, per page: paragraphs added (with their text),
paragraphs removed (count), and which of our quote boxes are no longer on the page.
Writes OUT_DIR/fingerprints.json.gz (keep it for next week) and OUT_DIR/report.json. Prints counts only.
--list: only collect and print the source pages (no fetching)."""
import re,sys,os,glob,html,json,gzip,hashlib,subprocess,time,unicodedata,concurrent.futures as cf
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
src={}
for f in sorted(glob.glob(P+'/guide-*.html')):
    s=open(f,encoding='utf-8').read(); g=os.path.basename(f)
    for m in re.finditer(r'<div class="q-box[^"]*">(.*?)<p class="q-src(?! q-commence)[^"]*">(.*?)</p>',s,re.S):
        urls=re.findall(r'href="(https?://[^"]+)"',m.group(2))
        if not urls or any(k in urls[0] for k in SKIP): continue
        u=html.unescape(urls[0]).split('#')[0]
        bq=re.search(r'<blockquote class="q-text">(.*?)</blockquote>',m.group(1),re.S)
        first=' '.join(html.unescape(strip(bq.group(1))).split()[:12]) if bq else ''
        src.setdefault(u,[]).append([g,first,max((norm(x) for x in re.split(r'\.\.\.|\u2026',html.unescape(strip(bq.group(1))))),key=len)[:120] if bq else ''])   # v3: key = longest piece between our ... marks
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
        if not text:
            code,b=get(u)
            if code!='200': return u,{'status':code}
            if u.lower().endswith('.pdf') or b[:5]==b'%PDF-':
                # v3 (28 Nov 2026): the PDF goes in through stdin. v2 wrote every PDF to one shared t.pdf from 6 threads at
                # once, so a page could be read as another page's PDF (47 false 'box gone' alerts on 28 Nov). No -layout:
                # columns came out interleaved and boxes could not be found.
                text=subprocess.run(['pdftotext','-','-'],input=b,capture_output=True).stdout.decode('utf-8','ignore')
            else: text=strip(b.decode('utf-8','ignore'))
        ps=paras(text)
        if len(ps)<3: return u,{'status':'empty'}
        return u,{'status':'200','updated':upd,'txt':norm(text),'paras':{hashlib.sha1(norm(p).encode()).hexdigest()[:10]:p[:600] for p in ps}}
    except Exception as e: return u,{'status':'error'}
urls=sorted(src)
with cf.ThreadPoolExecutor(6) as ex: now=dict(ex.map(fp,urls))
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
    lost=[[g,first] for g,first,key in src[u] if key and key[:60] not in pagetxt]
    changed.append({'url':u,'updated':v['updated'],'updated_before':o.get('updated',''),'added':added[:40],'added_count':len(added),'removed_count':removed,'boxes_no_longer_on_page':lost,'guides':sorted({b[0] for b in src[u]})})
rep={'baseline':not old,'pages':len(urls),'read':sum(1 for v in now.values() if v['status']=='200'),'changed':changed,'gone':gone,'unread':unread,'new_pages':new_pages}
json.dump(rep,open(O+'/report.json','w'),ensure_ascii=False,indent=1)
print('pages',len(urls),'read',rep['read'],'baseline' if not old else 'compared','changed',len(changed),'with lost boxes',sum(1 for c in changed if c['boxes_no_longer_on_page']),'gone',len(gone),'unread',len(unread),'new',len(new_pages))
