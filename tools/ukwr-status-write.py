#!/usr/bin/env python3
"""UKWR status writer (28 Nov 2026). Used by the GitHub Actions checks (page watch, guidance quote check).
Writes one "I ran" row for a job into a checkout of the "status" branch, plus the job's report files.
Never touches main. Never publishes anything. Prints one line.

Usage: ukwr-status-write.py JOB OUT_DIR STATUS_DIR EXIT_CODE RUN_URL DUE_DAYS SCRIPT_FINGERPRINT

JOB          page-watch | quote-check | govuk-quick | coming-up | dated-lines | site-up | site-links | site-seo | law-box-check | site-pages | whole-passage
             | inbox-look | law-applied | part-quote-count | download-watch (5 Dec 2026: these write result, why and counts into report.json themselves)
OUT_DIR      the folder the check wrote report.json (and fingerprints.json.gz) into
STATUS_DIR   a checkout of the status branch
EXIT_CODE    the check script's exit code
RUN_URL      link to this GitHub Actions run
DUE_DAYS     days until the job is due again (7 for weekly; +1 day grace is added)
Exit code: 0 = ran (with or without findings), 1 = the check failed or looks broken (so GitHub marks the run red).
"""
import sys, os, re, json, gzip, shutil, datetime, glob
# 10 Dec 2026 (single source plan step 3a): which checks are carried, use the waiting list, write their own result or keep
# state.json comes from the one list of checks, tools/ukwr-checks-registry.json (flags "carry", "waiting_list", "self_report",
# "keeps_state"), not from lists typed here. The per-check branches below stay until single source plan step 4.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ukwr_registry

job, out, st, rc, run_url, due_days, fpr = sys.argv[1:8]
rc = int(rc); due_days = float(due_days)   # days; may be a fraction for hourly jobs
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
try:
    from zoneinfo import ZoneInfo
    london = now.astimezone(ZoneInfo('Europe/London')).strftime('%Y-%m-%d %H:%M')
except Exception:
    london = ''
today = now.strftime('%Y-%m-%d')
rep_path = os.path.join(out, 'report.json')
rep = json.load(open(rep_path, encoding='utf-8')) if os.path.exists(rep_path) else None

# 30 Nov 2026 (owner's yes, the gap fix): the GOV.UK quick check (hourly) and the page watch (daily) only look at what
# changed since their last run, so a finding used to vanish at the next run, before the build task had seen it. Now an
# unfixed finding is CARRIED: it stays in this run's report (marked "carried") until the check's alert issue is closed
# (dealt with, or closed by the merged preview) or it is 3 days old. The findings mark in ukwr-notify.py stays the same for
# carried findings, so nobody is woken twice for the same change.
CARRY = ukwr_registry.carry()      # {id: issue title prefix}: the GOV.UK quick check and the page watch
def _items(j, r):
    if j == 'govuk-quick':
        b = r.get('box_check') or {}
        return [('changed', x) for x in (b.get('changed') or [])] + [('gone', x) for x in (b.get('gone') or [])]
    return [('changed', x) for x in (r.get('changed') or []) if x.get('boxes_no_longer_on_page')] + [('gone', x) for x in (r.get('gone') or [])]
def _key(kind, x):
    return kind + '|' + str(x.get('url', '')) + '|' + str(x.get('ours', x.get('first', '')))[:80] + '|' + json.dumps(x.get('boxes_no_longer_on_page', ''), ensure_ascii=False)[:80]
