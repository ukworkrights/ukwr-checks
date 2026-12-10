#!/usr/bin/env python3
"""UKWR notice (10 Dec 2026, single source plan step 4, D6): the check says what it found, one reporter says it.

Before this, tools/ukwr-notify.py and tools/ukwr-status-write.py held one if/elif branch per check: they knew how to read
each check's report, built each issue title and body, and worked out the findings mark. Now each check writes a small
"notice" block into its own report.json, and the reporter (ukwr-notify.py) only posts what the check wrote, with the
title prefix, who is woken and the "What happens next" words from tools/ukwr-checks-registry.json.

THE NOTICE FORMAT (report.json key "notice", written by the check with make() below):
  v        1
  when     "day" (2026-12-10) or "minute" (2026-12-10 04:47): the part of the run time after the prefix
  title    the words after "<prefix> <when>: " in the issue title
  lines    the issue's first lines, in order. A string is a TEMPLATE, filled from the status row's counts when the issue is
           written (the counts can change after the check ran: carried findings, the waiting list). An entry
           {"text": "..."} is LITERAL (words from the check's own data, never filled).
           Template fields:  {name}       the count, 0 when missing (written like %d for a number)
                             {name|word}  the count, or the word when missing (written like %s)
                             {name:json}  the count as JSON ({} when missing)
                             {s:name}     "s" unless the count is 1 (plurals)
                             {row:why}    the status row's "why"
  variants optional. A list of {"if": ..., "title": ..., "lines": [...]}; the first whose "if" matches replaces title and lines.
           "if": {"result": "heads-up"}  or  {"zero": [count names], "nonzero": [count names]}  (all must hold).
  mark     what the findings mark is made from, read from the report as it is when the issue is written:
           {"all": [path, ...]}   the items of every list, joined
           {"first": [path, ...]} the first list that is not empty
           A path is "key" or "key.key"; "key?field" keeps only items whose field is set. No items: the mark is made
           from the row's result, why and counts (as before).
  summary  optional. The items the one-line AI summary is given: {"from": path, "pick": {"name": "field" or "field:N"}, "limit": N}
           ("field:N" = the first N of a list field).
  quiet_closed_hours  optional. The same findings mark on an issue of this check closed in the last N hours: nothing is
           sent and nobody is woken (the dates check: a dated line is the same finding all day).

A check that also decides its own result writes "result", "why" and "counts" next to the notice (registry flag
"self_report"); ukwr-status-write.py then copies them into the status row.

In the check:
    import ukwr_notice
    def notice_for(job, rep): return ukwr_notice.make(title='...', lines=[...], mark={'all': ['changed']})
    def verdict_for(job, rep, now): return result, why, counts        (only checks that decide their own result)
    ukwr_notice.attach(rep, 'job-id', notice_for, verdict_for)        (just before report.json is written)
notice_for and verdict_for use only ukwr_notice, json, datetime and the report, so the tests can run them on a sample
report without running the check (load() below)."""
import ast, builtins, datetime, json, os, re

V = 1
_FIELD = re.compile(r'\{(row:why|s:[a-z_]+|[a-z_]+:json|[a-z_]+\|[^{}]*|[a-z_]+)\}')


def make(title, lines, when='day', mark=None, summary=None, variants=None, quiet_closed_hours=None):
    """The notice block a check writes. Checked here so a typo fails the check's own test, not the issue."""
    assert when in ('day', 'minute'), when
    for ln in lines:
        assert isinstance(ln, str) or (isinstance(ln, dict) and set(ln) == {'text'}), ln
    n = {'v': V, 'when': when, 'title': title, 'lines': list(lines)}
    if mark is not None:
        assert isinstance(mark, dict) and len(mark) == 1 and list(mark)[0] in ('all', 'first'), mark
        n['mark'] = mark
    if summary is not None: n['summary'] = summary
    if variants is not None:
        for v_ in variants: assert set(v_) <= {'if', 'title', 'lines'} and 'title' in v_ and 'lines' in v_, v_
        n['variants'] = variants
    if quiet_closed_hours is not None: n['quiet_closed_hours'] = quiet_closed_hours
    return n


