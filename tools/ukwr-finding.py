#!/usr/bin/env python3
"""UKWR finding (10 Dec 2026, single source plan step 5, D4). THE one place for a finding issue's life after a check opens it:
Claude saying it looked, closing it, and chasing it when nobody did.

Before this, 5 places closed finding issues and 2 chased them, and the link between Claude and the scripts was a sentence of
prose ("Claude looked at findings mark <mark>: added to vNNN ...") read with a pattern: a reworded task text broke both
without an error. Now Claude runs a command that writes a FIXED line the scripts read. Since step 10 (10 Dec 2026) a build
number is read ONLY from that fixed line: an old prose comment still counts as "looked at" (so it is not chased), never as
a fix in a build (tasks A and C switched to the command in step 6).

    python3 tools/ukwr-finding.py looked --issue N --mark M --build vNNN|none [--pr URL] [--what WHAT] [--note TEXT]
    python3 tools/ukwr-finding.py close  --issue N --reason REASON [--build vNNN] [--pr URL] [--note TEXT]
    python3 tools/ukwr-finding.py chase  STATUS_DIR [--dry-run]

looked   comments on finding issue N (ukworkrights/ukwr-checks):
             Claude looked at findings mark M: <a plain sentence for the owner>
             <blank line>
             ukwr-finding: looked mark=M build=vNNN pr=URL what=WHAT
         --build is the build the fix went into (the loose ends sweep closes the issue once that build is live), or "none"
         when nothing was built (a pass, a question card, a wording file, a checker mistake). WHAT is one of WHATS.
         The mark must be on the issue (a typo would leave the finding to be chased again): refused otherwise.
close    comments with a plain sentence and the line "ukwr-finding: closed reason=R build=vNNN pr=URL", then closes the
         issue (state_reason completed). REASON is one of REASONS. An issue already closed is left as it is.
chase    the 6-hour backup wake (a findings mark nobody has looked at for 6 hours wakes task A or C again, at most once per
         mark per day) and the 24-hour list (findings with nothing new for 24 hours), run now and printed. The loose ends
         sweep (tools/ukwr-loose-ends.py) runs the same functions every 15 minutes, the backup wake at most once every 6 hours.

Exit: 0 done (or nothing to do), 1 refused or GitHub said no, 2 bad arguments.
Environment: GITHUB_TOKEN or GH_TOKEN (Issues write on ukworkrights/ukwr-checks); chase also the ROUTINE secrets.
The repo is always ukworkrights/ukwr-checks (never GITHUB_REPOSITORY: the site's after-publish runs this with its own).
Tests only: UKWR_FINDING_ISSUE (a file: the issue with "state" and "comments"), UKWR_FINDING_ISSUES (a file: the open issues
for chase), UKWR_FINDING_NOW (a time), UKWR_FINDING_OUT (a file: the calls it would make are written there and nothing is
sent)."""
import argparse, base64, datetime, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ukwr_gh

VERSION = 'finding v1 (10 Dec 2026)'
CHECKS = 'ukworkrights/ukwr-checks'
UTC = datetime.timezone.utc

# ── the words the scripts read ──
LOOKED = 'Claude looked at findings mark '            # the plain words for the owner, written before the fixed line
OWN = 'Loose ends'
MARK_RE = re.compile(r'Findings mark: ([0-9a-f]{10})')
LINE_RE = re.compile(r'(?m)^ukwr-finding: looked mark=([0-9a-f]{10}) build=(v\d{3,4}|none) pr=(\S+)(?: what=([a-z-]+))?[ \t]*$')
CLOSED_RE = re.compile(r'(?m)^ukwr-finding: closed reason=([a-z-]+) build=(v\d{3,4}|none) pr=(\S+)[ \t]*$')
WHATS = {   # --what: the plain words for the owner
    'built': 'added to {build}{pr}.',
    'check-first': 'CHECK FIRST preview {pr_plain} ({build}).',
    'waiting': 'already waiting in {build}{pr}.',
    'wording': 'wording file sent to the owner{pr}.',
    'question': 'question card sent to the owner{pr}.',
    'mistake': 'checker mistake, nothing to build.',
    'pass': 'nothing needs building (a pass).',
}
REASONS = {   # close --reason: the plain sentence
    'pass': 'Closed as a pass: Claude looked and nothing needs building.',
    'built': 'Closed: the fix went into {build} and the live site contains it.',
    'clean-run': 'Closed: the check ran again and found nothing wrong.',
    'closed-without-merge': 'Preview {pr_plain} was closed without merging, so this finding is closed too.',
    'owner': 'Closed on the owner\'s word.',
}
CHASE_HOURS = 6           # a mark nobody looked at for this long is chased (watch the watcher's rule, 30 Nov 2026)
CHASE_EVERY_HOURS = 6     # the sweep runs the backup wake at most this often (watch the watcher ran every 6 hours)
MARKER_FRESH_HOURS = 3    # a build marker younger than this means a build is running: nobody is woken
STALE_ISSUE_HOURS = 24    # the loose ends list: nothing new on a finding for this long (48 until 15 Dec 2026; owner's goal: a day out of date, 2 at most)


