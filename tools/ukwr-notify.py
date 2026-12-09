#!/usr/bin/env python3
"""UKWR notify (28 Nov 2026). Opens a GitHub issue when a check script finds something, so GitHub tells the owner
(GitHub app or email). A message to the owner only: nothing is sent to anyone else.
Stand-in until the website management page sends its own phone notifications (automation plan step 3).
Usage: ukwr-notify.py JOB STATUS_ROW_JSON
Opens an issue only for result "findings". Failed or broken runs go red, and GitHub emails about those itself.
Needs GITHUB_TOKEN and GITHUB_REPOSITORY. Never fails the run (exit 0 always)."""
import sys, os, json, hashlib, re, urllib.request

job, row_path = sys.argv[1], sys.argv[2]
try:
    row = json.load(open(row_path, encoding='utf-8'))
except Exception as e:
    print('notify: no status row', e); sys.exit(0)
# 7 Dec 2026 (owner's yes): a quote check RE-CHECK after a fix went live (tools/ukwr-quote-recheck.py) wakes nobody: its
# findings were sent when the full run found them. When nothing is left flagged it closes the open "Quote check" issue.
if job == 'quote-check' and row.get('recheck'):
    c_ = row.get('counts', {})
    if c_.get('changed') or c_.get('gone') or row.get('result') in ('failed', 'check looks broken'):
        print('notify: re-check, %s still flagged: nobody woken (already sent)' % ((c_.get('changed') or 0) + (c_.get('gone') or 0))); sys.exit(0)
    try:
        repo_ = os.environ['GITHUB_REPOSITORY']
        def gh_(path, data=None, method=None):
            rq = urllib.request.Request('https://api.github.com/repos/%s%s' % (repo_, path), method=method or ('POST' if data is not None else 'GET'),
                data=json.dumps(data).encode() if data is not None else None,
                headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'], 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json'})
            with urllib.request.urlopen(rq, timeout=30) as resp: return json.load(resp)
        for i in gh_('/issues?state=open&per_page=50'):
            if (i.get('title') or '').startswith('Quote check') and not i.get('pull_request'):
                gh_('/issues/%d/comments' % i['number'], {'body': row.get('why', 'Re-checked after the fix went live: all clear.') + '\n\nClosed by the re-check: ' + row.get('run_url', '')})
                gh_('/issues/%d' % i['number'], {'state': 'closed'}, 'PATCH')
                print('notify: re-check all clear, closed', i.get('html_url'))
    except Exception as e:
        print('notify: re-check all clear, issue not closed', str(e)[:80])
    sys.exit(0)
if row.get('result') not in ('findings', 'heads-up') or (row.get('result') == 'heads-up' and job != 'quote-check'):
    print('notify: nothing to send (%s)' % row.get('result')); sys.exit(0)
# 5 Dec 2026 (phone-first plan parts 5 and 7b): the inbox look wakes its own Claude task and the part-quote count is a count;
# neither opens an issue (the Checks tab shows their row and its "why").
if job in ('inbox-look', 'part-quote-count', 'second-check'):   # second-check: shadow only, nobody is told
    print('notify: %s raises no issue (%s)' % (job, row.get('why', '')[:100])); sys.exit(0)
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
elif job == 'dated-lines':
    title = 'Dates check %s: %d dated line%s in our quote boxes reached today' % (day, c.get('changed', 0), '' if c.get('changed', 0) == 1 else 's')
    try: _dr = json.load(open(os.path.join(os.path.dirname(os.path.dirname(row_path)), job, 'report-latest.json'), encoding='utf-8'))
    except Exception: _dr = {}
    lines = ['These quote boxes have a date that is today (or one a missed run did not reach). Each official page should be read today to see whether its words have changed.']
    lines += ['- %s: %s, "%s" (%s). %s' % (x.get('date', ''), x.get('guide', ''), x.get('box_title') or x.get('heading', ''), x.get('url', ''), x.get('words', '')[:220]) for x in (_dr.get('due') or [])[:20]]
elif job == 'site-up':
    title = 'Site up %s: the site did not answer twice in a row' % row['ran_at'][:16].replace('T', ' ')
    lines = [row.get('why', '')]
elif job == 'site-links':
    title = 'Site links %s: %d broken links or pages' % (day, c.get('changed', 0))
    lines = ['%d sitemap pages, %d internal links and %d PDFs checked. %d pages and %d links do not answer (%d PDFs).' % (c.get('pages', 0), c.get('links_checked', 0), c.get('pdfs_checked', 0), c.get('pages_bad', 0), c.get('broken', 0), c.get('broken_pdfs', 0))]
