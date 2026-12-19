#!/usr/bin/env python3
"""UKWR inbox look v1 (5 Dec 2026, owner's yes: phone-first plan part 5). Runs every day on GitHub, free. It only LOOKS.
Before this, a Claude task read the mailbox every day whether or not anything had arrived. Now this script looks first and
wakes that task ("UKWR inbox (API)") only when something is new. It never changes the site, never sends or drafts mail.

What it reads: the mailbox over IMAP (counts only, never a subject, sender or body), and, when a read key for the private
site repo is given, the owner's inbox items opened there since the last look. What it keeps: counts, the newest message
UID and the time, in its status row and report. Nothing else.

Usage: ukwr-inbox-look.py OUT_DIR STATUS_DIR [--dry-run]
  OUT_DIR     where report.json is written
  STATUS_DIR  a checkout of the status branch (the last look is read from status/inbox-look.json)
  --dry-run   read only: never wakes the task
Environment (GitHub secrets): GMAIL_USER, GMAIL_APP_PASSWORD (the mailbox, read only), ROUTINE_INBOX_URL and
  ROUTINE_INBOX_TOKEN (the Claude task to wake), UKWR_SITE_READ_TOKEN (optional: counts new owner inbox items in the private
  repo), GITHUB_REPOSITORY, GITHUB_SERVER_URL, GITHUB_RUN_ID (for the wake text).
v2 (19 Dec 2026, the owner: "update my email look to include everything", answers: count all, LinkedIn as a short list
in the Brief): every new email counts, the Promotions and Social tabs too. Emails from the senders in
tools/ukwr-email-senders.json are opened (read only, never marked read): an "official" sender's links are matched to the
official pages the guides quote (the page watch's list, page-watch/fingerprints.json.gz on the status branch). A match wakes
the findings task C, and a matched page GitHub cannot read (the page watch's unread list) goes into this report's "unread"
list, which the home reader reads FIRST. "news" senders (LinkedIn, The Week) are counted only; the inbox task lists them in
the Brief. The report still never holds a subject, a sender address or any words of an email: only counts per name from
our own list, and the addresses of matched official pages (already public in the page watch).
Result in report.json: "ok" (nothing new, nobody woken), "findings" (something new: the task was woken, or the wake secrets
are missing and the row says so), "heads-up" (no mailbox secrets yet: not set up), "failed" (the mailbox could not be read)."""
import sys, os, json, re, datetime, imaplib, urllib.request, urllib.parse, gzip, email, email.policy, html as _html, time

VERSION = 'inbox-look v2 (19 Dec 2026)'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
IMAP_HOST = 'imap.gmail.com'
# The same filter the Claude inbox task uses for its cheap first look: real mail only, not our own sent mail, not the
# promotions or social tabs. Gmail's IMAP understands its own search words through X-GM-RAW.
# 19 Dec 2026 (v2, the owner's answer "Yes, count all of it"): the Promotions and Social tabs count too, so newsletters, the
# gov.scot news update and LinkedIn are never missed. Only our own sent mail is left out.
GMAIL_FILTER = '-in:sent -from:me'
HERE = os.path.dirname(os.path.abspath(__file__))
SENDERS_FILE = os.path.join(HERE, 'ukwr-email-senders.json')
MAX_READ = 60          # at most this many listed emails are opened in one look
MAX_FOLLOW = 30        # at most this many tracked links are followed (one at a time, 1 second apart, official senders only)
# Hosts that only forward to the real page (mailing list click trackers). Only these are followed, never any other link.
TRACKERS = ('lnks.gd', 'links.govdelivery.com', 'public.govdelivery.com', 'click.email', 'email.', 'clicks.', 'track.', 'mailchi.mp', 'list-manage.com', 'eur01.safelinks')

args = [a for a in sys.argv[1:] if not a.startswith('--')]
DRY = '--dry-run' in sys.argv
if len(args) < 2:
    print(__doc__); sys.exit(1)
OUT, ST = args[0], args[1]
os.makedirs(OUT, exist_ok=True)
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
repo = os.environ.get('GITHUB_REPOSITORY', 'ukworkrights/ukwr-checks')
run_url = '%s/%s/actions/runs/%s' % (os.environ.get('GITHUB_SERVER_URL', 'https://github.com'), repo, os.environ.get('GITHUB_RUN_ID', ''))

rep = {'version': VERSION, 'at': now.isoformat(), 'result': 'ok', 'why': '', 'counts': {}, 'dry_run': DRY}
counts = rep['counts']

