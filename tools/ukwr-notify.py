#!/usr/bin/env python3
"""UKWR notify (28 Nov 2026). Opens a GitHub issue when a check script finds something, so GitHub tells the owner
(GitHub app or email). A message to the owner only: nothing is sent to anyone else.
Stand-in until the website management page sends its own phone notifications (automation plan step 3).
Usage: ukwr-notify.py JOB STATUS_ROW_JSON
Opens an issue only for result "findings". Failed or broken runs go red, and GitHub emails about those itself.
Needs GITHUB_TOKEN and GITHUB_REPOSITORY. Never fails the run (exit 0 always)."""
import sys, os, json, urllib.request

job, row_path = sys.argv[1], sys.argv[2]
try:
    row = json.load(open(row_path, encoding='utf-8'))
except Exception as e:
    print('notify: no status row', e); sys.exit(0)
if row.get('result') != 'findings':
    print('notify: nothing to send (%s)' % row.get('result')); sys.exit(0)
c = row.get('counts', {})
repo = os.environ['GITHUB_REPOSITORY']
day = row['ran_at'][:10]
report = 'https://github.com/%s/blob/status/%s' % (repo, row['report']) if row.get('report') else ''
if job == 'page-watch':
    title = 'Page watch %s: %d official pages changed, %d gone' % (day, c.get('changed', 0), c.get('gone', 0))
    lines = ['%d pages read of %d.' % (c.get('read', 0), c.get('pages', 0)),
             '%d changed (%d where one of our boxes is no longer on the page), %d gone, %d could not be read.'
             % (c.get('changed', 0), c.get('with_lost_boxes', 0), c.get('gone', 0), c.get('unread', 0)),
             'This only opens when one of our quoted boxes is no longer on its page, or a page has gone.']
elif job == 'govuk-quick':
    title = 'GOV.UK quick check %s: %d of our boxes no longer match, %d pages gone' % (row['ran_at'][:16].replace('T', ' '), c.get('changed', 0), c.get('gone', 0))
    lines = ['GOV.UK changed %d of our source pages since %s. Their boxes were checked word for word: %d checked, %d no longer match, %d pages gone.' % (c.get('our_pages_changed', 0), c.get('since', ''), c.get('boxes_checked', 0), c.get('changed', 0), c.get('gone', 0))]
elif job == 'site-up':
    title = 'Site up %s: the site did not answer twice in a row' % row['ran_at'][:16].replace('T', ' ')
    lines = [row.get('why', '')]
elif job == 'site-links':
    title = 'Site links %s: %d broken links or pages' % (day, c.get('changed', 0))
    lines = ['%d sitemap pages, %d internal links and %d PDFs checked. %d pages and %d links do not answer (%d PDFs).' % (c.get('pages', 0), c.get('links_checked', 0), c.get('pdfs_checked', 0), c.get('pages_bad', 0), c.get('broken', 0), c.get('broken_pdfs', 0))]
elif job == 'site-seo':
    title = 'Site SEO %s: %d pages with problems' % (day, c.get('issues', 0))
    lines = ['%d pages checked for title, description, canonical, noindex and one h1. Certificate days left: %s.' % (c.get('pages', 0), c.get('cert_days_left'))]
else:
    title = 'Quote check %s: %d boxes no longer match, %d sources gone' % (day, c.get('changed', 0), c.get('gone', 0))
    lines = ['%d boxes checked, %d matched.' % (c.get('checked', 0), c.get('ok', 0)),
             '%d boxes on %d pages no longer match, %d source pages gone, %d pages could not be read (%d boxes).'
             % (c.get('changed', 0), c.get('changed_pages', 0), c.get('gone', 0), c.get('unread', 0), c.get('unread_boxes', 0))]