elif job == 'law-box-check':
    title = 'Law box check %s: %d new things to look at' % (day, c.get('changed', 0))
    lines = ['%d law boxes on %d links. Read tonight: %d. New: %d. Open in all: %d. By kind tonight: %s.' % (c.get('boxes', 0), c.get('links', 0), c.get('checked_tonight', 0), c.get('changed', 0), c.get('open', 0), json.dumps(c.get('kinds', {}))),
             'Every one of these is a question for the owner (a wording file), never an automatic change.']
elif job == 'whole-passage':
    title = 'Whole passage check %s: %d boxes leave out official words' % (day, c.get('changed', 0))
    lines = ['%d new this week. In all: %d lists with items left out, %d paragraphs only partly quoted (long lists, the kept exception, not counted: %d). %d of %d guide headings complete.'
             % (c.get('changed', 0), c.get('lists', 0), c.get('paragraphs', 0), c.get('long_lists', 0), c.get('complete', 0), c.get('headings', 0))]
elif job == 'site-pages':
    title = 'Site pages %s: %d new faults on our own pages' % (day, c.get('changed', 0))
    lines = ['%d pages read. New: %d. Open in all: %d. By kind: %s.' % (c.get('pages', 0), c.get('changed', 0), c.get('open', 0), json.dumps(c.get('kinds', {})))]
elif job == 'law-applied':
    # 5 Dec 2026 (phone-first plan part 7a): one of the four 30 Nov 2026 law changes has been applied on legislation.gov.uk, or the
    # nidirect page item 4 quotes has changed its words. The plan (owner's choice C, 30 Nov 2026): re-quote the old box from today's
    # text and take the amending box off, as one change; the nidirect item is for the owner to decide.
    title = '30 Nov law changes %s: %d to deal with' % (day, c.get('changed', 0))
    try: _lr = json.load(open(os.path.join(os.path.dirname(os.path.dirname(row_path)), job, 'report-latest.json'), encoding='utf-8'))
    except Exception: _lr = {}
    lines = ['legislation.gov.uk (or nidirect, item 4) has moved on one of the four changes watched since 30 Nov 2026.']
    lines += ['- %s: %s. Guide%s: %s. %s Plan (owner, 30 Nov 2026): %s' % (x.get('name', ''), x.get('detail', ''), 's' if len(x.get('guides', [])) > 1 else '', ', '.join(x.get('guides', [])), x.get('url', ''), x.get('plan', '')) for x in (_lr.get('new') or [])[:6]]
    lines += ['Woken by the check itself: ' + '; '.join(_lr.get('woken') or ['nobody'])]
    lines += ['%d of 4 not yet applied, %d done.' % (c.get('not_yet', 0), c.get('done', 0))]
elif job == 'download-watch':
    # 5 Dec 2026 (owner's answer to card #229): an official template given only as a Word download changed. The new document is
    # saved on the status branch so the page that quotes it can be updated from it.
    title = 'Download watch %s: %d official download%s changed' % (day, c.get('changed', 0), '' if c.get('changed', 0) == 1 else 's')
    try: _dr = json.load(open(os.path.join(os.path.dirname(os.path.dirname(row_path)), job, 'report-latest.json'), encoding='utf-8'))
    except Exception: _dr = {}
    lines = ['An official template that is only given as a Word download is not the same as when we last read it.']
    for x in (_dr.get('new') or [])[:6]:
        lines.append('- %s: %s. Official page: %s. New document: %s (its words: %s). Quoted on: %s.' % (
            x.get('name', ''), x.get('detail', ''), x.get('page', ''), x.get('new_document', ''), x.get('new_words', ''), ', '.join(x.get('pages') or []) or 'no page yet'))
        if x.get('taken_out'): lines.append('  Taken out: ' + ' | '.join(x['taken_out'][:6]))
        if x.get('added'): lines.append('  Added: ' + ' | '.join(x['added'][:6]))
    lines += ['Woken by the check itself: ' + '; '.join(_dr.get('woken') or ['nobody (no page quotes these files yet)'])]
elif job == 'quote-check' and row.get('result') == 'heads-up':
    title = 'Quote check %s: some official sites have not been read for 14 days' % day
    lines = [row.get('why', ''), 'Nothing changed on the site. These boxes are simply not being checked until the site lets the checker read it.']
