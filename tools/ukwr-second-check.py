#!/usr/bin/env python3
"""UKWR free second check v1 (5 Dec 2026, owner's yes). SHADOW ONLY. Runs every day on GitHub, free.
A free AI model (Groq, repo secret GROQ_API_KEY) reads every "In short" answer line on the live site against the quote box
the line links to, and says whether the line says only what the official words say. It is a second pair of eyes after
Claude's own check, to see whether a free model picks up anything that was missed.

It only LOOKS and COUNTS. It never changes the site, never opens an issue, never wakes a Claude task and never messages
the owner. Its flags are kept in the report for a person or Claude to read later, so we can see how many are real before
anything acts on them. Only public words from our own live pages are sent to the model.

Each line is read once. A line is read again only when its words or its box's words change, so after the first trip
round the site a run reads only what a new build changed. At most MAX lines a run (the free plan has a daily limit).
No key, an error or the free limit: the line stays on the to-do list for the next run.

Usage: ukwr-second-check.py live|FOLDER OUT_DIR STATUS_DIR
Writes OUT_DIR/report.json and OUT_DIR/state.json (kept on the status branch as second-check/state.json).
Undo: delete the workflow file, or the GROQ_API_KEY secret (then it reads nothing and says so)."""
import sys, os, re, json, html, glob, hashlib, datetime, subprocess, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ukwr_ai

VERSION = 1
SRC, OUT, ST = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
SITE = 'https://ukworkrights.co.uk'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
MAX = int(os.environ.get('UKWR_SECOND_CHECK_MAX', '150'))
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
today = now.date().isoformat()

def curl(url):
    r = subprocess.run(['curl', '-s', '-L', '--compressed', '-m', '40', '-A', UA, '-w', '\n%{http_code}', url], capture_output=True)
    b = r.stdout; i = b.rfind(b'\n')
    return b[i + 1:].decode(errors='ignore').strip(), b[:i].decode('utf-8', 'ignore')

def text(s):
    s = re.sub(r'<(li|p|br|tr|h[1-6])\b[^>]*>', ' ', s)
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', '', s)).split())

def box_words(h, bid):
    t = re.search(r'<[a-z0-9]+\b[^>]*\bid="%s"[^>]*>' % re.escape(bid), h)
    if not t:
        return None
    nxt = h.find('<div class="q-box', t.end())
    chunk = h[t.start(): nxt if nxt > 0 else t.start() + 200000]
    b = re.search(r'<blockquote class="q-text">([\s\S]*?)</blockquote>', chunk)
    if not b:
        return None
    lab = re.search(r'<p class="q-label">([\s\S]*?)</p>', chunk); tit = re.search(r'<p class="q-title">([\s\S]*?)</p>', chunk)
    head = ', '.join(x for x in (text(lab.group(1)) if lab else '', text(tit.group(1)) if tit else '') if x)
    return (head + ': ' if head else '') + text(b.group(1))

A_SRC = r'<a\b[^>]*class="[^"]*\bukwr-answer-src\b[^"]*"[^>]*href="#([^"]+)"[^>]*>[\s\S]*?</a>'

def pairs(page, h):
    """Every answer line on a page (a list item or the time limit line) with the words of the box or boxes it links to."""
    out = []
    m = re.search(r'<section class="ukwr-answer"[\s\S]*?</section>', h)
    if not m:
        return out
    for el in re.finditer(r'<li\b[^>]*>([\s\S]*?)</li>|<p class="ukwr-answer-deadline"[^>]*>([\s\S]*?)</p>', m.group(0)):
        inner = el.group(1) or el.group(2) or ''
        ids = re.findall(A_SRC, inner)
        line = text(re.sub(A_SRC, '', inner))
        boxes = [w for w in (box_words(h, b) for b in ids) if w]
        if not ids or not line or len(boxes) != len(ids):
            continue
        words = '\n\n'.join(boxes)
        out.append({'page': page, 'box': ids[0], 'boxes': ids, 'line': line, 'words': words,
                    'key': hashlib.sha1((page + '|' + line + '|' + words).encode()).hexdigest()[:16]})
    return out

