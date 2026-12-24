#!/usr/bin/env python3
"""UKWR download watch v2 (5 Dec 2026, owner's answer to card #229: "Track file changes and when one is triggered we get the new
document to update it"). Runs daily on GitHub, free. It only LOOKS: it never changes the site.

Some official templates are only given as Word downloads, not as words on a web page (Acas: the redundancy appeal letter and the
shared parental leave templates). The other checks read web pages, so they cannot see these. This check reads each watched file
every day and compares it with the copy we last read (tools/ukwr-download-watch.json, and the words in tools/ukwr-download-watch/):
  1. the official page that offers the file: does it still link the same file? (a new upload usually gets a new address)
  2. the file itself: are its words the same? (only the words count: a new save with the same words is not a change)
Every run saves the file it read, and its words as text, to the status branch (download-watch/files/<id>.docx and .txt), so when
a file changes the new document is already there to update the guide from. A change is a finding: the alert issue names the file,
the lines added and taken out, and links the new document. Only a NEW change wakes anyone, and task A ("UKWR build from GitHub
finding (API)") is woken only for a file that a page on the site quotes ("pages" in the table); a file no page quotes yet only
gets the issue. When the change has been dealt with, the table's sha256 and the words file are updated in the same checks pull
request (tools/ukwr-download-watch.py --rebase ID writes them from today's file), and the finding goes.

v2 (24 Dec 2026, owner's "Yes, add it"): items with "kind": "listing" are files a site's robots.txt tells automated readers not
to open (Northern Ireland departments and nidirect: PDF and Word files). Their file is NEVER fetched. Only the ordinary web page
that links the file is read, and three things on it are compared with what we last saw: the link, the size shown beside it, and
the page's dates (dates only when the page lists 3 files or fewer: on a longer list a date moves when any file is added).
States: same, changed (link, size or date moved), link_gone, unread. A change opens the alert issue and wakes nobody: a person
opens the file and a chat compares the boxes, then --rebase ID.

Usage: ukwr-download-watch.py OUT_DIR STATUS_DIR [--dry-run]
       ukwr-download-watch.py --rebase ID|all      (writes today's words and sha256 into the table; for a checks pull request)
States per file: same, changed (words differ), moved (the page links a different file, words the same), link_gone (the page no
longer links the file), unread (page or file could not be read today).
Result: "findings" when any file is changed, moved or link_gone; "ok" otherwise; "check looks broken" when nothing was read."""
import sys, os, re, json, html, time, datetime, subprocess, hashlib, zipfile, io, difflib, unicodedata, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_polite as polite   # 9 Dec 2026: every site's robots.txt rules

VERSION = 'download-watch v2 (24 Dec 2026)'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
PAUSE = float(os.environ.get('UKWR_PAUSE', '2.0'))
HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = os.path.join(HERE, 'ukwr-download-watch.json')
WORDS = os.path.join(HERE, 'ukwr-download-watch')
DRY = '--dry-run' in sys.argv

def paras(data):
    """The words of a .docx, one line per paragraph (tables included), as a reader sees them."""
    x = zipfile.ZipFile(io.BytesIO(data)).read('word/document.xml').decode('utf-8', 'ignore')
    out = []
    for p in re.findall(r'(?s)<w:p[ >].*?</w:p>', x):
        p = re.sub(r'<w:(tab|br|cr)\b[^>]*/>', ' ', p)
        t = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', p))).strip()
        if t: out.append(t)
    return out
def words_sha(lines):
    s = unicodedata.normalize('NFKC', ' '.join(lines)).replace(chr(173), '')
    return hashlib.sha256(re.sub(r'\s+', ' ', s).strip().encode('utf-8')).hexdigest()

requests = 0; stopped = ''
listing_pages = {x['page'] for x in json.load(open(TABLE, encoding='utf-8'))['items'] if x.get('kind') == 'listing'}
def get(url, binary=False):
    global requests, stopped
    if stopped: return '000', b''
    if not polite.allowed(url): return 'robots', b''   # 9 Dec 2026: the site's robots.txt says no
    time.sleep(PAUSE); requests += 1
    with polite.slot(url): r = subprocess.run(['curl', '-sL', '--compressed', '-m', '60', '-A', UA, '-w', '\n%{http_code}', url], capture_output=True)
    b = r.stdout; i = b.rfind(b'\n'); code = b[i + 1:].decode(errors='ignore').strip()
    code = '000' if r.returncode != 0 else code
    if code in ('429', '503', '403') and url in listing_pages:   # one refused listing page: that file is unread, the rest go on
        return code, b''
    if code in ('429', '503', '403'):
        stopped = '%s answered %s: stopped for today' % (url.split('/')[2], code)
    return code, b[:i]

