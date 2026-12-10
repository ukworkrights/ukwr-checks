#!/usr/bin/env python3
"""UKWR wake (10 Dec 2026, single source plan step 2, the owner's yes 10 Dec 2026 00:13).

The ONE place that wakes a Claude scheduled task. Before this, 8 files (9 places) each had their own copy of the address
check, the headers, the API version and the one-try rule, so a renewed key or a new API version meant 9 edits and a missed
one failed quietly.

    import ukwr_wake
    r = ukwr_wake.wake('A', text)      # {'ok', 'task', 'who', 'session', 'why'}
    ukwr_wake.ready('C')               # True when the task's secrets are set

    python3 tools/ukwr_wake.py TASK TEXT   (prints one line; exit 0 woken, 2 not set up, 1 could not wake)
    python3 tools/ukwr_wake.py --dispatch  (the ukwr-wake workflow: task, text and sender from the environment
                                            WAKE_TASK, WAKE_TEXT, WAKE_FROM; only DISPATCH_TASKS; exit 0 woken, 1 refused
                                            or could not wake, 2 not set up)

Tasks: A = "UKWR build from GitHub finding (API)", C = "UKWR site and law findings (API)", inbox = "UKWR inbox (API)",
records = "UKWR records (API)". Each reads its own pair of secrets from the environment (TASKS below).

ONE TRY ONLY: the endpoint has no idempotency key, so a retry could start two sessions. Never call wake() twice for the
same finding.

Tests only: UKWR_WAKE_TEST_FILE = a file. Nothing is sent: each request is added to that file as one JSON line
(task, url, headers without the key, body) and a pretend session address is returned.
"""
import json, os, sys, urllib.request

API_VERSION = '2026-10-21'
URL_START = 'https://api.anthropic.com/v1/claude_code/routines/'
TIMEOUT = 30
TASKS = {
    'A': ('ROUTINE_FIRE_URL', 'ROUTINE_FIRE_TOKEN', 'UKWR build from GitHub finding (API)'),
    'C': ('ROUTINE_C_URL', 'ROUTINE_C_TOKEN', 'UKWR site and law findings (API)'),
    'inbox': ('ROUTINE_INBOX_URL', 'ROUTINE_INBOX_TOKEN', 'UKWR inbox (API)'),
    'records': ('ROUTINE_R_URL', 'ROUTINE_R_TOKEN', 'UKWR records (API)'),
}


# 10 Dec 2026 (single source plan step 2, follow-up): the tasks another repo may wake through the ukwr-wake event
# (.github/workflows/ukwr-wake.yml, sent by the site's after-publish action). Only the two findings tasks.
DISPATCH_TASKS = ('A', 'C')
DISPATCH_TEXT_MAX = 6000


def from_dispatch(env=None):
    """The ukwr-wake workflow's one step. Reads WAKE_TASK, WAKE_TEXT and WAKE_FROM (set from the event's client_payload
    through the workflow's env, never written into the script), checks them and wakes the task once.
    Returns (exit code, one line to print)."""
    env = os.environ if env is None else env
    task = (env.get('WAKE_TASK') or '').strip(); text = (env.get('WAKE_TEXT') or '').strip()
    sender = ''.join(ch for ch in (env.get('WAKE_FROM') or '').strip()[:40] if ch.isalnum() or ch in '-_ .')
    if task not in TASKS or task not in DISPATCH_TASKS:
        return 1, 'wake: refused, task %r is not one this event may wake (%s)' % (task[:20], ', '.join(DISPATCH_TASKS))
    if not text:
        return 1, 'wake: refused, no text'
    if len(text) > DISPATCH_TEXT_MAX: text = text[:DISPATCH_TEXT_MAX]
    if not ready(task):
        return 2, wake(task, text)['why']
    r = wake(task, text)
    return (0 if r['ok'] else 1), 'wake: %s (asked by %s)' % (r['why'], sender or 'unknown')


def secrets(task):
    """(url, token) when both are set and the address is a Claude task address, else None."""
    if task not in TASKS: raise ValueError('unknown task %r (one of %s)' % (task, ', '.join(TASKS)))
    u_name, t_name, _ = TASKS[task]
    url = os.environ.get(u_name, '').strip(); tok = os.environ.get(t_name, '').strip()
    return (url, tok) if tok and url.startswith(URL_START) else None


def ready(task):
    return secrets(task) is not None


def wake(task, text):
    """Wake one Claude task with this text, once. Never raises for a network fault: the answer says what happened."""
    who = TASKS[task][2] if task in TASKS else task
    s = secrets(task)
    if not s:
        u_name, t_name, _ = TASKS[task]
        return {'ok': False, 'task': task, 'who': who, 'session': '', 'set_up': False,
                'why': 'task %s not woken: no %s / %s secrets' % (task, u_name, t_name)}
    url, tok = s
    headers = {'Authorization': 'Bearer ' + tok, 'anthropic-version': API_VERSION, 'Content-Type': 'application/json'}
    body = json.dumps({'text': text})
    test_file = os.environ.get('UKWR_WAKE_TEST_FILE', '').strip()
    if test_file:
        with open(test_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'task': task, 'url': url, 'headers': {k: v for k, v in headers.items() if k != 'Authorization'},
                                'body': json.loads(body)}, ensure_ascii=False) + '\n')
        return {'ok': True, 'task': task, 'who': who, 'session': 'test://session', 'set_up': True, 'why': 'task %s woken (test)' % task}
    rq = urllib.request.Request(url, method='POST', data=body.encode(), headers=headers)
    try:
        with urllib.request.urlopen(rq, timeout=TIMEOUT) as r:
            session = json.load(r).get('claude_code_session_url', '')
        return {'ok': True, 'task': task, 'who': who, 'session': session, 'set_up': True, 'why': 'task %s woken: %s' % (task, session)}
    except Exception as e:
        return {'ok': False, 'task': task, 'who': who, 'session': '', 'set_up': True,
                'why': 'task %s could not be woken: %s' % (task, str(e)[:100])}


if __name__ == '__main__':
    if sys.argv[1:] == ['--dispatch']:
        code, line = from_dispatch()
        print(line); sys.exit(code)
    if len(sys.argv) != 3 or sys.argv[1] not in TASKS:
        print(__doc__); sys.exit(1)
    res = wake(sys.argv[1], sys.argv[2])
    print('wake: ' + res['why'])
    sys.exit(0 if res['ok'] else (2 if not res['set_up'] else 1))