def when(x):
    t = datetime.datetime.fromisoformat(str(x).replace('Z', '+00:00'))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def bnum(b):
    m = re.search(r'\d+', str(b or ''))
    return int(m.group(0)) if m else 0


# ── writing ──
def _pr_bits(pr):
    if not pr or pr == 'none': return '', 'a preview'
    m = re.search(r'/pull/(\d+)', pr) or re.fullmatch(r'#?(\d+)', pr)
    plain = '#%s' % m.group(1) if m else pr
    return ' (PR %s)' % plain, plain


def looked_body(mark, build='none', pr='none', what=None, note=''):
    what = what or ('built' if build != 'none' else 'pass')
    pr_s, pr_plain = _pr_bits(pr)
    words = WHATS[what].format(build=build, pr=pr_s, pr_plain=pr_plain)
    if note: words += ' ' + note.strip()
    return '%s%s: %s\n\nukwr-finding: looked mark=%s build=%s pr=%s what=%s' % (LOOKED, mark, words, mark, build, pr or 'none', what)


def close_body(reason, build='none', pr='none', note='', sentence=None):
    pr_s, pr_plain = _pr_bits(pr)
    words = sentence or REASONS[reason].format(build=build, pr_plain=pr_plain)
    if note: words += ' ' + note.strip()
    return '%s\n\nukwr-finding: closed reason=%s build=%s pr=%s' % (words, reason, build or 'none', pr or 'none')


def close_issue(gh, number, reason, build='none', pr='none', note='', sentence=None):
    """Comment and close, through gh (ukwr_gh.gh bound to the checks repo). Raises when GitHub says no."""
    gh('/issues/%d/comments' % number, {'body': close_body(reason, build, pr, note, sentence)})
    gh('/issues/%d' % number, {'state': 'closed', 'state_reason': 'completed'}, 'PATCH')


# ── reading ──
def texts_of(iss):
    return [(iss.get('created_at') or '', iss.get('body') or '')] + [(c.get('created_at') or '', c.get('body') or '') for c in iss.get('comments') or []]


CLOSING_WHATS = ('built', 'check-first', 'waiting')   # the only kinds that name the build the fix went into


def said_in(b):
    """[(mark, [build numbers])] Claude said it looked at in one comment: the fixed line(s). An old prose comment with no
    fixed line (before step 6) counts as looked at with no build (step 10, 10 Dec 2026: no build is read from prose)."""
    lines = LINE_RE.findall(b)
    # review 10 Dec 2026: only a line that says the fix is in a build (built, check-first, waiting, or no what) counts that build
    if lines: return [(m, [bnum(bd)] if bd != 'none' and (what or 'built') in CLOSING_WHATS else []) for m, bd, pr, what in lines]
    if b.startswith(LOOKED): return [(b[len(LOOKED):len(LOOKED) + 10], [])]
    return []


def looked_at(iss):
    """(marks in order, {mark: [builds Claude named]}, time of the newest findings) for one finding issue (loose ends A, A2, C)."""
    texts = texts_of(iss)
    marks, newest = [], iss.get('created_at') or ''
    for t, b in texts:
        if b.startswith(LOOKED) or b.startswith(OWN) or LINE_RE.search(b): continue
        for m in MARK_RE.findall(b):
            if m not in marks: marks.append(m)
            newest = max(newest, t)
    said = {}
    for t, b in texts:
        for m, builds in said_in(b): said[m] = builds          # a later comment about the same mark wins
    return marks, said, newest