def text(s):
    """A literal line (words from the check's own data: never filled as a template)."""
    return {'text': s}


def attach(rep, job, notice_for, verdict_for=None):
    """Called by the check just before it writes report.json. Never stops the check: a fault leaves the notice out
    (the reporter then writes a plain issue) and is printed."""
    if verdict_for is not None:
        try:
            now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
            rep['result'], rep['why'], rep['counts'] = verdict_for(job, rep, now)
        except Exception as e:
            rep['result'], rep['why'] = 'check looks broken', 'the check could not decide its result: %s' % str(e)[:200]
            print('notice: verdict failed', str(e)[:200])
    if notice_for is None: return rep          # a check that never opens an issue (coming up) writes no notice
    try:
        rep['notice'] = notice_for(job, rep)
    except Exception as e:
        rep.pop('notice', None)
        print('notice: not written', str(e)[:200])
    return rep


# ---- the reporter's side (ukwr-notify.py) ----

def _fill(tpl, counts, row):
    def one(m):
        f = m.group(1)
        if f == 'row:why': return str(row.get('why', ''))
        if f.startswith('s:'): return '' if counts.get(f[2:], 0) == 1 else 's'
        if f.endswith(':json'): return json.dumps(counts.get(f[:-5], {}))
        if '|' in f:
            k, d = f.split('|', 1)
            return str(counts[k]) if k in counts else d
        v = counts.get(f, 0)
        if isinstance(v, (int, float)) and not isinstance(v, bool): return '%d' % v
        return str(v)
    return _FIELD.sub(one, tpl)


def _matches(cond, row):
    c = row.get('counts', {})
    if 'result' in cond and row.get('result') != cond['result']: return False
    if any(c.get(k) for k in cond.get('zero', [])): return False
    if not all(c.get(k) for k in cond.get('nonzero', [])): return False
    return True


def render(notice, row, prefix):
    """(title, lines) of the issue, from the notice and the status row."""
    c = row.get('counts', {})
    title, lines = notice['title'], notice['lines']
    for v_ in notice.get('variants') or []:
        if _matches(v_.get('if') or {}, row):
            title, lines = v_['title'], v_['lines']; break
    when = row['ran_at'][:16].replace('T', ' ') if notice.get('when') == 'minute' else row['ran_at'][:10]
    out = [ln['text'] if isinstance(ln, dict) else _fill(ln, c, row) for ln in lines]
    return '%s %s: %s' % (prefix, when, _fill(title, c, row)), out


def _path(rep, path):
    p, _, keep = path.partition('?')
    v = rep
    for k in p.split('.'):
        v = (v or {}).get(k) if isinstance(v, dict) or v is None else None
    if keep:
        return [x for x in (v or []) if x.get(keep)]
    return v


def mark_items(notice, rep):
    """The list the findings mark is made from (the same lists the old per-check branches read)."""
    m = (notice or {}).get('mark') or {}
    if 'all' in m:
        out = []
        for p in m['all']: out += (_path(rep, p) or [])
        return out
    for p in m.get('first', []):
        v = _path(rep, p)
        if v: return v
    return []


def summary_items(notice, rep):
    s = (notice or {}).get('summary')
    if not s: return []
    out = []
    for x in (_path(rep, s['from']) or []):
        item = {}
        for name, field in s['pick'].items():
            f, _, n = field.partition(':')
            item[name] = x.get(f, [])[:int(n)] if n else x.get(f)
        out.append(item)
    return out[:s.get('limit', 10)]


# ---- the tests' side ----

def load(script):
    """notice_for and verdict_for from a check script, WITHOUT running the check (its top level reads the web).
    Returns {'notice_for': f or None, 'verdict_for': f or None}."""
    src = open(script, encoding='utf-8').read()
    tree = ast.parse(src)
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('notice_for', 'verdict_for')]
    import sys
    ns = {'__builtins__': builtins, 'ukwr_notice': sys.modules[__name__], 'json': json, 'datetime': datetime, 'os': os}
    exec(compile(ast.Module(body=keep, type_ignores=[]), script, 'exec'), ns)
    return {'notice_for': ns.get('notice_for'), 'verdict_for': ns.get('verdict_for')}
