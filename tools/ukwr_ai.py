"""UKWR small AI helper (28 Nov 2026). Uses the owner's Claude API credit (repo secret ANTHROPIC_API_KEY) with a small,
cheap model for short judgements inside the free checks. No key, or any error: returns None and the check carries on
exactly as before. It never decides what goes on the site: it only sorts lists and writes summaries for the owner."""
import os, re, json, time, urllib.request

MODEL = os.environ.get('UKWR_AI_MODEL', 'claude-haiku-5-5')
USAGE = {'calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'credit_low': False, 'errors': 0}   # read by the check that uses this

# 5 Dec 2026 (owner's yes): SHADOW RUN of a free model (Groq, repo secret GROQ_API_KEY). Every question the paid model
# answers is also put to the free model and both answers are kept in SHADOW, so they can be compared. The free model's
# answer is NEVER used by any check. No key, any error, or over its free limit: logged as "not used" and the check
# carries on exactly as before. Undo: delete the GROQ_API_KEY secret. Only public official text and guide names are sent.
GROQ_MODEL = os.environ.get('UKWR_GROQ_MODEL', 'openai/gpt-oss-120b')
SHADOW = []                      # one row per question: tag, the paid answer, the free answer (or why it was not used)
SHADOW_MAX = 40                  # free calls per run (the free plan has a daily limit)
_shadow_wait = [0.0]             # seconds this run has waited for the free plan's per-minute limit (at most 10 minutes)

def _groq(prompt, max_tokens):
    key = os.environ.get('GROQ_API_KEY', '').strip()
    if not key:
        return None, 'no key'
    if sum(1 for r in SHADOW if r.get('free') is not None) >= SHADOW_MAX:
        return None, 'run limit reached'
    body = json.dumps({'model': GROQ_MODEL, 'max_tokens': max_tokens + 1024, 'temperature': 0,
                       'messages': [{'role': 'user', 'content': prompt}]}).encode()
    for attempt in (1, 2):
        req = urllib.request.Request('https://api.groq.com/openai/v1/chat/completions', method='POST', data=body,
            headers={'authorization': 'Bearer ' + key, 'content-type': 'application/json', 'user-agent': 'UKWorkRightsChecker'})
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                d = json.load(r)
            t = ((d.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
            return (t.strip() or None), ('' if t.strip() else 'empty answer')
        except Exception as e:
            code = getattr(e, 'code', None)
            wait = 0.0
            if code == 429 and attempt == 1:
                try:
                    wait = float(e.headers.get('retry-after') or 0)
                except Exception:
                    wait = 0.0
                if 0 < wait <= 65 and _shadow_wait[0] + wait <= 600:   # 5 Dec 2026: was 240; the first real run skipped one question
                    _shadow_wait[0] += wait; time.sleep(wait + 1); continue
            return None, ('over the free limit' if code == 429 else 'error %s' % (code or str(e)[:60]))
    return None, 'error'

def ask_free(prompt, max_tokens=300, wait_budget=900):
    """5 Dec 2026 (owner's yes): put one question to the FREE model only (no paid model). For shadow checks whose answers
    nobody acts on. Returns (answer or None, why it was not used). Waits for the free plan's per-minute limit, at most
    wait_budget seconds in the whole run."""
    key = os.environ.get('GROQ_API_KEY', '').strip()
    if not key:
        return None, 'no key'
    body = json.dumps({'model': GROQ_MODEL, 'max_tokens': max_tokens + 1024, 'temperature': 0,
                       'messages': [{'role': 'user', 'content': prompt}]}).encode()
    for attempt in (1, 2, 3):
        req = urllib.request.Request('https://api.groq.com/openai/v1/chat/completions', method='POST', data=body,
            headers={'authorization': 'Bearer ' + key, 'content-type': 'application/json', 'user-agent': 'UKWorkRightsChecker'})
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                d = json.load(r)
            t = ((d.get('choices') or [{}])[0].get('message') or {}).get('content') or ''
            return (t.strip() or None), ('' if t.strip() else 'empty answer')
        except Exception as e:
            code = getattr(e, 'code', None)
            if code == 429 and attempt < 3:
                try:
                    wait = float(e.headers.get('retry-after') or 0)
                except Exception:
                    wait = 0.0
                if 0 < wait <= 90 and _shadow_wait[0] + wait <= wait_budget:
                    _shadow_wait[0] += wait; time.sleep(wait + 1); continue
            return None, ('over the free limit' if code == 429 else 'error %s' % (code or str(e)[:60]))
    return None, 'error'

def parse_json(t):
    return _json(t)

def _shadow(prompt, max_tokens, paid, tag):
    """Never raises, never changes what a check does."""
    try:
        if not os.environ.get('GROQ_API_KEY', '').strip() or paid is None:
            return
        t0 = time.time()
        free, why = _groq(prompt, max_tokens)
        SHADOW.append({'tag': str(tag or '')[:160], 'paid_model': MODEL, 'free_model': GROQ_MODEL, 'paid': paid[:600],
                       'free': free[:600] if free else None, 'not_used': why, 'secs': round(time.time() - t0, 1)})
    except Exception as e:
        print('ai shadow: skipped (%s)' % str(e)[:80])

def _json(t):
    if not t:
        return None
    t = re.sub(r'^```(?:json)?|```$', '', t.strip(), flags=re.M).strip()
    m = re.search(r'\{.*\}', t, re.S)
    if m:
        t = m.group(0)
    for cand in (t, re.sub(r',\s*([}\]])', r'\1', t), t.replace("'", '"')):
        try:
            return json.loads(cand)
        except Exception:
            pass
    return None

def shadow_summary(field=None):
    """Counts for the report. With field (a yes/no key in a JSON answer, for example "relevant"): how often the two agreed."""
    asked = [r for r in SHADOW if r.get('free') is not None]
    out = {'free_model': GROQ_MODEL, 'questions': len(SHADOW), 'free_answered': len(asked),
           'free_not_used': len(SHADOW) - len(asked), 'waited_secs': round(_shadow_wait[0])}
    if field:
        same = diff = bad = 0
        for r in asked:
            a, b = _json(r['paid']), _json(r['free'])
            if not isinstance(a, dict) or not isinstance(b, dict) or field not in a or field not in b:
                bad += 1; r['agree'] = None
            elif bool(a[field]) == bool(b[field]):
                same += 1; r['agree'] = True
            else:
                diff += 1; r['agree'] = False
        out.update({'compared_on': field, 'agreed': same, 'disagreed': diff, 'free_answer_unreadable': bad})
    return out

def ask(prompt, max_tokens=300, tag=''):
    a = _ask(prompt, max_tokens)
    _shadow(prompt, max_tokens, a, tag)
    return a

def _ask(prompt, max_tokens=300):
    key = os.environ.get('ANTHROPIC_API_KEY', '').strip()
    if not key:
        return None
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', method='POST',
        data=json.dumps({'model': MODEL, 'max_tokens': max_tokens + 1024, 'thinking': {'type': 'disabled'}, 'messages': [{'role': 'user', 'content': prompt}]}).encode(),   # room for the answer; no thinking
        headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
        u = d.get('usage') or {}
        USAGE['calls'] += 1; USAGE['input_tokens'] += int(u.get('input_tokens') or 0); USAGE['output_tokens'] += int(u.get('output_tokens') or 0)
        return ''.join(b.get('text', '') for b in d.get('content', []) if b.get('type') == 'text').strip() or None
    except Exception as e:
        USAGE['errors'] += 1
        try:
            body = e.read().decode('utf-8', 'ignore') if hasattr(e, 'read') else ''
        except Exception:
            body = ''
        if 'credit balance' in body.lower() or 'credit_balance' in body.lower():
            USAGE['credit_low'] = True   # the API says the credit has run out: the check reports it so the owner is told
        print('ai: not used (%s)' % str(e)[:80])
        return None

def ask_json(prompt, max_tokens=300, tag=''):
    t = ask(prompt + '\n\nAnswer with one JSON object only: no code fence, no other text.', max_tokens, tag)
    if not t:
        return None
    raw = t
    t = re.sub(r'^```(?:json)?|```$', '', t.strip(), flags=re.M).strip()
    m = re.search(r'\{.*\}', t, re.S)
    if m:
        t = m.group(0)
    for cand in (t, re.sub(r',\s*([}\]])', r'\1', t), t.replace("'", '"')):
        try:
            return json.loads(cand)
        except Exception:
            pass
    USAGE['unparsed'] = USAGE.get('unparsed', 0) + 1
    if USAGE['unparsed'] <= 3:
        print('ai: answer not JSON: ' + raw[:160].replace('\n', ' '))
    return None
