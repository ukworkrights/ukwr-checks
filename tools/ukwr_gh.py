#!/usr/bin/env python3
"""UKWR GitHub helper (10 Dec 2026, single source plan step 4, D6). THE one way the scripts in this repo call the GitHub
REST API. Before it, the same few lines (address, token, headers, JSON in and out) were typed again in each script.

    from ukwr_gh import gh, call
    gh('/issues?state=open&per_page=50')                     # GET, returns the JSON; raises on an HTTP error
    gh('/issues', {'title': t, 'body': b})                    # POST when data is given
    gh('/issues/7', {'state': 'closed'}, 'PATCH')
    gh('/pulls', repo='ukworkrights/ukworkrights-site', token=other)
    status, data = call('GET', '/contents/x?ref=status')     # never raises: (HTTP status or 0, JSON or None)

repo defaults to GITHUB_REPOSITORY, token to GITHUB_TOKEN (then GH_TOKEN). A path that starts with https:// is used as it
is. Every request names itself as UKWorkRightsChecker. urllib.request.urlopen is looked up on each call, so the tests'
stand-in for it still works."""
import json, os, urllib.error, urllib.request

API = 'https://api.github.com'
UA = 'UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)'


def _request(method, path, data=None, repo=None, token=None):
    repo = repo or os.environ.get('GITHUB_REPOSITORY', 'ukworkrights/ukwr-checks')
    if token is None: token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN', '')
    url = path if path.startswith('https://') else '%s/repos/%s%s' % (API, repo, path)
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json', 'User-Agent': UA}
    if data is not None: headers['Content-Type'] = 'application/json'
    return urllib.request.Request(url, method=method, data=json.dumps(data).encode() if data is not None else None, headers=headers)


def gh(path, data=None, method=None, repo=None, token=None, timeout=30):
    """One call. POST when data is given (unless method says otherwise), GET otherwise. Returns the JSON answer ({} when
    the answer is empty). Raises on an HTTP or network error, like the copies it replaced."""
    rq = _request(method or ('POST' if data is not None else 'GET'), path, data, repo, token)
    with urllib.request.urlopen(rq, timeout=timeout) as r:
        b = r.read()
        return json.loads(b) if b else {}


def call(method, path, data=None, repo=None, token=None, timeout=30):
    """One call that never raises: (HTTP status, JSON or None); (0, None) when GitHub could not be reached."""
    rq = _request(method, path, data, repo, token)
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            b = r.read()
            return getattr(r, 'status', 200), (json.loads(b) if b else None)
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read() or b'null')
        except Exception: return e.code, None
    except Exception:
        return 0, None