def _alert_open(prefix):
    tok = os.environ.get('GITHUB_TOKEN', ''); repo = os.environ.get('GITHUB_REPOSITORY', '')
    if not tok or not repo: return True          # cannot tell: keep (the 3-day limit still applies)
    try:
        import urllib.request
        rq = urllib.request.Request('https://api.github.com/repos/%s/issues?state=open&per_page=50' % repo,
                                    headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json', 'User-Agent': 'UKWorkRightsChecker'})
        with urllib.request.urlopen(rq, timeout=20) as f:
            return any((i.get('title') or '').startswith(prefix) and not i.get('pull_request') for i in json.load(f))
    except Exception:
        return True
carried_n = 0
if job in CARRY and rep is not None and rc == 0 and not rep.get('baseline'):
    cp_ = os.path.join(st, job, 'open-findings.json')
    try: prev = json.load(open(cp_, encoding='utf-8')).get('items', [])
    except Exception: prev = []
    cur = {_key(k, x): (k, x) for k, x in _items(job, rep)}
    keep = []
    if prev and _alert_open(CARRY[job]):
        for p in prev:
            age = (now - datetime.datetime.fromisoformat(p['first_seen'])).total_seconds() / 3600
            if p['key'] not in cur and age < 72:
                keep.append(p)
    if job == 'govuk-quick':
        if keep and not isinstance(rep.get('box_check'), dict): rep['box_check'] = {'checked': 0, 'ok': 0, 'changed': [], 'gone': [], 'unread': []}
        for p in keep:
            rep['box_check'].setdefault(p['kind'], []).append(dict(p['item'], carried=p['first_seen']))
            rep['changed'].append({'url': p['item'].get('url', ''), 'carried': p['first_seen']})
    else:
        for p in keep:
            rep.setdefault(p['kind'], []).append(dict(p['item'], carried=p['first_seen']))
    carried_n = len(keep)
    rep['carried'] = carried_n
    old_first = {p['key']: p['first_seen'] for p in prev}
    items = [{'key': k, 'kind': kx, 'item': x, 'first_seen': old_first.get(k, now.isoformat()), 'run_url': run_url} for k, (kx, x) in cur.items()]
    items += keep
    os.makedirs(os.path.join(st, job), exist_ok=True)
    json.dump({'updated': now.isoformat(), 'items': items}, open(cp_, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(rep, open(rep_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# 30 Nov 2026 (owner's yes): the WAITING LIST. Claude tasks add every change they have built into the waiting preview to
# waiting/waiting.json on this branch (ukwr-auto-publish 3c). Until the owner merges it, the live site still has the old words,
# so these checks would keep finding the same change. A finding on that list is moved to rep['waiting'] (shown as "built,
# waiting for you to publish"): it is not a finding, wakes nobody and opens no issue. Entries the owner turned down (closed
# the preview without merging) are moved to rep['turned_down'] the same way. EXCEPT: when the GOV.UK quick check or the page
# watch sees the page change AGAIN after the change was built (a fresh, not carried, finding), it stays a finding, so the
# waiting preview gets the newest words. Entries older than 30 days are dropped.
WAIT_JOBS = tuple(ukwr_registry.ids('waiting_list'))      # the GOV.UK quick check, the page watch and the quote check
waiting_n = 0; turned_n = 0; waiting_builds = []
if job in WAIT_JOBS and rep is not None and rc == 0 and not rep.get('baseline'):
    wp = os.path.join(st, 'waiting', 'waiting.json')
    try: wl = json.load(open(wp, encoding='utf-8')).get('items', [])
    except Exception: wl = []
    cutoff = (now - datetime.timedelta(days=90)).isoformat()   # 90 days: a long absence must not drop a waiting change
    wl = [e for e in wl if str(e.get('added', '')) >= cutoff]
    import re as _re
    def _n(t): return _re.sub(r'\s+', ' ', _re.sub(r'[\u2018\u2019\u201c\u201d"\']', '', str(t or ''))).strip().lower()
    def _u(u): return str(u or '').split('#')[0].rstrip('/').lower()
    def _same_start(a, b):
        a, b = _n(a), _n(b); L = min(40, len(a), len(b))
        return L >= 15 and a[:L] == b[:L]
    def _box_match(url, guide, first):
        for e in wl:
            if _u(e.get('url')) == _u(url) and (not e.get('guide') or e.get('guide') == guide) and \
               e.get('first') and _same_start(first, e.get('first')):
                return e
        return None
    def _gone_match(url):
        return next((e for e in wl if _u(e.get('url')) == _u(url) and e.get('kind') in ('gone', 'link')), None)
    def _which(x, kind):
        if job == 'page-watch' and kind == 'changed':
            hits = [_box_match(x.get('url'), lb[0], lb[1]) for lb in x.get('boxes_no_longer_on_page') or []]
            return hits[0] if hits and all(hits) else None
        if kind == 'gone':
            return _gone_match(x.get('url'))
        return _box_match(x.get('url'), x.get('guide'), x.get('first'))
    def _split(lst, kind):
        keep_, moved = [], []
        for x in lst or []:
            e = _which(x, kind)
            fresh_again = job in ('govuk-quick', 'page-watch') and not x.get('carried')
            if e and not fresh_again:
                moved.append(dict(x, waiting_pr=e.get('pr'), waiting_build=e.get('build'), waiting_status=e.get('status', 'waiting')))
            else:
                if e: x = dict(x, changed_again_since_built=e.get('build'))
                keep_.append(x)
        return keep_, moved
    moved_all = []
    if job == 'govuk-quick':
        bc_ = rep.get('box_check') or {}
        if isinstance(bc_, dict) and not bc_.get('error'):
            for k in ('changed', 'gone'):
                bc_[k], mv = _split(bc_.get(k), k); moved_all += mv
    elif job == 'quote-check':
        for k in ('changed', 'gone'):
            rep[k], mv = _split(rep.get(k), k); moved_all += mv
    else:
        lost = [x for x in rep.get('changed') or [] if x.get('boxes_no_longer_on_page')]
        other = [x for x in rep.get('changed') or [] if not x.get('boxes_no_longer_on_page')]
        lost, mv = _split(lost, 'changed'); moved_all += mv
        for x in mv: x['boxes_no_longer_on_page_waiting'] = x.pop('boxes_no_longer_on_page')
        rep['changed'] = lost + other + mv
        rep['gone'], mv = _split(rep.get('gone'), 'gone'); moved_all += mv
    rep['waiting'] = [x for x in moved_all if x.get('waiting_status') != 'turned-down']
    rep['turned_down'] = [x for x in moved_all if x.get('waiting_status') == 'turned-down']
    waiting_n = len(rep['waiting']); turned_n = len(rep['turned_down'])
    waiting_builds = sorted({str(x.get('waiting_build')) for x in rep['waiting'] if x.get('waiting_build')})
    if job == 'govuk-quick' and not ((rep.get('box_check') or {}).get('changed') or (rep.get('box_check') or {}).get('gone')) and moved_all:
        rep['changed'] = [c for c in rep.get('changed') or [] if not c.get('carried')]   # nothing left to report for carried pages
    os.makedirs(os.path.dirname(wp), exist_ok=True)
    json.dump({'updated': now.isoformat(), 'items': wl}, open(wp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(rep, open(rep_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

counts = {}; result = 'ok'; why = ''
if rep is None or rc != 0:
    result = 'failed'; why = 'script exit code %d, report %s' % (rc, 'missing' if rep is None else 'written')
    # 6 Dec 2026 (owner's yes): a workflow can say in plain words why the check never ran (the script's lock code did not match:
    # page watch stopped that way for a day and its row went on saying OK). Only used for a failed run.
    if os.environ.get('UKWR_FAIL_WHY', '').strip(): why = os.environ['UKWR_FAIL_WHY'].strip()[:400]
elif job == 'page-watch':
    counts = {'pages': rep['pages'], 'read': rep['read'], 'changed': len(rep['changed']),
              'with_lost_boxes': sum(1 for c in rep['changed'] if c.get('boxes_no_longer_on_page')),
              'gone': len(rep['gone']), 'unread': len(rep['unread']), 'new_pages': len(rep['new_pages']),
              'baseline': rep['baseline']}
    if rep['read'] < 3500 or len(rep['changed']) > 400:
        result = 'check looks broken'; why = 'read under 3,500 or more than 400 changed (same floor as the Claude task)'
    elif rep['baseline']:
        result = 'baseline'
    elif any(c.get('boxes_no_longer_on_page') for c in rep['changed']) or rep['gone']:
        # 28 Nov 2026 (owner: only trigger work when a page has really changed for us): a finding only when one of OUR quoted
        # boxes is no longer on its page, or a page has gone. Other edits (dates, menus, new paragraphs) stay in the report
        # for Claude's weekly look and the side-by-side, without a buzz.
        result = 'findings'
elif job == 'govuk-quick':
    bc = rep.get('box_check') or {}
    counts = {'govuk_changes_seen': rep['seen'], 'our_pages_changed': len(rep['changed']), 'since': rep['since'], 'until': rep['until'], 'our_govuk_pages': rep.get('ourGovukPages', 0),
              'boxes_checked': bc.get('checked', 0), 'changed': len(bc.get('changed', [])), 'gone': len(bc.get('gone', []))}
    # v2 (28 Nov 2026): a GOV.UK change is only a finding when one of our quoted boxes no longer matches, or the page has gone.
    # If the box check could not run, it is a finding, so a real change is never missed.
    if rep['changed'] and (bc.get('error') or not bc or bc.get('changed') or bc.get('gone')):
        result = 'findings'
        if bc.get('error'): why = bc['error']
elif job == 'site-up':
    counts = {'pages': len(rep['pages']), 'failed_now': len(rep['failed']), 'slowest_ms': rep['slowestMs'], 'live_build': rep.get('liveBuild', ''), 'pages_tested': len(rep['pages'])}
    if rep['down']:      # checked first: when the site is down its sitemap is down too (review 29 Nov 2026)
        result = 'findings'; why = 'down twice in a row: ' + ', '.join(rep['failed'])[:200]
    elif len(rep['pages']) < 4:
        result = 'check looks broken'; why = 'only %d pages tested' % len(rep['pages'])
elif job == 'site-links':
    counts = {'pages': rep['pages'], 'pages_bad': len(rep['pagesBad']), 'links_checked': rep['linksChecked'], 'pdfs_checked': rep['pdfsChecked'],
              'broken': len(rep['broken']), 'broken_pdfs': len(rep['brokenPdfs']), 'changed': len(rep['pagesBad']) + len(rep['broken'])}
    if rep['pages'] < 100:
        result = 'check looks broken'; why = 'fewer than 100 pages in the sitemap'
    elif rep['pagesBad'] or rep['broken']:
        result = 'findings'
elif job == 'site-seo':
    counts = {'pages': rep['pages'], 'issues': rep['issueCount'], 'cert_days_left': rep.get('certDaysLeft'), 'changed': rep['issueCount']}
    if rep.get('certDaysLeft') is not None and rep['certDaysLeft'] < 21:
        result = 'findings'; why = 'security certificate has %s days left' % rep['certDaysLeft']
    elif rep['issueCount']:
        result = 'findings'
elif job == 'coming-up':
    counts = {'items': len(rep['items']), 'new_7d': rep['new_7d'], 'added_today': rep['added_today'],
              'sources_failed': rep['sources_failed'], 'sources_total': rep['sources_total']}
    au = rep.get('ai_usage') or {}
    counts.update(ai_calls=au.get('calls', 0), ai_input_tokens=au.get('input_tokens', 0), ai_output_tokens=au.get('output_tokens', 0), ai_dropped=rep.get('ai_dropped', 0), ai_credit_low=bool(au.get('credit_low')))
    if au.get('credit_low'):
        result = 'check looks broken'; why = 'Claude API credit has run out: top it up at console.anthropic.com (Billing). The list still works without the AI step.'
    # A heads-up list only: never a finding. Mondays with new items get "heads-up" (one Monday alert on the Checks tab).
    if result == 'check looks broken':
        pass
    elif rep['sources_failed'] * 2 > rep['sources_total']:
        result = 'check looks broken'; why = 'more than half the official lists could not be read'
    elif now.weekday() == 0 and rep['new_7d']:
        result = 'heads-up'
elif job == 'dated-lines':
    # 2 Dec 2026 (owner's yes, dated lines plan D1 D2): every date in a quote box that is today or later. A finding only on the day
    # (or for a date a missed run never reached): the build from finding task is woken to check those official pages today.
    counts = dict(rep.get('counts') or {})
    if counts.get('guides', 0) < 100 or counts.get('boxes', 0) < 5000:
        result = 'check looks broken'; why = 'fewer than 100 guides or 5,000 boxes read'
    elif rep.get('due'):
        result = 'findings'
        why = '%d dated line%s in our quote boxes reached today' % (len(rep['due']), '' if len(rep['due']) == 1 else 's')
    elif counts.get('next'):
        why = 'next date %s; %d in the next 7 days' % (counts['next'], counts.get('next_7_days', 0))
elif job == 'law-box-check':
    counts = {'boxes': rep['boxes'], 'links': rep['links'], 'checked_tonight': rep['checked_tonight'], 'requests': rep['requests'],
              'left_this_round': rep['left_this_round'], 'open': rep['open'], 'changed': rep['new_count'], 'kinds': rep['kinds'], 'baseline': rep['baseline']}
    if rep['boxes'] < 10000:
        result = 'check looks broken'; why = 'fewer than 10,000 law boxes found'
    else:
        if rep.get('stopped'): why = rep['stopped']          # stopped politely for the night: still "ok", it carries on tomorrow
        if rep['baseline']: result = 'baseline'
        elif rep['new_count']: result = 'findings'
elif job == 'site-pages':
    counts = {'pages': rep['pages'], 'guides': rep['guides'], 'open': rep['open'], 'changed': rep['new_count'], 'kinds': rep['kinds'],
              'nation_mix_sections': rep['nation_mix_sections'], 'help_links': rep['help_links'], 'help_unread': rep['help_unread'], 'baseline': rep['baseline']}
    if rep['pages'] < 100: result = 'check looks broken'; why = 'fewer than 100 pages read'
    elif rep['baseline']: result = 'baseline'
    elif rep['new_count']: result = 'findings'
elif job == 'whole-passage':
    # 1 Dec 2026 (owner's yes): weekly scan of every guide box for official words left out. NEW = a finding whose key was not
    # in last week's report. Long lists (owner's exception) are counted but never new. First run on the status branch = baseline.
    prev_p = os.path.join(st, 'whole-passage', 'report-latest.json')
    baseline = not os.path.exists(prev_p)
    prev = {}
    if not baseline:
        try: prev = json.load(open(prev_p, encoding='utf-8'))
        except Exception: prev = {}
    prev_keys = {x.get('key') for x in (prev.get('list') or []) + (prev.get('paragraph') or [])}
    cur = [dict(x, kind='list') for x in rep.get('list', []) if not x.get('long_list')] + [dict(x, kind='paragraph') for x in rep.get('paragraph', [])]
    new = [] if baseline else [x for x in cur if x.get('key') not in prev_keys]
    rep['new'] = new; rep['baseline'] = baseline
    json.dump(rep, open(rep_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    counts = {'headings': rep.get('headings', 0), 'complete': rep.get('complete', 0),
              'lists': sum(1 for x in rep.get('list', []) if not x.get('long_list')),
              'long_lists': sum(1 for x in rep.get('list', []) if x.get('long_list')),
              'paragraphs': len(rep.get('paragraph', [])), 'unread': rep.get('unread', 0),
              'changed': len(new), 'baseline': baseline}
    if counts['headings'] < 5000: result = 'check looks broken'; why = 'fewer than 5,000 guide headings checked'
    elif baseline: result = 'baseline'
    elif new: result = 'findings'
elif job in ukwr_registry.ids('self_report'):   # registry "self_report": inbox look, 30 Nov law changes, part-quote count, download watch, free second check (5 Dec 2026, shadow, a count only)
    # 5 Dec 2026 (owner's yes, phone-first plan parts 5 and 7): these looks decide their own result (they know whether a Claude
    # task was woken, whether a law change has been applied, or that a count is only a count) and write result, why and counts
    # into report.json. "failed" and "check looks broken" turn the run red like any other check.
    counts = dict(rep.get('counts') or {})
    result = rep.get('result') or 'ok'
    if result not in ('ok', 'findings', 'failed', 'check looks broken', 'heads-up', 'baseline'): result = 'ok'
    why = str(rep.get('why') or '')[:300]
elif job == 'quote-check':
    counts = {'boxes': rep['boxes'], 'source_pages': rep['urls'], 'checked': rep['checked'], 'ok': rep['ok'],
              'changed': len(rep['changed']), 'changed_pages': len({c['url'] for c in rep['changed']}),
              'gone': len(rep['gone']), 'unread': len(rep['unread']),
              'unread_boxes': sum(u['boxes'] for u in rep['unread'])}
    # v3 (29 Nov 2026): boxes whose words are not on the linked page as a visitor sees it. Report only for the first 2 runs that
    # have the list (so the size is seen); after that a box NEW to the list is a finding.
    nolp = rep.get('not_on_linked_page') or []; child = rep.get('only_in_child_page') or []
    counts.update(not_on_linked_page=len(nolp), only_in_child_page=len(child))
    keyf = lambda x: x['guide'] + '|' + x['url'] + '|' + x['ours'][:40]
    prev_lists = 0; prev_keys = set()
    cp = os.path.join(st, 'quote-check', 'where-runs.json')   # its own counter: runs.jsonl keeps only about a week of rows
    try: prev_lists = int(json.load(open(cp, encoding='utf-8')).get('runs', 0))
    except Exception: prev_lists = 0
    try:
        pr = json.load(open(os.path.join(st, 'quote-check', 'report-latest.json'), encoding='utf-8'))
        prev_keys = {keyf(x) for x in (pr.get('not_on_linked_page') or []) + (pr.get('only_in_child_page') or [])}
    except Exception: pass
    new_where = [x for x in nolp + child if keyf(x) not in prev_keys] if prev_lists >= 2 else []
    counts['new_not_on_linked_page'] = len(new_where)
    # 29 Nov 2026: a host that could not be read for 14 days running gets one heads-up (it used to be only a number).
    hosts_now = {}
    for u in rep['unread']:
        h = u['url'].split('/')[2]; hosts_now[h] = hosts_now.get(h, 0) + u['boxes']
    hp = os.path.join(st, 'quote-check', 'unread-hosts.json')
    try: hosts = json.load(open(hp, encoding='utf-8'))
    except Exception: hosts = {}
    hosts = {h: v for h, v in hosts.items() if h in hosts_now}
    for h, n in hosts_now.items():
        v = hosts.setdefault(h, {'since': today, 'told': False}); v['boxes'] = n
    long_unread = [(h, v) for h, v in hosts.items() if not v['told'] and v['boxes'] >= 5 and (now.date() - datetime.date.fromisoformat(v['since'])).days >= 14]
    os.makedirs(os.path.join(st, 'quote-check'), exist_ok=True)
    if rep['checked'] < 35000 or len(rep['changed']) > 600:
        result = 'check looks broken'; why = 'checked under 35,000 or more than 600 flagged (same floor as the Claude task)'
    elif rep['changed'] or rep['gone'] or new_where:
        result = 'findings'
        if new_where: why = '%d boxes newly found whose words are not on the linked page as shown' % len(new_where)
    elif long_unread:
        result = 'heads-up'
        why = '; '.join('%d boxes on %s have not been checked since %s' % (v['boxes'], h, v['since']) for h, v in long_unread)[:300]
        for h, v in long_unread: v['told'] = True
    json.dump(hosts, open(hp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if 'not_on_linked_page' in rep and result != 'check looks broken':
        json.dump({'runs': prev_lists + 1}, open(cp, 'w', encoding='utf-8'))

if job in CARRY and rep is not None: counts['carried'] = carried_n
if job in WAIT_JOBS and rep is not None:
    counts['waiting'] = waiting_n; counts['turned_down'] = turned_n
    if waiting_n and result in ('ok',):
        why = (why + ' ' if why else '') + '%d built, waiting for you to publish (%s).' % (waiting_n, ', '.join(waiting_builds) or 'preview')
# 7 Dec 2026 (owner's yes): the quote check notes which live build it read, and a RE-CHECK after a fix (only the flagged
# sources, tools/ukwr-quote-recheck.py) says so, keeps the full run's "due again by" and its time (the slot guard reads it).
recheck = job == 'quote-check' and os.environ.get('UKWR_RECHECK', '') == '1' and rep is not None and isinstance(rep.get('recheck'), dict)
prev_row = {}
if job == 'quote-check':
    try: prev_row = json.load(open(os.path.join(st, 'status', job + '.json'), encoding='utf-8'))
    except Exception: prev_row = {}
if recheck and result not in ('failed', 'check looks broken'):
    rc_ = rep['recheck']
    left = len(rep.get('changed') or []) + len(rep.get('gone') or [])
    why = ('Re-checked the %d flagged official pages after %s went live: %s.' % (rc_.get('sources', 0), rc_.get('live_build') or 'a new build',
           'all clear' if not left else '%d still flagged' % left)) + (' ' + why if why else '')
row = {'job': job, 'ran_at': now.isoformat(), 'ran_at_london': london, 'result': result, 'why': why,
       'counts': counts, 'run_url': run_url, 'script_fingerprint': fpr,
       'due_again_by': (now + datetime.timedelta(days=due_days + min(0.25, due_days))).isoformat(),   # grace: one cycle, at most 6 hours (6 Dec 2026, review list B6; was at most a day, so a daily check could be dead 48 hours before "Late")
       'report': '%s/reports/%s.json' % (job, today) if rep else ''}
if job == 'quote-check':
    row['live_build'] = os.environ.get('UKWR_LIVE_BUILD', '').strip() or prev_row.get('live_build', '')
    if recheck:
        row['recheck'] = True
        row['last_full_run_at'] = prev_row.get('last_full_run_at') or prev_row.get('ran_at') or ''
        if prev_row.get('due_again_by'): row['due_again_by'] = prev_row['due_again_by']
    elif result not in ('failed', 'check looks broken'):
        row['last_full_run_at'] = row['ran_at']
    else:
        row['last_full_run_at'] = prev_row.get('last_full_run_at') or prev_row.get('ran_at') or ''

# files on the status branch
os.makedirs(os.path.join(st, 'status'), exist_ok=True)
os.makedirs(os.path.join(st, job, 'reports'), exist_ok=True)
json.dump(row, open(os.path.join(st, 'status', job + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
log = os.path.join(st, 'status', 'runs.jsonl')
lines = open(log, encoding='utf-8').read().splitlines() if os.path.exists(log) else []
lines = (lines + [json.dumps(row, ensure_ascii=False)])[-500:]
open(log, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
if rep is not None:
    shutil.copy(rep_path, os.path.join(st, job, 'reports', today + '.json'))
    shutil.copy(rep_path, os.path.join(st, job, 'report-latest.json'))
    for old in sorted(glob.glob(os.path.join(st, job, 'reports', '*.json')))[:-8]:   # keep the last 8 reports
        os.remove(old)
fp_new = os.path.join(out, 'fingerprints.json.gz')
if job == 'page-watch' and rep is not None and os.path.exists(fp_new):
    shutil.copy(fp_new, os.path.join(st, job, 'fingerprints.json.gz'))
# 5 Dec 2026 (owner's answer to card #229): the download watch saves the official files it read today, and their words, so a
# changed file's new document is ready to update the guide from (download-watch/files/<id>.docx and .txt).
if job == 'download-watch' and rep is not None and os.path.isdir(os.path.join(out, 'files')):
    os.makedirs(os.path.join(st, job, 'files'), exist_ok=True)
    for f in os.listdir(os.path.join(out, 'files')):
        if re.match(r'^[a-z0-9-]+\.(docx|txt)$', f): shutil.copy(os.path.join(out, 'files', f), os.path.join(st, job, 'files', f))
sf = os.path.join(out, 'state.json')       # 29 Nov 2026: the two new checks carry on from where they stopped
if job in ukwr_registry.ids('keeps_state') and rep is not None and os.path.exists(sf) and result not in ('failed', 'check looks broken'):
    shutil.copy(sf, os.path.join(st, job, 'state.json'))
# keeps Netlify from building this branch if branch deploys are ever switched on
open(os.path.join(st, 'netlify.toml'), 'w').write('# status branch: data only, never a site\n[build]\n  ignore = "exit 0"\n')
open(os.path.join(st, 'README.md'), 'w').write(
    'UKWR status branch. Data only, written by the GitHub Actions checks. Never merge this into main.\n'
    'status/<job>.json = the last run of each job; status/runs.jsonl = the last 500 runs.\n')
print(job, result, json.dumps(counts), why)
sys.exit(1 if result in ('failed', 'check looks broken') else 0)