def fixed_in(iss, live):
    """The build to close a finding for (int), or None: every mark looked at, the newest one named a build, and the live
    build is that build or later (loose ends rule A)."""
    marks, said, newest = looked_at(iss)
    if not marks or any(m not in said for m in marks): return None
    builds = [n for m in marks for n in said[m]]
    if not said[marks[-1]] or bnum(live) < max(builds): return None
    return max(builds)


def chase_marks(texts):
    """[(time, mark)] the backup wake can chase: as watch the watcher read them (30 Nov 2026)."""
    return [(t, m) for t, b in texts for m in MARK_RE.findall(b)
            if not b.startswith('Claude looked') and not LINE_RE.search(b) and 'have not been read for 14 days' not in b
            and 'have not been checked since' not in b and 'Baseline run:' not in b]


def chase_looked(texts, mark):
    return any((LOOKED + mark) in b or any(m == mark for m, _b, _p, _w in LINE_RE.findall(b)) for t, b in texts)


# ── chasing ──
def chase(issues, now, prefix, seen, building=None, baseline_row=None, wake=None, repo=CHECKS, log=print):
    """The 6-hour backup wake. issues: open issues with their comments; prefix: {job: (title start, task)} (the registry's
    backup_wake table); seen: {"job:mark": "YYYY-MM-DD"} (status/backup-wake.json); building: the build marker or None;
    baseline_row(job): that check's status row (raise when it cannot be read); wake(task, text): ukwr_wake.wake, or None to
    only plan. Returns (wakes [{job, issue, mark, hours, task, text, ok, why}], seen after, True when the marker held it)."""
    today = now.strftime('%Y-%m-%d')
    if building:
        try:
            if (now - when(building['started'])).total_seconds() < MARKER_FRESH_HOURS * 3600:
                log('backup: a build is running (%s by %s, started %s), nobody woken' % (building.get('build'), building.get('by'), building.get('started')))
                return [], dict(seen), True
            log('backup: build marker is stale (%s by %s), going on' % (building.get('build'), building.get('by')))
        except Exception: pass
    seen = {k: v for k, v in seen.items() if v >= (now - datetime.timedelta(days=14)).strftime('%Y-%m-%d')}
    out = []
    for job, (pre, task) in prefix.items():
        iss = next((i for i in issues if (i.get('title') or '').startswith(pre)), None)
        if not iss: continue
        if baseline_row is not None:
            try:
                import ukwr_registry
                if ukwr_registry.has_baseline(job):
                    try:
                        last = baseline_row(job)
                        if last.get('result') == 'baseline' or (last.get('counts') or {}).get('baseline'):
                            log('backup: %s is still on its baseline, nobody woken' % job); continue
                    except Exception as e:
                        log('backup: %s status row not read (%s), going on' % (job, str(e)[:60]))
            except ImportError: pass
        texts = texts_of(iss)
        marks = chase_marks(texts)
        if not marks: continue
        at, mark = marks[-1]
        hours = (now - when(at)).total_seconds() / 3600
        looked = chase_looked(texts, mark)
        key = job + ':' + mark
        log('backup: %s #%d mark %s, %.1f hours old, looked %s, woken today %s' % (job, iss['number'], mark, hours, looked, seen.get(key) == today))
        if looked or hours < CHASE_HOURS or seen.get(key) == today: continue
        text = ('Backup wake (loose ends sweep): %s finding still not looked at after %.0f hours. Job: %s. Alert issue: https://github.com/%s/issues/%d. '
                'Report: status branch %s/report-latest.json. Findings mark: %s' % (pre, hours, job, repo, iss['number'], job, mark))
        w = wake(task, text) if wake else {'ok': True, 'why': 'planned', 'session': ''}   # one try only: no idempotency key
        log('backup: Claude woken %s' % w.get('session', '')) if w['ok'] else log('backup: could not wake Claude %s' % w.get('why'))
        seen[key] = today
        out.append({'job': job, 'issue': iss['number'], 'mark': mark, 'hours': round(hours, 1), 'task': task, 'text': text, 'ok': w['ok'], 'why': w.get('why', '')})
    log('backup: woke %d' % len(out))
    return out, seen, False