def stem(u):
    """File name without folder, date folder, a trailing _2 style suffix or the extension: how one file is known across uploads."""
    n = urllib.parse.unquote(u.split('?')[0].rstrip('/').split('/')[-1])
    n = re.sub(r'\.(docx?|odt)$', '', n, flags=re.I)
    return re.sub(r'[^a-z0-9]+', '', re.sub(r'_\d+$', '', n).lower())
def links(page_url, body):
    out = []
    for h in re.findall(r'''href=["']([^"']+\.docx)["']''', body, flags=re.I):
        u = urllib.parse.urljoin(page_url, html.unescape(h))
        if u not in out: out.append(u)
    return out

def key_of(u):
    """A file's address as one spelling (some pages write %20 as a space, or link without the site name)."""
    return urllib.parse.unquote(u.split('?')[0]).lower().split('/sites/')[-1]
def look_listing(page, body):
    """What an ordinary web page says about the files it links: {key: (address, link words, size shown)}, its dates, how many."""
    t = body.decode('utf-8', 'ignore')
    files = {}
    for h, inner in re.findall(r'(?s)<a\b[^>]*?href="([^"]*/sites/[^"]*\.(?:pdf|docx?|odt|xlsx?))(?:\?[^"]*)?"[^>]*>(.*?)</a>', t, flags=re.I):
        m = re.search(r'(?s)<span class="meta">(.*?)</span>', inner)
        clean = lambda x: re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', x))).strip()
        u = urllib.parse.urljoin(page, html.unescape(h))
        files.setdefault(key_of(u), (u, clean(inner[:m.start()] if m else inner), clean(m.group(1)) if m else ''))
    words = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', t)))
    d = [re.search(k + r':\s*(\d{1,2} \w+ \d{4})', words) for k in ('Date published', 'Last updated')]
    return files, ' / '.join(x.group(1) if x else '-' for x in d)
pages_read = {}
def get_page(u):
    if u not in pages_read: pages_read[u] = get(u)   # several files share one page: read it once
    return pages_read[u]

table = json.load(open(TABLE, encoding='utf-8'))

