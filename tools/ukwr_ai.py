"""UKWR small AI helper (28 Nov 2026). Uses the owner's Claude API credit (repo secret ANTHROPIC_API_KEY) with a small,
cheap model for short judgements inside the free checks. No key, or any error: returns None and the check carries on
exactly as before. It never decides what goes on the site: it only sorts lists and writes summaries for the owner."""
import os, json, urllib.request

MODEL = os.environ.get('UKWR_AI_MODEL', 'claude-haiku-5-5')

def ask(prompt, max_tokens=300):
    key = os.environ.get('ANTHROPIC_API_KEY', '').strip()
    if not key:
        return None
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', method='POST',
        data=json.dumps({'model': MODEL, 'max_tokens': max_tokens, 'messages': [{'role': 'user', 'content': prompt}]}).encode(),
        headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
        return ''.join(b.get('text', '') for b in d.get('content', []) if b.get('type') == 'text').strip() or None
    except Exception as e:
        print('ai: not used (%s)' % str(e)[:80])
        return None

def ask_json(prompt, max_tokens=300):
    t = ask(prompt + '\n\nAnswer with JSON only, no other text.', max_tokens)
    if not t:
        return None
    t = t[t.find('{'):t.rfind('}') + 1] if '{' in t else t
    try:
        return json.loads(t)
    except Exception:
        return None
