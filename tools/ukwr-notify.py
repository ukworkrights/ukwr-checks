#!/usr/bin/env python3
"""UKWR notify (28 Nov 2026). Opens a GitHub issue when a check script finds something, so GitHub tells the owner
(GitHub app or email). A message to the owner only: nothing is sent to anyone else.
Stand-in until the website management page sends its own phone notifications (automation plan step 3).
Usage: ukwr-notify.py JOB STATUS_ROW_JSON
Opens an issue only for result "findings". Failed or broken runs go red, and GitHub emails about those itself.
Needs GITHUB_TOKEN and GITHUB_REPOSITORY. Never fails the run (exit 0 always)."""
import sys, os, json, hashlib, re
# 10 Dec 2026 (single source plan step 3a): the title prefix, who is woken and the "What happens next" words come from the one
# list of checks, tools/ukwr-checks-registry.json (read through tools/ukwr_registry.py).
# 10 Dec 2026 (single source plan step 4, D6): the check says what it found, this script only says it. Each check writes a
# "notice" block in its own report.json (tools/ukwr_notice.py: the title, the lines, the lists the findings mark is made
# from); there is no branch per check here any more. GitHub is called through tools/ukwr_gh.py.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ukwr_registry, ukwr_notice
from ukwr_gh import gh

job, row_path = sys.argv[1], sys.argv[2]
try:
    row = json.load(open(row_path, encoding='utf-8'))
except Exception as e:
    print('notify: no status row', e); sys.exit(0)
PREFIX = ukwr_registry.prefix(job)      # 10 Dec 2026: the registry's "prefix" (the job id for a job it does not know)
# 7 Dec 2026 (owner's yes): a quote check RE-CHECK after a fix went live (tools/ukwr-quote-recheck.py) wakes nobody: its
# findings were sent when the full run found them. When nothing is left flagged it closes the open "Quote check" issue.
if row.get('recheck'):
    c_ = row.get('counts', {})
    if c_.get('changed') or c_.get('gone') or row.get('result') in ('failed', 'check looks broken'):
        print('notify: re-check, %s still flagged: nobody woken (already sent)' % ((c_.get('changed') or 0) + (c_.get('gone') or 0))); sys.exit(0)
    try:
        for i in gh('/issues?state=open&per_page=50'):
            if (i.get('title') or '').startswith(PREFIX) and not i.get('pull_request'):
                gh('/issues/%d/comments' % i['number'], {'body': row.get('why', 'Re-checked after the fix went live: all clear.') + '\n\nClosed by the re-check: ' + row.get('run_url', '')})
                gh('/issues/%d' % i['number'], {'state': 'closed'}, 'PATCH')
                print('notify: re-check all clear, closed', i.get('html_url'))
    except Exception as e:
        print('notify: re-check all clear, issue not closed', str(e)[:80])
    sys.exit(0)
# A heads-up raises an issue only for a check with heads-up words in the registry ("next_heads_up": the quote check).
heads_up = row.get('result') == 'heads-up'
if row.get('result') not in ('findings', 'heads-up') or (heads_up and not (ukwr_registry.check(job) or {}).get('next_heads_up')):
    print('notify: nothing to send (%s)' % row.get('result')); sys.exit(0)
# 5 Dec 2026 (phone-first plan parts 5 and 7b): the inbox look wakes its own Claude task and the part-quote count is a count;
# neither opens an issue (the Checks tab shows their row and its "why").
if ukwr_registry.check(job) and not ukwr_registry.check(job)['issue']:   # registry "issue": false (inbox look, part-quote count, free second check: shadow only, nobody is told)
    print('notify: %s raises no issue (%s)' % (job, row.get('why', '')[:100])); sys.exit(0)
c = row.get('counts', {})
repo = os.environ['GITHUB_REPOSITORY']
report = 'https://github.com/%s/blob/status/%s' % (repo, row['report']) if row.get('report') else ''
try:
    rp = os.path.join(os.path.dirname(os.path.dirname(row_path)), job, 'report-latest.json')
    r = json.load(open(rp, encoding='utf-8')) if os.path.exists(rp) else {}
except Exception:
    r = {}
notice = r.get('notice') if isinstance(r, dict) else None
if notice:
    title, lines = ukwr_notice.render(notice, row, PREFIX)
else:
    # a report written before its check wrote a notice (or a check that writes none): a plain issue from the row
    print('notify: no notice in the report, plain issue')
    title, lines = '%s %s: %s' % (PREFIX, row['ran_at'][:10], row.get('why') or row.get('result')), [row.get('why', '')]
    notice = {'mark': {'first': ['new', 'broken', 'pagesBad', 'issues']}}
# 28 Nov 2026 (owner's yes): a one-line plain-English summary of what changed, written by a small AI model with the owner's
# API credit (repo secret ANTHROPIC_API_KEY). No key or any error: no summary, the issue is the same as before.
try:
    import ukwr_ai
    items = ukwr_notice.summary_items(notice, r)
    gone = [g.get('url') for g in (r.get('gone') or (r.get('box_check') or {}).get('gone') or [])][:5]
    if items or gone:
        summ = ukwr_ai.ask('These are findings from an automatic check of official UK government pages quoted word for word on a rights website. '
            'In at most 2 short plain-English sentences, say what changed on the official pages (for example a new rate, a reworded sentence, a page moved). '
            'No advice, no guesses beyond what is shown.\n\n' + json.dumps({'changed': items, 'pages_gone': gone}, ensure_ascii=False)[:12000], 200)
        if summ: lines.insert(0, 'In short: ' + summ)
        fr = [x for x in ukwr_ai.SHADOW if x.get('free')]   # 5 Dec 2026: free model shadow run, shown for comparison only
        if summ and fr: lines.append('Free model trial (Groq, comparison only, not checked and not used): ' + ' '.join(fr[-1]['free'].split())[:500])