def finish():
    rep['counts'] = counts
    json.dump(rep, open(os.path.join(OUT, 'report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('inbox-look', rep['result'], json.dumps(counts, sort_keys=True), rep['why'])
    sys.exit(0 if rep['result'] != 'failed' else 1)

# 1. the last look (its status row on the status branch)
last = {}
try:
    last = json.load(open(os.path.join(ST, 'status', 'inbox-look.json'), encoding='utf-8'))
except Exception:
    pass
last_counts = last.get('counts') or {}
last_uid = int(last_counts.get('newest_uid') or 0)
last_at = last.get('ran_at') or ''
counts['last_look'] = last_at
counts['newest_uid'] = last_uid

# 2. the mailbox
user = os.environ.get('GMAIL_USER', '').strip()
pw = re.sub(r'\s+', '', os.environ.get('GMAIL_APP_PASSWORD', ''))   # Google shows the 16 letters in four blocks: spaces are not part of it
if not user or not pw:
    # 5 Dec 2026: not set up yet is a setup state, not a failure: the row shows it calmly (green with the reason), no red, no buzz,
    # until the owner adds the two mailbox secrets. The Claude inbox task still runs on its own timetable meanwhile.
    rep['result'] = 'heads-up'; rep['why'] = 'not set up yet: add the GMAIL_USER and GMAIL_APP_PASSWORD secrets to this repository, then it looks at the mailbox'
    finish()

def load_senders():
    try:
        return [x for x in json.load(open(SENDERS_FILE, encoding='utf-8')).get('senders', []) if x.get('from') and x.get('kind') in ('official', 'news')]
    except Exception:
        return []

def sender_of(addr, senders):
    a = (addr or '').lower()
    for x in senders:
        if x['from'].lower() in a:
            return x
    return None

def norm(u):
    """An address in the form the page watch keeps, for matching: https, no www for comparing, no query, no fragment, no
    trailing slash."""
    try:
        p = urllib.parse.urlsplit(_html.unescape(u.strip()).rstrip('.,;)>]"\''))
    except ValueError:
        return ''
    if p.scheme not in ('http', 'https') or not p.netloc:
        return ''
    host = p.netloc.lower().split('@')[-1].split(':')[0]
    if host.startswith('www.'):
        host = host[4:]
    path = re.sub(r'/+$', '', p.path) or ''
    return host + path

def links_in(msg):
    """Every web address in an email's text and HTML parts (in memory only, never saved)."""
    found = []
    for part in msg.walk():
        if part.get_content_maintype() != 'text':
            continue
        try:
            t = part.get_content()
        except Exception:
            try: t = (part.get_payload(decode=True) or b'').decode('utf-8', 'replace')
            except Exception: t = ''
        found += re.findall(r'href=["\']([^"\']+)["\']', t, flags=re.I)
        found += re.findall(r'https?://[^\s<>"\']+', t)
    out = []
    for u in found:
        u = _html.unescape(u)
        if u.startswith('http') and u not in out:
            out.append(u)
    return out

def is_tracker(u):
    h = urllib.parse.urlsplit(u).netloc.lower()
    return any(h == t or h.startswith(t) or h.endswith('.' + t) for t in TRACKERS)

def follow(u):
    """Where a mailing-list click tracker sends the reader (one GET, our honest name). Returns the final address or ''."""
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA}), timeout=20)
        final = r.geturl(); r.close(); return final
    except Exception:
        return ''

def quoted_pages(st):
    """norm(address) -> the address as the page watch keeps it, for every official page the guides quote."""
    try:
        d = json.load(gzip.open(os.path.join(st, 'page-watch', 'fingerprints.json.gz'), 'rt', encoding='utf-8'))
    except Exception:
        return {}
    return {norm(u): u for u in d if norm(u)}

def page_watch_unread(st):
    try:
        r = json.load(open(os.path.join(st, 'page-watch', 'report-latest.json'), encoding='utf-8'))
        return {x.get('url'): str(x.get('status') or '') for x in r.get('unread') or [] if x.get('url')}
    except Exception:
        return {}

def match_links(links, pages, follow_fn, budget):
    """The quoted pages these links point at. A tracked link is followed only while budget[0] > 0."""
    hits = []
    for u in links:
        k = norm(u)
        if k not in pages and is_tracker(u) and budget[0] > 0:
            budget[0] -= 1
            k = norm(follow_fn(u) or '')
            time.sleep(float(os.environ.get('UKWR_INBOX_GAP', '1')))
        if k not in pages and k.count('/') >= 2 and k.split('/')[0] == 'gov.uk':
            k = '/'.join(k.split('/')[:2])   # a GOV.UK guide part (/guide/part) is the guide the page watch reads
        if k in pages and pages[k] not in hits:
            hits.append(pages[k])
    return hits

def read_listed(m, uids):
    """(uid, sender address, message) for each new email, the sender read from its header only. Read only (BODY.PEEK)."""
    out = []
    for u in uids:
        typ, d = m.uid('FETCH', str(u), '(BODY.PEEK[HEADER.FIELDS (FROM)])')
        if typ != 'OK' or not d or not isinstance(d[0], tuple):
            continue
        frm = email.message_from_bytes(d[0][1], policy=email.policy.default).get('From', '')
        out.append((u, frm, None))
    return out