# 28 Nov 2026 (owner's yes): a one-line plain-English summary of what changed, written by a small AI model with the owner's
# API credit (repo secret ANTHROPIC_API_KEY). No key or any error: no summary, the issue is the same as before.
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ukwr_ai
    rp = os.path.join(os.path.dirname(os.path.dirname(row_path)), job, 'report-latest.json')
    r = json.load(open(rp, encoding='utf-8')) if os.path.exists(rp) else {}
    items = []
    if job == 'quote-check': items = [{'guide': x.get('guide'), 'ours': x.get('ours'), 'page_now': x.get('now')} for x in r.get('changed', [])[:10]]
    elif job == 'govuk-quick': items = [{'guide': x.get('guide'), 'ours': x.get('ours'), 'page_now': x.get('now')} for x in (r.get('box_check') or {}).get('changed', [])[:10]]
    elif job == 'page-watch': items = [{'page': x.get('url'), 'boxes_gone': x.get('boxes_no_longer_on_page', [])[:3], 'new_lines': x.get('added', [])[:5]} for x in r.get('changed', []) if x.get('boxes_no_longer_on_page')][:10]
    gone = [g.get('url') for g in (r.get('gone') or (r.get('box_check') or {}).get('gone') or [])][:5]
    if items or gone:
        summ = ukwr_ai.ask('These are findings from an automatic check of official UK government pages quoted word for word on a rights website. '
            'In at most 2 short plain-English sentences, say what changed on the official pages (for example a new rate, a reworded sentence, a page moved). '
            'No advice, no guesses beyond what is shown.\n\n' + json.dumps({'changed': items, 'pages_gone': gone}, ensure_ascii=False)[:12000], 200)
        if summ: lines.insert(0, 'In short: ' + summ)
except Exception as e:
    print('notify: no AI summary', str(e)[:80])
body = '\n\n'.join(lines + [
    'Report: ' + report, 'Run: ' + row.get('run_url', ''),
    ('To act on it: in a UKWR chat say "look at the site check". Claude finds the cause and sends you a preview to merge if a fix is needed.' if job.startswith('site-') else
    'To act on it: in a UKWR chat say "build the %s findings". Claude checks each one, builds, gets the independent check, '
    'and sends you a preview to merge. Nothing is live until you merge.' % ('page watch' if job == 'govuk-quick' else job.replace('-', ' '))),
    'Close this issue once it is dealt with.'])
# 28 Nov 2026: one open issue per check. If this check already has an open issue, this finding is not new:
# no second issue and no second wake-up (the earlier one is still being dealt with).
PREFIX = {'page-watch': 'Page watch', 'govuk-quick': 'GOV.UK quick check', 'quote-check': 'Quote check', 'site-up': 'Site up', 'site-links': 'Site links', 'site-seo': 'Site SEO'}.get(job, job)
try:
    rq = urllib.request.Request('https://api.github.com/repos/%s/issues?state=open&per_page=50' % repo,
        headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'], 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(rq, timeout=30) as r:
        if any((i.get('title') or '').startswith(PREFIX) and not i.get('pull_request') for i in json.load(r)):
            print('notify: an issue for this check is already open, nothing new to send'); sys.exit(0)
except SystemExit:
    raise
except Exception as e:
    print('notify: could not list issues', e)
req = urllib.request.Request('https://api.github.com/repos/%s/issues' % repo, method='POST',
    data=json.dumps({'title': title, 'body': body}).encode(),
    headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'], 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json'})
try:
    with urllib.request.urlopen(req, timeout=30) as r:
        print('notify: issue opened', json.load(r).get('html_url'))
except Exception as e:
    print('notify: could not open the issue', e)

# 28 Nov 2026 (owner's yes, step 4): wake the Claude task "UKWR build from GitHub finding" so it verifies the finding and
# opens a preview pull request (it never merges). Needs the repo secret UKWR_WAKE_TOKEN, which the owner made himself.
# One try only: the endpoint has no idempotency key, so a retry could start two sessions.
tok = os.environ.get('UKWR_WAKE_TOKEN', '').strip()
if tok and job in ('page-watch', 'govuk-quick', 'quote-check'):
    wake = urllib.request.Request('https://api.anthropic.com/v1/claude_code/routines/trig_01GdcTTVAA1e3iDnXAkK9hfW/fire', method='POST',
        data=json.dumps({'text': '%s found something: %s. Run: %s' % (PREFIX, title, row.get('run_url', ''))}).encode(),
        headers={'Authorization': 'Bearer ' + tok, 'anthropic-version': '2026-10-21', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(wake, timeout=30) as r:
            print('notify: Claude woken', json.load(r).get('claude_code_session_url', ''))
    except Exception as e:
        print('notify: could not wake Claude', str(e)[:120])
elif job in ('page-watch', 'govuk-quick', 'quote-check'):
    print('notify: no UKWR_WAKE_TOKEN secret yet, Claude not woken')