rep = {'version': VERSION, 'at': now.isoformat(), 'result': 'ok', 'why': '', 'counts': {}}
def stop(result, why, code):
    rep['result'] = result; rep['why'] = why
    json.dump(rep, open(os.path.join(OUT, 'report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('second-check', result, why); sys.exit(code)

# 1. the pages
pages = {}
if SRC == 'live':
    code, sm = curl(SITE + '/sitemap.xml')
    locs = [l for l in re.findall(r'<loc>([^<]+)</loc>', sm) if l.endswith('.html')]
    if code != '200' or len(locs) < 100:
        stop('check looks broken', 'sitemap not read (%s, %d pages)' % (code, len(locs)), 1)
    def one(u):
        c, b = curl(u)
        return u.rsplit('/', 1)[-1], (b if c == '200' else None)
    with cf.ThreadPoolExecutor(8) as ex:
        for name, b in ex.map(one, locs):
            pages[name] = b
    unread = sum(1 for b in pages.values() if b is None)
    if unread > len(locs) * 0.2:
        stop('check looks broken', '%d of %d pages not read' % (unread, len(locs)), 1)
else:
    for f in glob.glob(os.path.join(SRC, '*.html')):
        pages[os.path.basename(f)] = open(f, encoding='utf-8', errors='ignore').read()
    unread = 0

allp = []
for name in sorted(pages):
    if pages[name]:
        allp.extend(pairs(name, pages[name]))
if SRC == 'live' and len(allp) < 100:
    stop('check looks broken', 'only %d answer lines found on the live site (the page layout may have changed)' % len(allp), 1)

# 2. what has been read already
try:
    state = json.load(open(os.path.join(ST, 'second-check', 'state.json'), encoding='utf-8'))
except Exception:
    state = {}
done = state.get('done') or {}      # key -> {ok, problem, kind, at, page, box, line}
live_keys = {p['key'] for p in allp}
done = {k: v for k, v in done.items() if k in live_keys}   # a line or box that changed or went is forgotten (and read again if changed)
todo = [p for p in allp if p['key'] not in done]

# 3. ask the free model
asked = flagged_today = unreadable = 0; not_used = ''
if not os.environ.get('GROQ_API_KEY', '').strip():
    not_used = 'no GROQ_API_KEY secret: nothing read'
for p in todo:
    if not_used or asked >= MAX:
        break
    q = ('A UK rights website shows the exact official words in a quote box, and above the boxes a short plain-English '
         'summary line for each one. Check ONE summary line against its official words. Use only the official words given '
         'here, not your own knowledge of the law.\n\n'
         'OFFICIAL WORDS (the box or boxes this line links to):\n"""' + p['words'][:9000] + '"""\n\n'
         'SUMMARY LINE:\n"""' + p['line'][:1500] + '"""\n\n'
         'The line fails if it: says something the official words do not say; leaves out a condition or exception the official '
         'words attach to that point; changes a number, date, amount or time limit; or sounds more certain than the official words '
         '(for example "will" where they say "may"). Simpler wording and leaving out other points are fine.\n'
         'Reply with one JSON object only, no code fence: {"ok": true or false, "kind": "added" or "condition missing" or "number" '
         'or "certainty" or "other" or "", "problem": "at most 25 plain words, empty if ok"}')
    ans, why = ukwr_ai.ask_free(q, 250)
    if ans is None:
        not_used = 'free model not used after %d lines today (%s)' % (asked, why)
        break
    asked += 1
    j = ukwr_ai.parse_json(ans)
    if not isinstance(j, dict) or 'ok' not in j:
        unreadable += 1
        done[p['key']] = {'ok': None, 'problem': 'answer not readable: ' + ans[:120], 'kind': '', 'at': today, 'page': p['page'], 'box': p['box'], 'line': p['line'][:400]}
        continue
    ok = bool(j.get('ok'))
    done[p['key']] = {'ok': ok, 'problem': str(j.get('problem') or '')[:240], 'kind': str(j.get('kind') or '')[:30], 'at': today,
                      'page': p['page'], 'box': p['box'], 'line': p['line'][:400]}
    if not ok:
        flagged_today += 1

# 4. the report (a count; the flags are listed for a later read, nobody is told)
flags = sorted(({'page': v['page'], 'box': v['box'], 'kind': v['kind'], 'problem': v['problem'], 'line': v['line'], 'first_flagged': v['at'],
                 'link': SITE + '/' + v['page'] + '#' + v['box']} for v in done.values() if v.get('ok') is False),
               key=lambda f: (f['first_flagged'], f['page']), reverse=True)
left = len(allp) - len(done)
kinds = {}
for f in flags:
    kinds[f['kind'] or 'other'] = kinds.get(f['kind'] or 'other', 0) + 1
rep['counts'] = {'lines': len(allp), 'pages_with_lines': len({p['page'] for p in allp}), 'read_so_far': len(done), 'read_today': asked,
                 'flagged_today': flagged_today, 'flagged_open': len(flags), 'passed': sum(1 for v in done.values() if v.get('ok') is True),
                 'answer_unreadable': sum(1 for v in done.values() if v.get('ok') is None), 'left': left, 'pages_unread': unread,
                 'by_kind': kinds, 'waited_secs': round(ukwr_ai._shadow_wait[0]), 'free_model': ukwr_ai.GROQ_MODEL}
rep['flags'] = flags
rep['why'] = ('Shadow run, nobody is told: the free model read %d answer lines today and flagged %d; %d of %d read so far, %d flagged in all, %d left.'
              % (asked, flagged_today, len(done), len(allp), len(flags), left)) + (' ' + not_used[0].upper() + not_used[1:] + '.' if not_used else '')
json.dump(rep, open(os.path.join(OUT, 'report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump({'version': VERSION, 'at': now.isoformat(), 'done': done}, open(os.path.join(OUT, 'state.json'), 'w', encoding='utf-8'), ensure_ascii=False)
print('second-check:', rep['why'])