def fetch_body(m, u):
    typ, d = m.uid('FETCH', str(u), '(BODY.PEEK[])')
    if typ != 'OK' or not d or not isinstance(d[0], tuple):
        return None
    return email.message_from_bytes(d[0][1], policy=email.policy.default)

def imap_look():
    """Returns (new_message_uids, newest_uid, opener) where opener(uid) gives the message. Read only throughout."""
    m = imaplib.IMAP4_SSL(IMAP_HOST, 993)
    m.login(user, pw)
    # 19 Dec 2026: "All Mail", so mail Gmail files outside the inbox tab view still counts; INBOX if the folder is not there
    box = 'INBOX'
    try:
        typ, lst = m.list()
        for line in lst or []:
            if b'\\All' in line:
                box = '"' + line.decode('utf-8', 'replace').rsplit(' "/" ', 1)[-1].strip().strip('"') + '"'; break
    except Exception:
        pass
    m.select(box, readonly=True)
    if last_uid and last.get('counts', {}).get('box', 'INBOX') == box:
        typ, data = m.uid('SEARCH', None, 'UID', '%d:*' % (last_uid + 1), 'X-GM-RAW', '"%s"' % GMAIL_FILTER)
        if typ != 'OK':
            typ, data = m.uid('SEARCH', None, 'UID', '%d:*' % (last_uid + 1))
        first = False
    else:
        # first look ever (or the first look in this folder): today's mail only, so history does not wake anyone
        typ, data = m.uid('SEARCH', None, 'X-GM-RAW', '"newer_than:1d %s"' % GMAIL_FILTER)
        if typ != 'OK':
            typ, data = m.uid('SEARCH', None, 'SINCE', (now - datetime.timedelta(days=1)).strftime('%d-%b-%Y'))
        first = True
    uids = [int(x) for x in data[0].split() if x.isdigit()] if typ == 'OK' and data and data[0] else []
    new = [u for u in uids if first or u > last_uid]
    newest = max(uids) if uids else last_uid
    try:
        typ2, d2 = m.uid('SEARCH', None, 'ALL')
        if typ2 == 'OK' and d2 and d2[0]:
            newest = max(newest, max(int(x) for x in d2[0].split() if x.isdigit()))
    except Exception:
        pass
    counts['box'] = box.strip('"')
    return m, new, newest

def test_look():
    """Tests only (UKWR_INBOX_TEST_MAIL = a JSON file [{"uid", "from", "eml"}]): the same look without a mailbox."""
    mail = json.load(open(os.environ['UKWR_INBOX_TEST_MAIL'], encoding='utf-8'))
    return mail

senders = load_senders()
listed = {}            # sender name -> count (names from our own list only)
matched, unread_matched = [], []
TEST_MAIL = os.environ.get('UKWR_INBOX_TEST_MAIL', '')

def look():
    if TEST_MAIL:
        mail = test_look()
        new = [x['uid'] for x in mail if x['uid'] > last_uid]
        newest = max([last_uid] + [x['uid'] for x in mail])
        frm = {x['uid']: x['from'] for x in mail}
        body = {x['uid']: email.message_from_string(x['eml'], policy=email.policy.default) for x in mail}
        follow_fn = lambda u: json.load(open(os.environ.get('UKWR_INBOX_TEST_FOLLOW', '/dev/null'))).get(u, '') if os.environ.get('UKWR_INBOX_TEST_FOLLOW') else ''
        return new, newest, (lambda u: frm.get(u, '')), (lambda u: body.get(u)), follow_fn, None
    m, new, newest = imap_look()
    def frm(u):
        r = read_listed(m, [u]); return r[0][1] if r else ''
    return new, newest, frm, (lambda u: fetch_body(m, u)), follow, m

def look_and_match():
    new, newest, frm, body, follow_fn, m = look()
    try:
        pages = quoted_pages(ST) if any(x['kind'] == 'official' for x in senders) else {}
        blocked = page_watch_unread(ST)
        budget, opened = [MAX_FOLLOW], 0
        for u in new:
            x = sender_of(frm(u), senders)
            if not x:
                continue
            listed[x['name']] = listed.get(x['name'], 0) + 1
            if x['kind'] != 'official' or opened >= MAX_READ or not pages:
                continue
            opened += 1
            msg = body(u)
            if msg is None:
                continue
            for p in match_links(links_in(msg), pages, follow_fn, budget):
                if p not in matched:
                    matched.append(p)
        for p in matched:
            if p in blocked:
                unread_matched.append({'url': p, 'status': blocked[p] or '202', 'why': 'linked in an official update email'})
        counts['quoted_pages_known'] = len(pages)
        counts['opened'] = opened
        counts['links_followed'] = MAX_FOLLOW - budget[0]
    finally:
        if m is not None:
            try: m.logout()
            except Exception: pass
    return len(new), newest