elif job == 'site-seo':
    title = 'Site SEO %s: %d pages with problems' % (day, c.get('issues', 0))
    lines = ['%d pages checked for title, description, canonical, noindex and one h1. Certificate days left: %s.' % (c.get('pages', 0), c.get('cert_days_left'))]
elif job == 'quote-check' and not c.get('changed') and not c.get('gone') and c.get('new_not_on_linked_page'):
    title = 'Quote check %s: %d boxes whose words are not on the page they link' % (day, c.get('new_not_on_linked_page', 0))
    lines = ['%d boxes newly found whose words are in GOV.UK data or a child page, not on the linked page as a visitor sees it. A link may need moving to the right part (a chat job, never automatic).' % c.get('new_not_on_linked_page', 0)]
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
        fr = [r for r in ukwr_ai.SHADOW if r.get('free')]   # 5 Dec 2026: free model shadow run, shown for comparison only
        if summ and fr: lines.append('Free model trial (Groq, comparison only, not checked and not used): ' + ' '.join(fr[-1]['free'].split())[:500])
except Exception as e:
    print('notify: no AI summary', str(e)[:80])
body = '\n\n'.join(lines + [
    'Report: ' + report, 'Run: ' + row.get('run_url', ''),
    # 2 Dec 2026 (owner: "when the first message came to me ... it's being looked into ... be in the first message? So I know it's
    # being worked on"): new findings wake a Claude task straight away (below), so the first message says so; the chat phrase is the backup.
    ('What happens next: for a law change applied on legislation.gov.uk, the build from finding task has been woken to re-quote the old box '
     'from today\'s text and take the amending box off, as one preview for you to merge; for the nidirect item the site and law findings task '
     'has been woken to send you a wording file. If you hear nothing within an hour, say "look at the 30 Nov law changes" in a UKWR chat.' if job == 'law-applied' else
     'What happens next: if a page on the site quotes the file, the build from finding task has been woken to update it from the new document '
     'as a preview for you to merge. If no page quotes it yet, nothing is built: the new document is saved for when one does. '
     'If you hear nothing within an hour, say "look at the download watch" in a UKWR chat.' if job == 'download-watch' else
     # 9 Dec 2026 (the owner's yes): only Site pages wakes the site and law task (below). Site up, Site links and Site SEO wake nobody,
     # and the loose ends sweep closes their issue once the check is OK again, so the first message says exactly that.
     'What happens next: no Claude task is woken for this check. It runs again at its next time (and after every new build), and this '
     'issue closes by itself once the check finds nothing wrong. To have it fixed now, say "look at the site check" in a UKWR chat.' if job in ('site-up', 'site-links', 'site-seo') else
     'What happens next: Claude has been asked to look at this now (the site and law findings task). It fixes what it can as a preview for you to merge, '
     'or sends you a wording file. If you hear nothing within an hour, say "look at the site check" in a UKWR chat.' if job.startswith('site-') else
     'What happens next: Claude has been asked to look at this now (the site and law findings task). Any decision comes to you as a wording file. '
     'If you hear nothing within an hour, say "look at the law box check" in a UKWR chat.' if job == 'law-box-check' else
     'What happens next: Claude has been asked to check these official pages today (the build from finding task). If the words changed it sends you '
     'a preview to merge or a wording file; if nothing changed it closes this as a pass. If you hear nothing within an hour, say "check the dates" in a UKWR chat.' if job == 'dated-lines' else
     'What happens next: Claude has been asked to look at this now (the build from finding task). It checks each change, builds a preview, '
     'gets the independent check and sends you the preview to merge, or a wording file. Nothing is live until you merge. '
     'If you hear nothing within an hour, say "build the %s findings" in a UKWR chat.' % ('page watch' if job == 'govuk-quick' else job.replace('-', ' '))),
    'Close this issue once it is dealt with.'])
# 29 Nov 2026 (audit fix 5): one open issue per check, but a NEW finding is never hidden behind an old open issue.
# Each finding list gets a mark. Same mark as the open issue: nothing sent, nobody woken. Different: added to the open issue
# as a comment (GitHub tells the owner) and the wake step below runs.
PREFIX = {'page-watch': 'Page watch', 'govuk-quick': 'GOV.UK quick check', 'quote-check': 'Quote check', 'site-up': 'Site up', 'site-links': 'Site links',
          'site-seo': 'Site SEO', 'law-box-check': 'Law box check', 'site-pages': 'Site pages', 'whole-passage': 'Whole passage check', 'dated-lines': 'Dates check',
          'law-applied': '30 Nov law changes', 'download-watch': 'Download watch', 'inbox-look': 'Inbox look', 'part-quote-count': 'Part-quote count'}.get(job, job)