def stale(issues, prefix_titles, now, skip=()):
    """The 24-hour rule (loose ends C): [{key, text}] for finding issues with nothing new for STALE_ISSUE_HOURS."""
    need = []
    for job, pre in prefix_titles.items():
        for iss in [i for i in issues if (i.get('title') or '').startswith(pre) and i['number'] not in skip]:
            marks, said, newest = looked_at(iss)
            try: hours = (now - when(newest)).total_seconds() / 3600
            except Exception: continue
            if hours < STALE_ISSUE_HOURS: continue
            lookedall = bool(marks) and all(m in said for m in marks)
            need.append({'key': 'issue:%d' % iss['number'],
                         'text': '%s (#%d) has had nothing new for %s. %s' % (iss.get('title', '')[:110], iss['number'], 'a day' if hours < 48 else '%d days' % int(hours // 24),
                                 'Claude looked at it; it is waiting for a decision or a publish.' if lookedall else 'Nobody has looked at it.')})
    return need


# ── the command line ──
def _gh_bound():
    tok = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN', '')
    out = os.environ.get('UKWR_FINDING_OUT', '')
    if out:
        calls = []
        def fake(path, data=None, method=None):
            calls.append({'path': path, 'method': method or ('POST' if data is not None else 'GET'), 'data': data})
            json.dump(calls, open(out, 'w', encoding='utf-8'), indent=1)
            if path.startswith('/issues?'):
                return json.load(open(os.environ['UKWR_FINDING_ISSUES'], encoding='utf-8')) if os.environ.get('UKWR_FINDING_ISSUES') else []
            if path.startswith('/issues/') and data is None and '/comments' not in path:
                return json.load(open(os.environ['UKWR_FINDING_ISSUE'], encoding='utf-8'))
            if '/comments' in path and data is None:
                n = int(path.split('/')[2])
                if os.environ.get('UKWR_FINDING_ISSUES'):
                    return next((i.get('comments', []) for i in json.load(open(os.environ['UKWR_FINDING_ISSUES'], encoding='utf-8')) if i['number'] == n), [])
                return json.load(open(os.environ['UKWR_FINDING_ISSUE'], encoding='utf-8')).get('comments', [])
            return {}
        return fake
    return lambda path, data=None, method=None: ukwr_gh.gh(path, data, method, repo=CHECKS, token=tok)


def cmd_looked(a):
    if not re.fullmatch(r'[0-9a-f]{10}', a.mark): print('finding: refused, the mark is 10 letters 0-9 a-f'); return 2
    if not re.fullmatch(r'v\d{3,4}|none', a.build): print('finding: refused, --build is vNNN or none'); return 2
    if a.pr != 'none' and not re.fullmatch(r'https://github\.com/ukworkrights/[\w.-]+/pull/\d+|#?\d+', a.pr): print('finding: refused, --pr is a pull request address'); return 2
    if a.what and a.what not in WHATS: print('finding: refused, --what is one of ' + ', '.join(WHATS)); return 2
    if a.what in ('built', 'check-first', 'waiting') and a.build == 'none': print('finding: refused, --what %s needs --build vNNN' % a.what); return 2
    if a.build != 'none' and (a.what or 'built') not in CLOSING_WHATS: print('finding: refused, --what %s takes --build none (only built, check-first and waiting name a build)' % a.what); return 2
    gh = _gh_bound()
    try:
        iss = gh('/issues/%d' % a.issue)
        texts = [iss.get('body') or ''] + [c.get('body') or '' for c in (gh('/issues/%d/comments?per_page=100' % a.issue) if iss.get('comments') else [])]
    except Exception as e:
        print('finding: issue #%d not read (%s)' % (a.issue, str(e)[:80])); return 1
    if not any(a.mark in MARK_RE.findall(t) for t in texts):
        print('finding: refused, mark %s is not on issue #%d (check the mark)' % (a.mark, a.issue)); return 1
    try: gh('/issues/%d/comments' % a.issue, {'body': looked_body(a.mark, a.build, a.pr, a.what, a.note)})
    except Exception as e:
        print('finding: comment not saved (%s)' % str(e)[:80]); return 1
    print('finding: #%d looked mark=%s build=%s' % (a.issue, a.mark, a.build)); return 0


def cmd_close(a):
    if a.reason not in REASONS: print('finding: refused, --reason is one of ' + ', '.join(REASONS)); return 2
    if not re.fullmatch(r'v\d{3,4}|none', a.build): print('finding: refused, --build is vNNN or none'); return 2
    if a.reason == 'built' and a.build == 'none': print('finding: refused, --reason built needs --build vNNN'); return 2
    gh = _gh_bound()
    try:
        if gh('/issues/%d' % a.issue).get('state') != 'open':
            print('finding: #%d is already closed, left as it is' % a.issue); return 0
        close_issue(gh, a.issue, a.reason, a.build, a.pr, a.note)
    except Exception as e:
        print('finding: #%d not closed (%s)' % (a.issue, str(e)[:80])); return 1
    print('finding: #%d closed (%s)' % (a.issue, a.reason)); return 0


def cmd_chase(a):
    import ukwr_registry, ukwr_wake
    st = a.status_dir
    gh = _gh_bound()
    now = when(os.environ['UKWR_FINDING_NOW']) if os.environ.get('UKWR_FINDING_NOW') else datetime.datetime.now(UTC).replace(microsecond=0)
    def load(p):
        try: return json.load(open(os.path.join(st, 'status', p), encoding='utf-8'))
        except Exception: return None
    issues = [i for i in gh('/issues?state=open&per_page=50') if not i.get('pull_request')]
    for i in issues: i['comments'] = gh('/issues/%d/comments?per_page=100' % i['number']) if i.get('comments') else []
    prefix = ukwr_registry.backup_wake(ready=ukwr_wake.ready)
    if not prefix: print('backup: no ROUTINE secrets, nothing to do')
    else:
        def row(job):
            r = load(job + '.json')
            if r is None: raise ValueError('no status row')
            return r
        wakes, seen, held = chase(issues, now, prefix, load('backup-wake.json') or {}, load('building.json'), row, None if a.dry_run else ukwr_wake.wake)
        if wakes and not a.dry_run: save_seen(gh, seen, now)
    for x in stale(issues, ukwr_registry.prefixes('issue'), now): print('24 hours: ' + x['text'])
    return 0


def save_seen(gh, seen, now):
    data = {'message': 'backup wake ' + now.strftime('%Y-%m-%d'), 'branch': 'status',
            'content': base64.b64encode(json.dumps(seen, indent=1, sort_keys=True).encode()).decode()}
    for n in (1, 2):   # review 10 Dec 2026: two tries, like save_record, so a failed write does not repeat the wake in 15 minutes
        try:
            try: data['sha'] = gh('/contents/status/backup-wake.json?ref=status')['sha']
            except Exception: data.pop('sha', None)
            gh('/contents/status/backup-wake.json', data, 'PUT'); print('backup: record saved'); return True
        except Exception as e: print('backup: record not saved (try %d)' % n, str(e)[:120])
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ukwr-finding.py', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('looked'); p.add_argument('--issue', type=int, required=True); p.add_argument('--mark', required=True)
    p.add_argument('--build', required=True); p.add_argument('--pr', default='none'); p.add_argument('--what', default=None); p.add_argument('--note', default='')
    p = sub.add_parser('close'); p.add_argument('--issue', type=int, required=True); p.add_argument('--reason', required=True)
    p.add_argument('--build', default='none'); p.add_argument('--pr', default='none'); p.add_argument('--note', default='')
    p = sub.add_parser('chase'); p.add_argument('status_dir'); p.add_argument('--dry-run', action='store_true')
    try: a = ap.parse_args(argv)
    except SystemExit as e: return 2 if e.code else 0
    return {'looked': cmd_looked, 'close': cmd_close, 'chase': cmd_chase}[a.cmd](a)


if __name__ == '__main__':
    sys.exit(main())
