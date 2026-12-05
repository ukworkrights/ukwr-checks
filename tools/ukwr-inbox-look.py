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
Result in report.json: "ok" (nothing new, nobody woken), "findings" (something new: the task was woken, or the wake secrets
are missing and the row says so), "heads-up" (no mailbox secrets yet: not set up), "failed" (the mailbox could not be read)."""
import sys, os, json, re, datetime, imaplib, urllib.request

VERSION = 'inbox-look v1 (5 Dec 2026)'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
IMAP_HOST = 'imap.gmail.com'
# The same filter the Claude inbox task uses for its cheap first look: real mail only, not our own sent mail, not the
# promotions or social tabs. Gmail's IMAP understands its own search words through X-GM-RAW.
GMAIL_FILTER = '-in:sent -from:me -category:promotions -category:social'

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

def imap_count():
    """Returns (new_messages, newest_uid). Counts only: no subject, sender or body is ever fetched."""
    m = imaplib.IMAP4_SSL(IMAP_HOST, 993)
    try:
        m.login(user, pw)
        m.select('INBOX', readonly=True)
        uids = []
        if last_uid:
            # everything after the last look, in Gmail's own words; a mailbox that is not Gmail falls back to the UID range
            typ, data = m.uid('SEARCH', None, 'UID', '%d:*' % (last_uid + 1), 'X-GM-RAW', '"%s"' % GMAIL_FILTER)
            if typ != 'OK':
                typ, data = m.uid('SEARCH', None, 'UID', '%d:*' % (last_uid + 1))
        else:
            # first look ever: today's mail only (Gmail's newer_than:1d), so an old mailbox does not wake the task for history
            typ, data = m.uid('SEARCH', None, 'X-GM-RAW', '"newer_than:1d %s"' % GMAIL_FILTER)
            if typ != 'OK':
                since = (now - datetime.timedelta(days=1)).strftime('%d-%b-%Y')
                typ, data = m.uid('SEARCH', None, 'SINCE', since)
        if typ == 'OK' and data and data[0]:
            uids = [int(x) for x in data[0].split() if x.isdigit()]
        # "UID n:*" always returns the newest message even when it is older than n: keep only what is really newer
        new = [u for u in uids if u > last_uid]
        newest = max(uids) if uids else last_uid
        # the mailbox's own highest UID, so the next look starts after today's mail even when the filter hid it
        try:
            typ2, d2 = m.uid('SEARCH', None, 'ALL')
            if typ2 == 'OK' and d2 and d2[0]:
                top = max(int(x) for x in d2[0].split() if x.isdigit())
                newest = max(newest, top)
        except Exception:
            pass
        return len(new), newest
    finally:
        try: m.logout()
        except Exception: pass

try:
    new_mail, newest_uid = imap_count()
except Exception as e:
    rep['result'] = 'failed'; rep['why'] = 'mailbox could not be read: ' + re.sub(r'[\w.+-]+@[\w-]+\.[\w.-]+', '<address>', str(e))[:120]
    finish()
counts['new_mail'] = new_mail
counts['newest_uid'] = newest_uid

# 3. owner inbox items opened in the private site repo since the last look (only with a read key; else say so)
site_tok = os.environ.get('UKWR_SITE_READ_TOKEN', '').strip()
counts['new_site_items'] = None
if site_tok:
    try:
        since = last_at or (now - datetime.timedelta(days=1)).isoformat()
        rq = urllib.request.Request('https://api.github.com/repos/ukworkrights/ukworkrights-site/issues?state=open&labels=ukwr-inbox&per_page=100&since=' + since,
                                    headers={'Authorization': 'Bearer ' + site_tok, 'Accept': 'application/vnd.github+json', 'User-Agent': UA})
        with urllib.request.urlopen(rq, timeout=30) as f:
            items = [i for i in json.load(f) if not i.get('pull_request') and str(i.get('created_at', '')) > since]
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
url = os.environ.get('ROUTINE_INBOX_URL', '').strip(); tok = os.environ.get('ROUTINE_INBOX_TOKEN', '').strip()
if not (tok and url.startswith('https://api.anthropic.com/v1/claude_code/routines/')):
    rep['why'] = '%d new since the last look, but the inbox task is not set up yet (secrets ROUTINE_INBOX_URL and ROUTINE_INBOX_TOKEN): nothing woken' % new_total
    finish()
if DRY:
    rep['why'] = '%d new since the last look (dry run: task not woken)' % new_total
    finish()
text = ('Inbox look found %d new (%d emails%s) since %s. Job: inbox-look. Run: %s. Read the mailbox and the owner inbox as your instructions say.'
        % (new_total, new_mail, (', %d owner inbox items' % counts['new_site_items']) if counts['new_site_items'] else '', last_at or 'the first look', run_url))
rq = urllib.request.Request(url, method='POST', data=json.dumps({'text': text}).encode(),
                            headers={'Authorization': 'Bearer ' + tok, 'anthropic-version': '2026-10-21', 'Content-Type': 'application/json'})
try:
    with urllib.request.urlopen(rq, timeout=30) as r:
        session = json.load(r).get('claude_code_session_url', '')
    counts['woke_at'] = now.isoformat()
    rep['why'] = '%d new since the last look: inbox task woken' % new_total
    print('inbox-look: Claude woken', session)
except Exception as e:
    rep['why'] = '%d new since the last look, but the inbox task could not be woken: %s' % (new_total, str(e)[:100])
finish()