try: r
except NameError: r = {}
try:
    rp_ = os.path.join(os.path.dirname(os.path.dirname(row_path)), job, 'report-latest.json')
    r = json.load(open(rp_, encoding='utf-8')) if os.path.exists(rp_) else {}
except Exception: r = {}
if job == 'govuk-quick':
    bc_ = r.get('box_check') or {}; lst = (bc_.get('changed') or []) + (bc_.get('gone') or [])
elif job == 'quote-check':
    lst = (r.get('changed') or []) + (r.get('gone') or []) + (r.get('not_on_linked_page') or []) + (r.get('only_in_child_page') or [])
elif job == 'page-watch':
    lst = [x for x in (r.get('changed') or []) if x.get('boxes_no_longer_on_page')] + (r.get('gone') or [])
else:
    lst = (r.get('new') or r.get('broken') or r.get('pagesBad') or r.get('issues') or [])
if isinstance(lst, list) and lst and isinstance(lst[0], dict):
    sig_src = sorted(str(x.get('url', x.get('page', ''))) + str(x.get('ours', x.get('key', x.get('detail', ''))))[:60]
                     + ('|again:' + str(x['changed_again_since_built']) if x.get('changed_again_since_built') else '') for x in lst)   # 30 Nov 2026: a page that changed again after its fix was built is a NEW mark, so Claude is woken
else:
    sig_src = [row.get('result', ''), row.get('why', ''), json.dumps(c, sort_keys=True)]
sig = hashlib.sha1(json.dumps(sig_src, ensure_ascii=False).encode()).hexdigest()[:10]
# 30 Nov 2026 (owner's yes, review leftover 2): a law box check or site pages run that wakes nobody (baseline) says so, so the
# backup wake in watch the watcher leaves it alone.
if job in ('law-box-check', 'site-pages', 'whole-passage') and c.get('baseline'):
    body = re.sub(r'What happens next: [^\n]*', 'What happens next: this is a baseline run, so no Claude task is woken.', body)
    body += '\n\nBaseline run: no Claude task is woken for these.'
body += '\n\nFindings mark: ' + sig
def gh(path, data=None):
    rq = urllib.request.Request('https://api.github.com/repos/%s%s' % (repo, path), method='POST' if data is not None else 'GET',
        data=json.dumps(data).encode() if data is not None else None,
        headers={'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'], 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(rq, timeout=30) as resp: return json.load(resp)
old_issue = None
try:
    old_issue = next((i for i in gh('/issues?state=open&per_page=50') if (i.get('title') or '').startswith(PREFIX) and not i.get('pull_request')), None)
    if old_issue:
        texts = [old_issue.get('body') or ''] + [cm.get('body') or '' for cm in gh('/issues/%d/comments?per_page=100' % old_issue['number'])]
        if any(('Findings mark: ' + sig) in t for t in texts):
            print('notify: same findings as the open issue, nothing new to send'); sys.exit(0)
except SystemExit:
    raise
except Exception as e:
    print('notify: could not list issues', e)
# 9 Dec 2026 (the owner's yes, "no more surprises"): the dates check found the same dated line twice in one day (06:35, closed
# by Claude as a pass at 06:36; then GitHub's own run turned up at 20:43 and raised it again as a new issue and woke Claude
# again). A dated line is the same finding all day, so when a "Dates check" issue with the SAME findings mark was closed in
# the last 20 hours, nothing is sent and nobody is woken. Only this check: for the others a finding that comes back after
# its issue was closed can mean the fix did not work, and that must be raised.
if job == 'dated-lines' and not old_issue:
    try:
        import datetime as _dt
        _since = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=20)).strftime('%Y-%m-%dT%H:%M:%SZ')
        _tf = os.environ.get('UKWR_NOTIFY_CLOSED')      # tests only: a file holding the closed issues, each with "texts"
        _closed = json.load(open(_tf, encoding='utf-8')) if _tf else gh('/issues?state=closed&per_page=30&since=' + _since)
        for _i in _closed:
            if _i.get('pull_request') or not (_i.get('title') or '').startswith(PREFIX) or str(_i.get('closed_at') or '') < _since: continue
            _texts = _i.get('texts') if _tf else [_i.get('body') or ''] + [cm.get('body') or '' for cm in gh('/issues/%d/comments?per_page=100' % _i['number'])]
            if any(('Findings mark: ' + sig) in t for t in _texts):
                print('notify: same dated line as #%s, closed today: nothing sent, nobody woken' % _i.get('number')); sys.exit(0)
    except SystemExit:
        raise
    except Exception as e:
        print('notify: closed issues not read', str(e)[:80])
