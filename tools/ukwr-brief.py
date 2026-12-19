"""UKWR afternoon Brief (5 Dec 2026, phone-first plan part 5, the owner's yes 5 Dec 09:33).
Rebuilds brief.json on the records branch of the private site repo from GitHub alone, so the admin Brief tab shows the
same day's state.
THE ONE BRIEF WRITER (10 Dec 2026, single source plan step 9, D9, the owner's pick "One free workflow"): run only by the free
workflow .github/workflows/ukwr-brief.yml in the private site repo (when an inbox item or a preview opens or closes, every day at
14:47 UTC after the inbox task, Mondays at 07:52 UTC, and by hand). Before that it was run by the Claude task "UKWR inbox (API)"
(its STEP 5), and on Mondays the weekly update wrote a second Brief to the dashboard for "UKWR records (API)" to copy over it.
needsYou, in order: rows a chat added (any link that is not a github.com issue or pull request), kept as they are; one row
per open ukwr-inbox issue; one per open preview into main (not HELD); one per open ukwr-checks pull request.
news (19 Dec 2026, the owner's pick "Short list in the Brief"): the update emails the inbox task listed (LinkedIn newsletters,
The Week and the official update emails), read from news.json beside brief.json on the records branch (the one file the
inbox task "UKWR inbox (API)" writes there: {"at", "items": [...]}), up to 15 items no older than 7 days, each
{"title", "link", "from", "date"}. Titles and links only, never a build. This writer never reads mail itself.
checks: the status rows on the ukwr-checks status branch (red: failed or past its due_again_by; amber: findings; green: the rest).
Needs gh signed in with read access to the private repo. Writes nothing but the file it is given.
Usage: python3 tools/ukwr-brief.py <path to brief.json> [--by "<who>"] [--dry]"""
import json, os, re, subprocess, sys, datetime, base64
try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None
SITE, CHECKS = 'ukworkrights/ukworkrights-site', 'ukworkrights/ukwr-checks'

def gh(path):
    out = subprocess.run(['gh', 'api', path], capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise RuntimeError('gh api %s: %s' % (path.split('?')[0], (out.stderr or '').strip()[:120]))
    return json.loads(out.stdout or 'null')

def first_sentence(s, words=25):
    s = re.sub(r'<!--.*?-->', ' ', s or '', flags=re.S)
    s = re.sub(r'\s+', ' ', re.sub(r'[#*_`>]', ' ', s)).strip()
    s = re.split(r'(?<=[.!?])\s', s, maxsplit=1)[0]
    s = re.sub(r'\S+@\S+|\+?\d[\d ]{8,}\d|£\s?\d[\d,.]*', '', s)   # never an email address, phone number or money amount
    w = s.split()
    return ' '.join(w[:words]) + ('...' if len(w) > words else '')

def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__); sys.exit(2)
    path, dry = a[0], '--dry' in a
    by = a[a.index('--by') + 1] if '--by' in a else 'UKWR brief (free workflow)'
    try:
        old = json.load(open(path, encoding='utf-8'))
    except Exception:
        old = {}
    now = datetime.datetime.now(datetime.timezone.utc)
    today = now.astimezone(ZoneInfo('Europe/London')).date().isoformat() if ZoneInfo else now.date().isoformat()
    gh_link = re.compile(r'^https://github\.com/ukworkrights/[^/]+/(issues|pull)/\d+')
    needs = [r for r in (old.get('needsYou') or []) if isinstance(r, dict) and not gh_link.match(str(r.get('link') or ''))]
    for i in gh('repos/%s/issues?state=open&labels=ukwr-inbox&per_page=100' % SITE) or []:
        if i.get('pull_request'):
            continue
        needs.append({'item': re.sub(r'\s*\[key:[^\]]*\]\s*$', '', i['title']).strip(), 'detail': first_sentence(i.get('body')),
                      'link': i['html_url'], 'status': 'amber'})
    for p in gh('repos/%s/pulls?state=open&per_page=100' % SITE) or []:
        if p.get('base', {}).get('ref') == 'main' and not p['title'].upper().startswith('HELD'):
            needs.append({'item': 'Publish: ' + p['title'], 'detail': 'Waiting for your Merge.', 'link': p['html_url'], 'status': 'amber'})
    for p in gh('repos/%s/pulls?state=open&per_page=100' % CHECKS) or []:
        needs.append({'item': 'Merge ukwr-checks #%d: %s' % (p['number'], p['title']), 'detail': 'Waiting for your Merge.', 'link': p['html_url'], 'status': 'amber'})
    news = []
    try:
        src = json.load(open(os.path.join(os.path.dirname(os.path.abspath(path)), 'news.json'), encoding='utf-8')).get('items') or []
    except Exception:
        src = []
    for r in src:
        if not isinstance(r, dict) or not r.get('title'):
            continue
        try:
            if (now.date() - datetime.date.fromisoformat(str(r.get('date') or '')[:10])).days > 7:
                continue
        except ValueError:
            continue
        news.append({k: str(r.get(k) or '')[:200] for k in ('title', 'link', 'from', 'date')})
    news = news[:15]
    counts = {'green': 0, 'amber': 0, 'red': 0}
    for f in gh('repos/%s/contents/status?ref=status' % CHECKS) or []:
        if not f['name'].endswith('.json'):
            continue
        try:
            s = json.loads(base64.b64decode(gh('repos/%s/contents/status/%s?ref=status' % (CHECKS, f['name']))['content']))
        except Exception:
            continue
        due = s.get('due_again_by')
        late = False
        try:
            late = bool(due) and datetime.datetime.fromisoformat(due.replace('Z', '+00:00')) < now
        except Exception:
            pass
        r = str(s.get('result') or '')
        counts['red' if (r in ('failed', 'error') or late) else 'amber' if r == 'findings' else 'green'] += 1
    live = None
    try:
        live = json.loads(base64.b64decode(gh('repos/%s/contents/ukwr-build.json' % SITE)['content']))['build']
    except Exception:
        pass
    doc = {'at': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'by': by, 'date': today, 'needsYou': needs, 'news': news, 'checks': counts, 'live': live,
           'copiedAt': now.strftime('%Y-%m-%dT%H:%M:%SZ')}
    if not dry:
        json.dump(doc, open(path, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    print('brief: news %d, needs you %d (kept from chats %d), checks %d green %d amber %d red, live %s%s' % (
        len(news), len(needs), sum(1 for r in needs if not gh_link.match(str(r.get('link') or ''))), counts['green'], counts['amber'], counts['red'], live, ' (dry run, not written)' if dry else ''))

if __name__ == '__main__':
    main()
