#!/usr/bin/env python3
"""UKWR one reader at a time (9 Dec 2026, the owner: "start respecting all their rules").

tools/ukwr_polite.py keeps each site's robots.txt rules INSIDE one check: one page at a time per site, the site's own
wait between pages. But the page watch, the guidance quote check and the library each read the same official sites
(nidirect 555 pages at 10 seconds). If two of them ran at the same time, nidirect would get two readers and a page
every 5 seconds. So each of the three waits here, before reading anything, until no OTHER of the three is running.

Tie-break: if two start together and see each other, the run with the lower run id goes first and the other waits.
After MAX_MINUTES it goes ahead anyway and says so in its log (better a late warning than a lost check).

Usage (a workflow step): python3 tools/ukwr-reader-wait.py [MAX_MINUTES]
Needs GITHUB_TOKEN (with actions: read), GITHUB_REPOSITORY, GITHUB_RUN_ID. Writes nothing. Exit 0 always.
Tests only: UKWR_WAIT_RUNS = a JSON file {"workflow file": [runs...]} instead of asking GitHub.
"""
import os, sys, json, time, urllib.request

READERS = ('ukwr-page-watch.yml', 'ukwr-quote-check.yml', 'ukwr-library.yml')
MAX_MINUTES = float(sys.argv[1]) if len(sys.argv) > 1 else 150
EVERY = int(os.environ.get('UKWR_WAIT_EVERY', '60'))


def runs(wf):
    fake = os.environ.get('UKWR_WAIT_RUNS')
    if fake:
        return json.load(open(fake)).get(wf, [])
    repo, tok = os.environ.get('GITHUB_REPOSITORY', ''), os.environ.get('GITHUB_TOKEN', '')
    out = []
    for status in ('in_progress', 'queued'):
        rq = urllib.request.Request('https://api.github.com/repos/%s/actions/workflows/%s/runs?status=%s&per_page=20' % (repo, wf, status),
                                    headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json', 'User-Agent': 'ukwr-reader-wait'})
        with urllib.request.urlopen(rq, timeout=30) as r:
            out += json.load(r).get('workflow_runs', [])
    return out


def others(me):
    """Runs of the three readers that started before this one (lower run id) and have not finished."""
    found = []
    for wf in READERS:
        for r in runs(wf):
            rid = int(r.get('id', 0))
            if rid and rid < me and r.get('status') in ('in_progress', 'queued'):
                found.append('%s run %s' % (wf, rid))
    return sorted(set(found))


def main():
    me = int(os.environ.get('GITHUB_RUN_ID', '0') or 0)
    start = time.monotonic()
    while True:
        try:
            ahead = others(me)
        except Exception as e:
            print('reader wait: could not ask GitHub (%s); going ahead' % e); return
        if not ahead:
            waited = (time.monotonic() - start) / 60
            print('reader wait: no other official-page reader running%s; reading now' % (' (waited %.0f minutes)' % waited if waited >= 1 else ''))
            return
        if (time.monotonic() - start) / 60 >= MAX_MINUTES:
            print('::warning::reader wait: still waiting on %s after %.0f minutes; going ahead' % (', '.join(ahead), MAX_MINUTES)); return
        print('reader wait: waiting for %s' % ', '.join(ahead)); sys.stdout.flush()
        time.sleep(EVERY)


if __name__ == '__main__':
    main()