try:
    if old_issue:
        gh('/issues/%d/comments' % old_issue['number'], {'body': 'New findings on this run (' + title + ').\n\n' + body})
        print('notify: new findings added to the open issue', old_issue.get('html_url'))
    else:
        print('notify: issue opened', gh('/issues', {'title': title, 'body': body}).get('html_url'))
except Exception as e:
    print('notify: could not open the issue', e)

# 28 Nov 2026 (owner's yes, step 4): wake the Claude task that verifies the finding and opens a preview pull request (it never
# merges). 30 Nov 2026: the Chat task "UKWR build from GitHub finding" cannot take an API trigger, so the owner made a Claude
# Code task "UKWR build from GitHub finding (API)" with one, and put its link and token in the repo secrets ROUTINE_FIRE_URL and
# ROUTINE_FIRE_TOKEN himself. Only NEW findings get here (same findings mark as the open issue stops above), so one change
# wakes Claude once. One try only: the endpoint has no idempotency key, so a retry could start two sessions.
tok = os.environ.get('ROUTINE_FIRE_TOKEN', '').strip()
fire_url = os.environ.get('ROUTINE_FIRE_URL', '').strip()
if not fire_url.startswith('https://api.anthropic.com/v1/claude_code/routines/'):
    tok = ''
if tok and job in ('page-watch', 'govuk-quick', 'quote-check', 'whole-passage', 'dated-lines') and row.get('result') == 'findings' and (c.get('changed') or c.get('gone') or c.get('with_lost_boxes')):
    wake = urllib.request.Request(fire_url, method='POST',
        data=json.dumps({'text': '%s found something: %s. Job: %s. Run: %s. Report: status branch %s/report-latest.json (also %s). Findings mark: %s' % (
            PREFIX, title, job, row.get('run_url', ''), job, row.get('report', ''), sig)}).encode(),
        headers={'Authorization': 'Bearer ' + tok, 'anthropic-version': '2026-10-21', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(wake, timeout=30) as r:
            print('notify: Claude woken', json.load(r).get('claude_code_session_url', ''))
    except Exception as e:
        print('notify: could not wake Claude', str(e)[:120])
elif job in ('page-watch', 'govuk-quick', 'quote-check', 'whole-passage', 'dated-lines'):
    print('notify: no ROUTINE_FIRE_URL / ROUTINE_FIRE_TOKEN secrets (or no new findings), Claude not woken')

# 30 Nov 2026 (owner's yes): the law box check and the site pages check wake their own Claude Code task "UKWR site and law
# findings (API)" (secrets ROUTINE_C_URL, ROUTINE_C_TOKEN). It fixes dead links as a preview and puts every decision in one
# wording file issue; it never builds a law box change. Same rules: new findings only, one try.
tok_c = os.environ.get('ROUTINE_C_TOKEN', '').strip()
url_c = os.environ.get('ROUTINE_C_URL', '').strip()
# 5 Dec 2026 (phone-first plan part 7a): the 30 Nov law changes check wakes Claude itself (task A for an applied law change,
# task C for the nidirect item), from tools/ukwr-law-applied.py, for NEW states only. This script only opens its issue.
if job in ('law-box-check', 'site-pages'):
    if tok_c and url_c.startswith('https://api.anthropic.com/v1/claude_code/routines/') and row.get('result') == 'findings' and not c.get('baseline'):
        wake_c = urllib.request.Request(url_c, method='POST',
            data=json.dumps({'text': '%s found something new: %s. Job: %s. Run: %s. Report: status branch %s/report-latest.json (also %s). Findings mark: %s' % (
                PREFIX, title, job, row.get('run_url', ''), job, row.get('report', ''), sig)}).encode(),
            headers={'Authorization': 'Bearer ' + tok_c, 'anthropic-version': '2026-10-21', 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(wake_c, timeout=30) as r:
                print('notify: site and law task woken', json.load(r).get('claude_code_session_url', ''))
        except Exception as e:
            print('notify: could not wake the site and law task', str(e)[:120])
    else:
        print('notify: site and law task not woken (no secrets, baseline run or no findings)')
