#!/usr/bin/env python3
"""UKWR quote check re-check after a fix (7 Dec 2026, owner's yes: "set it up to automatically re run after fixes").
When the guidance quote check finds boxes that no longer match (or sources that have gone), a Claude task builds the fix and
it goes live by itself. The Checks tab used to show "Found changes" until the next full run, up to 4 days later. Now the
GOV.UK quick check (every 15 minutes) asks "decide": if a new build has gone live since the quote check last ran and that run
had findings, it starts the quote check in re-check mode. The re-check reads ONLY the flagged official pages against the live
site, folds the answers into the last full report and saves it, so a fixed card turns OK within about half an hour.
A re-check never wakes a Claude task (those findings were already sent); when nothing is left it closes the open
"Quote check" issue with a note (ukwr-notify.py). It never stands in for the full run (ukwr-slot-guard.py).

Usage:
  ukwr-quote-recheck.py decide STATUS_DIR             writes recheck=true|false to GITHUB_OUTPUT (and prints why)
  ukwr-quote-recheck.py prepare STATUS_DIR URLS_FILE  writes the flagged source addresses; exit 3 when there are none
  ukwr-quote-recheck.py merge STATUS_DIR PART_DIR OUT_DIR LIVE_BUILD
                                                      PART_DIR/report.json (the re-check) folded into the last full report
Tests only: UKWR_RECHECK_LIVE (the live build), UKWR_RECHECK_RUNS (a file holding GitHub's run list answer)."""
import sys, os, json, datetime, urllib.request

UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'
KINDS = ('changed', 'gone', 'waiting', 'turned_down')     # every list that names a flagged box or a gone page


def out(k, v):
    p = os.environ.get('GITHUB_OUTPUT')
    if p:
        with open(p, 'a', encoding='utf-8') as f: f.write('%s=%s\n' % (k, v))


def load(p, default=None):
    try: return json.load(open(p, encoding='utf-8'))
    except Exception: return default


def u(x): return str(x or '').split('#')[0]


def flagged(rep):
    return sorted({u(x.get('url')) for k in KINDS for x in (rep.get(k) or []) if u(x.get('url'))})


def live_build():
    if os.environ.get('UKWR_RECHECK_LIVE') is not None: return os.environ['UKWR_RECHECK_LIVE']
    try:
        rq = urllib.request.Request('https://ukworkrights.co.uk/ukwr-build.json', headers={'User-Agent': UA, 'Cache-Control': 'no-cache'})
        with urllib.request.urlopen(rq, timeout=20) as f: return str(json.load(f).get('build') or '')
    except Exception: return ''


def recent_runs():
    """Quote check runs that are queued or running, or started in the last hour (so a failing re-check never repeats every 15 minutes)."""
    if os.environ.get('UKWR_RECHECK_RUNS'): runs = load(os.environ['UKWR_RECHECK_RUNS'], {}).get('workflow_runs', [])
    else:
        tok = os.environ.get('GITHUB_TOKEN', ''); repo = os.environ.get('GITHUB_REPOSITORY', '')
        if not tok or not repo: return None
        rq = urllib.request.Request('https://api.github.com/repos/%s/actions/workflows/ukwr-quote-check.yml/runs?per_page=10' % repo,
                                    headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json', 'User-Agent': 'UKWorkRightsChecker'})
        try:
            with urllib.request.urlopen(rq, timeout=20) as f: runs = json.load(f).get('workflow_runs', [])
        except Exception: return None
    now = datetime.datetime.now(datetime.timezone.utc)
    busy = []
    for r in runs:
        try: age = (now - datetime.datetime.fromisoformat(r['created_at'].replace('Z', '+00:00'))).total_seconds()
        except Exception: age = 0
        if r.get('status') in ('queued', 'in_progress', 'waiting', 'pending', 'requested') or age < 3600: busy.append(r)
    return busy


def decide(st):
    row = load(os.path.join(st, 'status', 'quote-check.json'), {}) or {}
    rep = load(os.path.join(st, 'quote-check', 'report-latest.json'), {}) or {}
    urls = flagged(rep)
    if not urls:
        out('recheck', 'false'); print('re-check: nothing flagged in the last quote check'); return
    if row.get('result') not in ('findings', 'ok'):
        out('recheck', 'false'); print('re-check: last quote check row is %s' % row.get('result')); return
    live = live_build()
    if not live:
        out('recheck', 'false'); print('re-check: live build could not be read'); return
    if row.get('live_build') == live:
        out('recheck', 'false'); print('re-check: no new build since the quote check last ran (%s), %d sources flagged' % (live, len(urls))); return
    busy = recent_runs()
    if busy is None:
        out('recheck', 'false'); print('re-check: quote check run list could not be read'); return
    if busy:
        out('recheck', 'false'); print('re-check: a quote check run is queued, running or started in the last hour'); return
    out('recheck', 'true')
    print('re-check: %s is live (the quote check last ran on %s) and %d flagged sources: re-checking them'
          % (live, row.get('live_build') or 'an earlier build', len(urls)))


def prepare(st, fn):
    urls = flagged(load(os.path.join(st, 'quote-check', 'report-latest.json'), {}) or {})
    open(fn, 'w', encoding='utf-8').write('\n'.join(urls) + ('\n' if urls else ''))
    print('re-check: %d flagged sources' % len(urls))
    sys.exit(0 if urls else 3)


def merge(st, part_dir, out_dir, live):
    prev = load(os.path.join(st, 'quote-check', 'report-latest.json'))
    part = load(os.path.join(part_dir, 'report.json'))
    if not prev or part is None:
        print('STOP: last report or re-check report missing'); sys.exit(1)
    U = set(flagged(prev))
    m = dict(prev)
    for k in ('changed', 'gone', 'unread', 'not_on_linked_page', 'only_in_child_page'):
        m[k] = [x for x in (prev.get(k) or []) if u(x.get('url')) not in U] + list(part.get(k) or [])
    for k in ('waiting', 'turned_down', 'carried'):      # ukwr-status-write.py sorts the waiting list again
        m.pop(k, None)
    m['ok'] = max(0, int(prev.get('checked', 0)) - len(m['changed']))
    m['recheck'] = dict(at=datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(), live_build=live,
                        sources=len(U), boxes=part.get('boxes', 0), ok=part.get('ok', 0), changed=len(part.get('changed') or []),
                        gone=len(part.get('gone') or []), unread=len(part.get('unread') or []))
    os.makedirs(out_dir, exist_ok=True)
    json.dump(m, open(os.path.join(out_dir, 'report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    r = m['recheck']
    print('boxes %d re-check: %d flagged sources, %d boxes on them now, %d ok, %d still no longer match, %d gone, %d unread'
          % (m.get('boxes', 0), r['sources'], r['boxes'], r['ok'], r['changed'], r['gone'], r['unread']))


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['decide'] and len(a) == 2: decide(a[1])
    elif a[:1] == ['prepare'] and len(a) == 3: prepare(a[1], a[2])
    elif a[:1] == ['merge'] and len(a) == 5: merge(a[1], a[2], a[3], a[4])
    else: print(__doc__); sys.exit(2)