if '--rebase' in sys.argv:
    which = sys.argv[sys.argv.index('--rebase') + 1]
    os.makedirs(WORDS, exist_ok=True)
    for it in table['items']:
        if which not in ('all', it['id']): continue
        if it.get('kind') == 'listing':   # the page only, never the file
            code, body = get_page(it['page'])
            files, dates = look_listing(it['page'], body) if code == '200' else ({}, '')
            f = files.get(key_of(it['file']))
            if not f: print('could not rebase', it['id'], code, '- put the new address in "file" first'); continue
            it['name'] = f[1] or it['name']; it['size_shown'] = f[2]; it['dates'] = dates; it['read_on'] = datetime.date.today().isoformat()
            print('rebased', it['id'], f[2], dates); continue
        code, body = get(it['page'])
        cur = [u for u in links(it['page'], body.decode('utf-8', 'ignore')) if stem(u) == it['stem']] if code == '200' else []
        url = cur[0] if cur else it['file']
        c2, data = get(url, True)
        if c2 != '200': print('could not read', it['id'], c2); continue
        lines = paras(data)
        it['file'] = url; it['words_sha256'] = words_sha(lines); it['size'] = len(data); it['read_on'] = datetime.date.today().isoformat()
        open(os.path.join(WORDS, it['id'] + '.txt'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
        print('rebased', it['id'], len(lines), 'lines', it['words_sha256'][:12])
    json.dump(table, open(TABLE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); open(TABLE, 'a').write('\n')
    sys.exit(0)

args = [a for a in sys.argv[1:] if not a.startswith('--')]
if len(args) < 2:
    print(__doc__); sys.exit(1)
OUT, ST = args[0], args[1]
FILES = os.path.join(OUT, 'files'); os.makedirs(FILES, exist_ok=True)
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
prev = {}
try: prev = json.load(open(os.path.join(ST, 'download-watch', 'report-latest.json'), encoding='utf-8'))
except Exception: pass
prev_keys = {x.get('key') for x in prev.get('new', [])}

items = []
for it in table['items']:
    row = {'id': it['id'], 'name': it['name'], 'page': it['page'], 'file': it['file'], 'pages': it.get('pages', []), 'state': 'unread', 'detail': ''}
    if it.get('kind') == 'listing':
        row['kind'] = 'listing'; row['boxes'] = it.get('boxes', 0)
        code, body = get_page(it['page'])
        if code != '200':
            row['detail'] = 'the official page answered %s' % code; items.append(row); continue
        files, dates = look_listing(it['page'], body)
        f = files.get(key_of(it['file']))
        row['words_sha256'] = hashlib.sha256(json.dumps([bool(f), f[2] if f else sorted(files), dates]).encode()).hexdigest()   # a further change is a new finding
        moved = []
        if f and f[2] != it.get('size_shown', ''): moved.append('the size shown beside it was "%s" and is now "%s"' % (it.get('size_shown', ''), f[2]))
        if f and dates != it.get('dates', '') and len(files) <= 3: moved.append('the page\'s dates (published / last updated) were %s and are now %s' % (it.get('dates', ''), dates))
        if not f:
            row['state'] = 'link_gone'; row['detail'] = 'the official page no longer links the file we quote (it links %d other file%s now)' % (len(files), '' if len(files) == 1 else 's')
        elif moved:
            row['state'] = 'changed'; row['detail'] = '; '.join(moved)
        else:
            row['state'] = 'same'; row['detail'] = 'same link, size and dates as on %s' % it.get('read_on', '?')
        items.append(row); continue
    code, body = get(it['page'])
    cur = []
    if code == '200':
        cur = [u for u in links(it['page'], body.decode('utf-8', 'ignore')) if stem(u) == it['stem']]
    else:
        row['detail'] = 'the official page answered %s; ' % code
    url = cur[0] if cur else it['file']
    row['file_now'] = url
    c2, data = get(url, True)
    if c2 != '200':
        row['detail'] += 'the file answered %s' % c2
        items.append(row); continue
    try:
        lines = paras(data)
    except Exception as e:
        row['detail'] += 'the file is not a readable Word file (%s)' % str(e)[:60]
        items.append(row); continue
    open(os.path.join(FILES, it['id'] + '.docx'), 'wb').write(data)
    open(os.path.join(FILES, it['id'] + '.txt'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    sha = words_sha(lines); row['words_sha256'] = sha; row['size'] = len(data); row['lines'] = len(lines)
    row['new_document'] = 'https://raw.githubusercontent.com/%s/status/download-watch/files/%s.docx' % (os.environ.get('GITHUB_REPOSITORY', 'ukworkrights/ukwr-checks'), it['id'])
    row['new_words'] = row['new_document'][:-5] + '.txt'
    if sha != it['words_sha256']:
        try: old = open(os.path.join(WORDS, it['id'] + '.txt'), encoding='utf-8').read().splitlines()
        except Exception: old = []
        d = [l for l in difflib.unified_diff(old, lines, lineterm='', n=0) if l[:1] in '+-' and l[:3] not in ('+++', '---')]
        row['state'] = 'changed'
        row['taken_out'] = [l[1:] for l in d if l[0] == '-'][:20]; row['added'] = [l[1:] for l in d if l[0] == '+'][:20]
        row['detail'] = 'the words of the file changed: %d lines added, %d taken out' % (sum(1 for l in d if l[0] == '+'), sum(1 for l in d if l[0] == '-'))
    elif code == '200' and not cur:
        row['state'] = 'link_gone'; row['detail'] = 'the official page no longer links this file (it may have been renamed or taken down); the file at the old address has the same words'
    elif url != it['file']:
        row['state'] = 'moved'; row['detail'] = 'the official page now links a new upload at %s, with the same words' % url
    else:
        row['state'] = 'same'; row['detail'] = 'same words as when we read it on %s' % it.get('read_on', '?')
    items.append(row)

findings = [dict(x, key='download-watch|%s|%s|%s' % (x['id'], x['state'], x.get('words_sha256', '')[:12])) for x in items if x['state'] in ('changed', 'moved', 'link_gone')]
new_findings = [x for x in findings if x['key'] not in prev_keys]
counts = {'watched': len(items), 'same': sum(1 for x in items if x['state'] == 'same'), 'changed': len(findings),
          'words_changed': sum(1 for x in items if x['state'] == 'changed'), 'moved': sum(1 for x in items if x['state'] == 'moved'),
          'link_gone': sum(1 for x in items if x['state'] == 'link_gone'), 'unread': sum(1 for x in items if x['state'] == 'unread'),
          'new_this_run': len(new_findings), 'requests': requests}
rep = {'version': VERSION, 'at': now.isoformat(), 'items': items, 'new': findings, 'counts': counts, 'stopped': stopped, 'dry_run': DRY}
if counts['unread'] == len(items):
    rep['result'] = 'check looks broken'; rep['why'] = 'no watched file could be read today' + (': ' + stopped if stopped else '')
elif findings:
    rep['result'] = 'findings'
    rep['why'] = '; '.join('%s: %s' % (x['name'], x['state'].replace('_', ' ')) for x in findings)[:300]
else:
    rep['result'] = 'ok'
    rep['why'] = '%d of %d files are the same as when we last looked%s' % (counts['same'], len(items), ', %d could not be read' % counts['unread'] if counts['unread'] else '')
    if stopped: rep['why'] += ' (' + stopped + ')'

# wake task A only for a NEW finding on a file a page on the site quotes. One try: the endpoint has no idempotency key.
rep['woken'] = []
a_items = [x for x in new_findings if x.get('pages') and x.get('kind') != 'listing']   # nobody is woken for a file we may not open
repo = os.environ.get('GITHUB_REPOSITORY', 'ukworkrights/ukwr-checks')
run_url = '%s/%s/actions/runs/%s' % (os.environ.get('GITHUB_SERVER_URL', 'https://github.com'), repo, os.environ.get('GITHUB_RUN_ID', ''))
import ukwr_wake   # 10 Dec 2026: single source plan step 2 (tools/ is already on the path for ukwr_polite)
if DRY:
    rep['woken'] = ['dry run: %d for task A, nobody woken' % len(a_items)]
elif a_items and ukwr_wake.ready('A'):
    text = ('Download watch: %d official download%s quoted on the site changed. Job: download-watch. Run: %s. Report: status branch '
            'download-watch/report-latest.json. The new documents are on the status branch (download-watch/files/). Follow the DOWNLOAD WATCH '
            'section of your instructions: ' % (len(a_items), 's' if len(a_items) > 1 else '', run_url)
            + ' '.join('[%s] %s. Pages: %s. New document: %s' % (x['id'], x['detail'], ', '.join(x['pages']), x.get('new_document', '')) for x in a_items))
    rep['woken'].append(ukwr_wake.wake('A', text)['why'])
elif a_items:
    rep['woken'].append('no ROUTINE_FIRE secrets: task A not woken')
# 10 Dec 2026 (single source plan step 4): the check says what it found. Its notice block (the issue's words and what the
# findings mark is made from, moved here from ukwr-notify.py, same words) goes into report.json; the reporter only posts
# it (tools/ukwr_notice.py). Numbers in {braces} are filled from the status row when the issue is written.
import ukwr_notice


def notice_for(job, rep):
    # 5 Dec 2026 (owner's answer to card #229): the new document is saved on the status branch so the page that quotes it can be updated from it.
    new = rep.get('new') or []
    word, ni = [x for x in new if x.get('kind') != 'listing'], [x for x in new if x.get('kind') == 'listing']
    lines = ['An official template that is only given as a Word download is not the same as when we last read it.'] if word or not ni else []
    if ni:
        lines.append('An official Northern Ireland file quoted on the site may have changed. Our checker may not open these files, so a person has to: open the official page, download the file, and send it to a UKWR chat with the words "compare the boxes". Nobody has been woken for these.')
        for x in ni[:10]:
            lines.append(ukwr_notice.text('- %s: %s. Official page: %s. Quoted in %d box%s on: %s.' % (
                x.get('name', ''), x.get('detail', ''), x.get('page', ''), x.get('boxes', 0), '' if x.get('boxes') == 1 else 'es', ', '.join(x.get('pages') or []))))
    for x in word[:6]:
        lines.append(ukwr_notice.text('- %s: %s. Official page: %s. New document: %s (its words: %s). Quoted on: %s.' % (
            x.get('name', ''), x.get('detail', ''), x.get('page', ''), x.get('new_document', ''), x.get('new_words', ''), ', '.join(x.get('pages') or []) or 'no page yet')))
        if x.get('taken_out'): lines.append(ukwr_notice.text('  Taken out: ' + ' | '.join(x['taken_out'][:6])))
        if x.get('added'): lines.append(ukwr_notice.text('  Added: ' + ' | '.join(x['added'][:6])))
    if word or not ni: lines.append(ukwr_notice.text('Woken by the check itself: ' + '; '.join(rep.get('woken') or ['nobody (no page quotes these files yet)'])))
    return ukwr_notice.make('{changed} official download{s:changed} changed', lines, mark={'first': ['new']})


ukwr_notice.attach(rep, 'download-watch', notice_for)
json.dump(rep, open(os.path.join(OUT, 'report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('download-watch', rep['result'], json.dumps(counts, sort_keys=True), rep['why'], '|', '; '.join(rep['woken']) or 'nobody to wake')
sys.exit(0 if rep['result'] != 'check looks broken' else 1)
