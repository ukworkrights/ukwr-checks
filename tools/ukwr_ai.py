"""UKWR small AI helper (28 Nov 2026). Uses the owner's Claude API credit (repo secret ANTHROPIC_API_KEY) with a small,
cheap model for short judgements inside the free checks. No key, or any error: returns None and the check carries on
exactly as before. It never decides what goes on the site: it only sorts lists and writes summaries for the owner."""
import os, re, json, urllib.request

MODEL = os.environ.get('UKWR_AI_MODEL', 'claude-haiku-5-5')
USAGE = {'calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'credit_low': False, 'errors': 0}   # read by the check that uses this

def ask(prompt, max_tokens=300):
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

def ask_json(prompt, max_tokens=300):
    t = ask(prompt + '\n\nAnswer with one JSON object only: no code fence, no other text.', max_tokens)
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