except Exception as e:
    print('notify: no AI summary', str(e)[:80])
body = '\n\n'.join(lines + [
    'Report: ' + report, 'Run: ' + row.get('run_url', ''),
    # 2 Dec 2026 (owner: "when the first message came to me ... it's being looked into ... be in the first message? So I know it's
    # being worked on"): new findings wake a Claude task straight away (below), so the first message says so; the chat phrase is the backup.
    # 9 Dec 2026 (the owner's yes): only Site pages wakes the site and law task. Site up, Site links and Site SEO wake nobody, and the
    # loose ends sweep closes their issue once the check is OK again, so the first message says exactly that.
    # 10 Dec 2026 (single source plan step 3a): the words are the registry's "next" for the check ("next_heads_up" for the quote
    # check's 14-day heads-up, which wakes nobody), the same list the Checks tab reads.
    ukwr_registry.next_words(job, heads_up=heads_up),
    'Close this issue once it is dealt with.'])
# 29 Nov 2026 (audit fix 5): one open issue per check, but a NEW finding is never hidden behind an old open issue.
# Each finding list gets a mark. Same mark as the open issue: nothing sent, nobody woken. Different: added to the open issue
# as a comment (GitHub tells the owner) and the wake step below runs.
# 10 Dec 2026 (single source plan step 4): the lists the mark is made from are the check's own (its notice "mark").
lst = ukwr_notice.mark_items(notice, r)
if isinstance(lst, list) and lst and isinstance(lst[0], dict):
    sig_src = sorted(str(x.get('url', x.get('page', ''))) + str(x.get('ours', x.get('key', x.get('detail', ''))))[:60]
                     + ('|again:' + str(x['changed_again_since_built']) if x.get('changed_again_since_built') else '') for x in lst)   # 30 Nov 2026: a page that changed again after its fix was built is a NEW mark, so Claude is woken
else:
    sig_src = [row.get('result', ''), row.get('why', ''), json.dumps(c, sort_keys=True)]
sig = hashlib.sha1(json.dumps(sig_src, ensure_ascii=False).encode()).hexdigest()[:10]
# 30 Nov 2026 (owner's yes, review leftover 2): a law box check or site pages run that wakes nobody (baseline) says so, so the
# backup wake leaves it alone (the loose ends sweep's chase since 10 Dec 2026; watch the watcher before).
if ukwr_registry.has_baseline(job) and c.get('baseline'):      # registry "baseline": law box check, site pages, whole passage
    body = re.sub(r'What happens next: [^\n]*', lambda _m: ukwr_registry.notify_word('baseline_next'), body)
    body += '\n\n' + ukwr_registry.notify_word('baseline_line')
body += '\n\nFindings mark: ' + sig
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
# again). A check whose notice says "quiet_closed_hours" (the dates check: 20) sends nothing and wakes nobody when an issue of
# its own with the SAME findings mark was closed within those hours. For the other checks a finding that comes back after its
# issue was closed can mean the fix did not work, and that must be raised.
quiet_h = notice.get('quiet_closed_hours')
if quiet_h and not old_issue:
    try:
        import datetime as _dt
        _since = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=quiet_h)).strftime('%Y-%m-%dT%H:%M:%SZ')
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
# 10 Dec 2026 (single source plan step 2): every wake goes through tools/ukwr_wake.py (one copy of the address check,
# the headers, the API version and the one-try rule).
# 10 Dec 2026 (single source plan step 3a): which checks wake task A or C here is the registry's "wakes" with "woken_by": "notify".
import ukwr_wake
WAKES_A = ukwr_registry.wakers('A', 'notify'); WAKES_C = ukwr_registry.wakers('C', 'notify')
if ukwr_wake.ready('A') and job in WAKES_A and row.get('result') == 'findings' and (c.get('changed') or c.get('gone') or c.get('with_lost_boxes')):
    w = ukwr_wake.wake('A', '%s found something: %s. Job: %s. Run: %s. Report: status branch %s/report-latest.json (also %s). Findings mark: %s' % (
        PREFIX, title, job, row.get('run_url', ''), job, row.get('report', ''), sig))
    print('notify: Claude woken', w['session']) if w['ok'] else print('notify: could not wake Claude', w['why'])
elif job in WAKES_A:
    print('notify: no ROUTINE_FIRE_URL / ROUTINE_FIRE_TOKEN secrets (or no new findings), Claude not woken')

# 30 Nov 2026 (owner's yes): the law box check and the site pages check wake their own Claude Code task "UKWR site and law
# findings (API)" (secrets ROUTINE_C_URL, ROUTINE_C_TOKEN). It fixes dead links as a preview and puts every decision in one
# wording file issue; it never builds a law box change. Same rules: new findings only, one try.
# 5 Dec 2026 (phone-first plan part 7a): the 30 Nov law changes check wakes Claude itself (task A for an applied law change,
# task C for the nidirect item), from tools/ukwr-law-applied.py, for NEW states only. This script only opens its issue.
if job in WAKES_C:
    if ukwr_wake.ready('C') and row.get('result') == 'findings' and not c.get('baseline'):
        w = ukwr_wake.wake('C', '%s found something new: %s. Job: %s. Run: %s. Report: status branch %s/report-latest.json (also %s). Findings mark: %s' % (
            PREFIX, title, job, row.get('run_url', ''), job, row.get('report', ''), sig))
        print('notify: site and law task woken', w['session']) if w['ok'] else print('notify: could not wake the site and law task', w['why'])
    else:
        print('notify: site and law task not woken (no secrets, baseline run or no findings)')