try:
    new_mail, newest_uid = look_and_match()
except Exception as e:
    rep['result'] = 'failed'; rep['why'] = 'mailbox could not be read: ' + re.sub(r'[\w.+-]+@[\w-]+\.[\w.-]+', '<address>', str(e))[:120]
    finish()
counts['new_mail'] = new_mail
counts['newest_uid'] = newest_uid
counts['listed'] = dict(sorted(listed.items()))
counts['news'] = sum(n for k, n in listed.items() if any(x['name'] == k and x['kind'] == 'news' for x in senders))
counts['matched_pages'] = len(matched)
rep['matched'] = matched            # addresses of official pages the guides quote (public already, in the page watch)
rep['unread'] = unread_matched      # the home reader reads these first (tools/ukwr-home-reader.py)

# 3. owner inbox items opened in the private site repo since the last look (only with a read key; else say so)
site_tok = os.environ.get('UKWR_SITE_READ_TOKEN', '').strip()
counts['new_site_items'] = None
if site_tok:
    try:
        since = last_at or (now - datetime.timedelta(days=1)).isoformat()
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_gh   # 10 Dec 2026 (single source plan step 4): the one GitHub helper
        items = [i for i in ukwr_gh.gh('/issues?state=open&labels=ukwr-inbox&per_page=100&since=' + since, repo='ukworkrights/ukworkrights-site', token=site_tok)
                 if not i.get('pull_request') and str(i.get('created_at', '')) > since]
        counts['new_site_items'] = len(items)
    except Exception as e:
        counts['new_site_items'] = None; counts['site_items_note'] = 'could not read the private repo: ' + str(e)[:80]
else:
    counts['site_items_note'] = 'no UKWR_SITE_READ_TOKEN: owner inbox items not counted (the task reads them itself)'

# 4. wake the Claude task when something is new (one try only: the endpoint has no idempotency key)
new_total = new_mail + (counts['new_site_items'] or 0)
counts['new_total'] = new_total
if new_total == 0:
    rep['result'] = 'ok'; rep['why'] = ''
    finish()
rep['result'] = 'findings'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import ukwr_wake   # 10 Dec 2026: single source plan step 2
# 19 Dec 2026: a match on a page the guides quote wakes the findings task C (one try), with the pages named
woke = []
if matched and not DRY and ukwr_wake.ready('C'):
    tc = ('Email look: an official update email links %d page%s the guides quote: %s. Job: inbox-look. Run: %s. Read each page '
          'today against our quote boxes on it, as your instructions say for a page watch change; the next page watch reads them too.'
          % (len(matched), '' if len(matched) == 1 else 's', ' '.join(matched[:20]), run_url))
    wc = ukwr_wake.wake('C', tc)
    woke.append('findings task %s' % ('woken' if wc['ok'] else 'not woken (%s)' % wc['why']))
    if wc['ok']:
        counts['woke_c_at'] = now.isoformat()
if not ukwr_wake.ready('inbox'):
    rep['why'] = '%d new since the last look, but the inbox task is not set up yet (secrets ROUTINE_INBOX_URL and ROUTINE_INBOX_TOKEN): nothing woken' % new_total + ('; ' + '; '.join(woke) if woke else '')
    finish()
if DRY:
    rep['why'] = '%d new since the last look (dry run: task not woken)' % new_total + (', %d quoted page%s matched' % (len(matched), '' if len(matched) == 1 else 's') if matched else '')
    finish()
news_bits = ', '.join('%d %s' % (n, k) for k, n in sorted(listed.items()) if any(x['name'] == k and x['kind'] == 'news' for x in senders))
text = ('Inbox look found %d new (%d emails%s) since %s. Job: inbox-look. Run: %s. Read the mailbox and the owner inbox as your instructions say.'
        % (new_total, new_mail, (', %d owner inbox items' % counts['new_site_items']) if counts['new_site_items'] else '', last_at or 'the first look', run_url)
        + (' News emails for the Brief list: %s.' % news_bits if news_bits else '')
        + (' Official update emails linked %d quoted page%s (task C has them).' % (len(matched), '' if len(matched) == 1 else 's') if matched else ''))
w = ukwr_wake.wake('inbox', text)
if w['ok']:
    counts['woke_at'] = now.isoformat()
    rep['why'] = '%d new since the last look: inbox task woken' % new_total + ('; ' + '; '.join(woke) if woke else '')
    print('inbox-look: Claude woken', w['session'])
else:
    rep['why'] = '%d new since the last look, but %s' % (new_total, w['why']) + ('; ' + '; '.join(woke) if woke else '')
finish()
