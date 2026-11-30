#!/usr/bin/env python3
"""UKWR waiting list (30 Nov 2026, owner's yes). Keeps waiting/waiting.json on the "status" branch of this public repo:
every change Claude has built into the waiting preview, so the free checks show it as "built, waiting for you to publish"
instead of finding it again (see ukwr-status-write.py), and no Claude task builds it twice.

Used by the Claude tasks (ukwr-auto-publish section 3c, and the after-publish task). Run from a clone of this repo's main:
  python3 tools/ukwr-waiting.py add ITEMS.json       ITEMS.json = a list of {url, guide, first, kind, pr, build, heading?,
                                                     new_start?, by?}; kind is changed, gone or link. "first" is the box's
                                                     first words exactly as the check's finding gives them ("first", or for
                                                     the page watch the second field of boxes_no_longer_on_page).
  python3 tools/ukwr-waiting.py live PR              the owner merged preview PR: remove its entries
  python3 tools/ukwr-waiting.py turned-down PR       the owner closed PR without merging: keep its entries marked turned-down
                                                     (the checks stay quiet about them until the page changes again)
  python3 tools/ukwr-waiting.py list                 print the list (counts and one line each)
Needs push access to ukworkrights/ukwr-checks (a token in GH_TOKEN or GITHUB_TOKEN, or git's own credentials).
Writes ONLY waiting/waiting.json and never touches main. Three tries if a check pushes at the same time.
Prints one line. Exit 0 = saved, 1 = not saved (say so in the task's message: the checks may flag the change again)."""
import sys, os, json, subprocess, datetime, tempfile, shutil, time

REPO = 'ukworkrights/ukwr-checks'
def remote():
    if os.environ.get('UKWR_WAITING_REMOTE'): return os.environ['UKWR_WAITING_REMOTE']   # tests only
    tok = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    return 'https://x-access-token:%s@github.com/%s.git' % (tok, REPO) if tok else 'https://github.com/%s.git' % REPO
def _pr(e):
    try: return int(str(e.get('pr') or 0).lstrip('#'))
    except ValueError: return 0
def git(*a, cwd=None):
    return subprocess.run(['git', *a], cwd=cwd, capture_output=True, text=True)

def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ('add', 'live', 'turned-down', 'list'):
        print(__doc__); return 1
    cmd = sys.argv[1]
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    new = []
    if cmd == 'add':
        new = json.load(open(sys.argv[2], encoding='utf-8'))
        for e in new:
            try: e['pr'] = int(str(e.get('pr', '')).lstrip('#').strip())
            except ValueError: e['pr'] = 0
            if not e.get('url') or e.get('kind') not in ('changed', 'gone', 'link') or not e.get('pr'):
                print('STOP: each item needs url, kind (changed/gone/link) and pr:', json.dumps(e)[:200]); return 1
            if e['kind'] == 'changed' and len((e.get('first') or '').strip()) < 15:
                print('STOP: a changed item needs the box\'s first words (15+ letters):', json.dumps(e)[:200]); return 1
            e.update(added=e.get('added') or now, status='waiting')
    pr = None
    if cmd in ('live', 'turned-down'):
        pr = int(str(sys.argv[2]).lstrip('#'))
    for attempt in (1, 2, 3):
        d = tempfile.mkdtemp()
        r = git('clone', '-q', '--depth', '1', '--branch', 'status', '--single-branch', remote(), d)
        if r.returncode:
            print('could not read the status branch:', r.stderr.strip()[:150]); shutil.rmtree(d, True); return 1
        wp = os.path.join(d, 'waiting', 'waiting.json')
        try: items = json.load(open(wp, encoding='utf-8')).get('items', [])
        except Exception: items = []
        before = len(items)
        if cmd == 'list':
            print('%d on the waiting list' % before)
            for e in items: print(' ', e.get('status'), e.get('build'), 'PR', e.get('pr'), e.get('guide', ''), e.get('url'), (e.get('first') or '')[:50])
            shutil.rmtree(d, True); return 0
        if cmd == 'add':
            def k(e): return (e.get('url', '').rstrip('/'), e.get('guide', ''), (e.get('first') or '')[:40], e.get('kind'))
            keys = {k(e): i for i, e in enumerate(items)}
            for e in new:
                if k(e) in keys: items[keys[k(e)]] = e        # same box again (newer words): the newest entry wins
                else: items.append(e)
            msg = 'waiting list: %d added (PR %s)' % (len(new), ','.join(sorted({str(e['pr']) for e in new})))
        elif cmd == 'live':
            items = [e for e in items if _pr(e) != pr]
            msg = 'waiting list: %d removed, PR %d is live' % (before - len(items), pr)
        else:
            n = 0
            for e in items:
                if _pr(e) == pr: e['status'] = 'turned-down'; e['turned_down_at'] = now; n += 1
            msg = 'waiting list: %d marked turned down (PR %d closed without merging)' % (n, pr)
        os.makedirs(os.path.dirname(wp), exist_ok=True)
        json.dump({'updated': now, 'items': items}, open(wp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        git('add', 'waiting/waiting.json', cwd=d)
        if git('diff', '--cached', '--quiet', cwd=d).returncode == 0:
            print(msg + ' (no change)'); shutil.rmtree(d, True); return 0
        git('-c', 'user.name=UKWR', '-c', 'user.email=ukworkrights@gmail.com', 'commit', '-q', '-m', msg, cwd=d)
        r = git('push', '-q', 'origin', 'HEAD:refs/heads/status', cwd=d)
        shutil.rmtree(d, True)
        if r.returncode == 0:
            print(msg); return 0
        time.sleep(5 * attempt)      # a check pushed in between: start again from the new status branch
    print('STOP: waiting list not saved after 3 tries:', r.stderr.strip()[:150]); return 1

if __name__ == '__main__':
    sys.exit(main())
