#!/usr/bin/env python3
"""UKWR running cost bars (30 Nov 2026). Free: runs every hour as a GitHub Action in this public repo, no Claude.
Reads the status branch (usage/usage.jsonl from tools/ukwr-usage.py, usage/readings.jsonl, status/runs.jsonl) and
tools/ukwr-costs-config.json, and writes usage/bars.json for the admin app: what site upkeep cost per hour (last 48),
day (last 31), week (last 13, Monday to Sunday) and month (last 12), London time, from the start date (1 Dec 2026).

Each bar: Claude usage units (measured runs, plus estimates for runs that could only give minutes), runs, GitHub script
runs (free), deploys (Netlify credits), and, once two quiet Settings readings have been logged for the current plan,
the % of the weekly limit and the GBP share of the plan that upkeep used. Other bills (Netlify, domains) are spread
evenly per hour. 'unlogged' lists Claude runs from the last 7 days that should have logged a line and did not
(a check with findings that wakes a task, the daily update). Never guesses a figure it has no data for: missing values are null.

  python3 tools/ukwr-usage-bars.py STATUS_DIR OUT_DIR [--save]
        STATUS_DIR = a clone of the status branch. Writes OUT_DIR/bars.json and OUT_DIR/gh-hours.json.
        --save = also upload both to usage/ on the status branch (needs GITHUB_TOKEN with push access)."""
import sys, os, json, datetime, statistics, re, base64
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
UTC = datetime.timezone.utc

def parse(s): return datetime.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
def iso(d): return d.astimezone(UTC).replace(microsecond=0).isoformat().replace('+00:00', 'Z')

def jsonl(path):
    rows = []
    try:
        with open(path, encoding='utf-8') as f:
            for ln in f:
                ln = ln.strip()
                if not ln: continue
                try: rows.append(json.loads(ln))
                except json.JSONDecodeError: pass
    except FileNotFoundError: pass
    return rows

def plan_at(cfg, d):
    day = d.date().isoformat()
    for p in cfg['claudePlans']:
        if p.get('from', '0000') <= day and day <= p.get('until', '9999'): return p
    return cfg['claudePlans'][-1]

def last_reset(cfg, d, tz):
    """The weekly limit's last reset at or before d (London time)."""
    wd = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'].index(cfg['weeklyReset']['weekday'])
    hh, mm = map(int, cfg['weeklyReset']['time'].split(':'))
    loc = d.astimezone(tz)
    r = loc.replace(hour=hh, minute=mm, second=0, microsecond=0) - datetime.timedelta(days=(loc.weekday() - wd) % 7)
    if r > loc: r -= datetime.timedelta(days=7)
    return r

def calibrate(cfg, rows, readings, tz):
    """units per 1% of the weekly limit, per plan, from consecutive QUIET readings in the same limit week."""
    out = {}
    rd = sorted((r for r in readings if r.get('quiet') and isinstance(r.get('weekly'), (int, float))), key=lambda r: r['at'])
    acc = {}
    for a, b in zip(rd, rd[1:]):
        ta, tb = parse(a['at']), parse(b['at'])
        if last_reset(cfg, ta, tz) != last_reset(cfg, tb, tz): continue
        dp = b['weekly'] - a['weekly']
        if dp <= 0: continue
        u = sum(r['_units'] for r in rows if r.get('_units') and ta < r['_at'] <= tb)
        if u <= 0: continue
        name = (b.get('plan') or plan_at(cfg, tb)['name'])
        s = acc.setdefault(name, [0.0, 0.0, 0])
        s[0] += u; s[1] += dp; s[2] += 1
    for name, (u, dp, n) in acc.items():
        out[name] = {'unitsPerPercent': round(u / dp), 'pairs': n}
    return out

def unlogged(status_dir, cfg, rows, now, start, tz):
    """Runs that should have logged a cost line but did not (1 Dec 2026, owner's yes 11:08): a GitHub check with
    findings wakes a Claude task, and the daily update runs every morning. A run is flagged when no line from that
    task is in the log within the grace window. The after publish task is started from the private site repo, which
    this public repo can't see, so the daily update catches up its runs instead."""
    # 10 Dec 2026 (single source plan step 3a): which checks wake which task comes from the one list of checks
    # (tools/ukwr-checks-registry.json "wakes"), not from a list in ukwr-costs-config.json. That list had left out the dates
    # check, the download watch and the 30 Nov law changes. A check that can wake either of two tasks (the 30 Nov law changes:
    # A or C) counts as logged when either task logged a line.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ukwr_registry
    wake = ukwr_registry.cost_wakes()
    grace = datetime.timedelta(hours=cfg.get('unloggedGraceHours', 3))
    since = max(start, now - datetime.timedelta(days=7))
    by_who = {}
    for r in rows: by_who.setdefault(r['who'], []).append(parse(r['started']) if r.get('started') else r['_at'])
    def logged(who, a, b): return any(a - datetime.timedelta(minutes=10) <= t <= b for t in by_who.get(who, []))
    out = []
    for g in jsonl(os.path.join(status_dir, 'status', 'runs.jsonl')):
        whos = wake.get(g.get('job'))
        if not whos or g.get('result') != 'findings': continue
        try: t = parse(g['ran_at'])
        except Exception: continue
        if t < since or t + grace > now: continue
        if not any(logged(w, t, t + grace) for w in whos):
            out.append({'who': ' or '.join(whos), 'expectedAt': iso(t), 'why': '%s found something at %s' % (g['job'], t.astimezone(tz).strftime('%a %d %b %H:%M'))})
    du = cfg.get('dailyUpdate')
    if du:
        hh, mm = map(int, du['time'].split(':'))
        loc = since.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        while loc <= now:
            a = loc.replace(hour=hh, minute=mm)
            if a >= since and a + grace <= now and not logged(du['who'], a, a + grace):
                out.append({'who': du['who'], 'expectedAt': iso(a), 'why': 'daily run on ' + a.strftime('%a %d %b')})
            loc = (loc + datetime.timedelta(days=1, hours=2)).replace(hour=0)
    return sorted(out, key=lambda x: x['expectedAt'])

def build(status_dir, cfg, now=None):
    tz = ZoneInfo(cfg.get('tz', 'Europe/London'))
    now = now or datetime.datetime.now(UTC)
    start = parse(cfg['start'])
    rows = []
    for r in jsonl(os.path.join(status_dir, 'usage', 'usage.jsonl')):
        try: r['_at'] = parse(r['at'])
        except Exception: continue
        if r['_at'] < start or r['_at'] > now + datetime.timedelta(minutes=5): continue
        if r.get('kind') not in ('task', 'chat'): continue
        rows.append(r)
    # One run, one row: the daily update logs other tasks' last runs afterwards (with --started); a task that logged itself wins.
    seen = {}
    for r in rows:
        k = (r.get('who'), r.get('started')) if r.get('started') else None
        if not k: continue
        if k not in seen or (r.get('measured') and not seen[k].get('measured')): seen[k] = r
    rows = [r for r in rows if not r.get('started') or seen.get((r.get('who'), r.get('started'))) is r]
    readings = jsonl(os.path.join(status_dir, 'usage', 'readings.jsonl'))

    # Estimate units for runs that could only give minutes: median units per minute of measured runs (same task first).
    rate_all = [r['units'] / r['minutes'] for r in rows if r.get('measured') and r.get('units') and r.get('minutes')]
    by_who = {}
    for r in rows:
        if r.get('measured') and r.get('units') and r.get('minutes'): by_who.setdefault(r['who'], []).append(r['units'] / r['minutes'])
    for r in rows:
        if r.get('measured') and isinstance(r.get('units'), (int, float)): r['_units'] = r['units']; r['_est'] = False
        elif r.get('minutes') is not None:
            rates = by_who.get(r['who']) or rate_all
            r['_units'] = round(statistics.median(rates) * r['minutes']) if rates else None
            r['_est'] = True
        else: r['_units'] = None; r['_est'] = True

    cal = calibrate(cfg, rows, readings, tz)

    # GitHub script runs (free): keep our own hourly counts, as status/runs.jsonl only holds the newest runs.
    gh_path = os.path.join(status_dir, 'usage', 'gh-hours.json')
    try: gh = json.load(open(gh_path, encoding='utf-8'))
    except Exception: gh = {}
    fresh = {}
    for r in jsonl(os.path.join(status_dir, 'status', 'runs.jsonl')):
        try: d = parse(r['ran_at'])
        except Exception: continue
        if d < start: continue
        k = d.astimezone(tz).strftime('%Y-%m-%dT%H')
        fresh[k] = fresh.get(k, 0) + 1
    for k, v in fresh.items(): gh[k] = max(gh.get(k, 0), v)
    cutoff = (now - datetime.timedelta(days=400)).astimezone(tz).strftime('%Y-%m-%dT%H')
    gh = {k: v for k, v in sorted(gh.items()) if k >= cutoff}

    bills_month = round(sum(b.get('gbpPerMonth') or 0 for b in cfg['bills']), 2)
    deploy_re = re.compile(re.escape(cfg.get('deployWho', 'after publish')), re.I)

    def bucket(a, b, label):
        """a, b = aware datetimes [a, b). Sums everything in it."""
        a_ = max(a, start); b_ = min(b, now)
        inrows = [r for r in rows if a <= r['_at'] < b]
        known = [r['_units'] for r in inrows if r['_units'] is not None]
        units = round(sum(known)) if known else 0
        est_units = round(sum(r['_units'] for r in inrows if r['_est'] and r['_units'] is not None))
        hrs = max(0.0, (b_ - a_).total_seconds() / 3600)
        ghn = 0
        h = a.astimezone(tz).replace(minute=0, second=0, microsecond=0)
        while h < b:
            ghn += gh.get(h.strftime('%Y-%m-%dT%H'), 0); h += datetime.timedelta(hours=1)
        plan = plan_at(cfg, a if a >= start else start)
        upp = (cal.get(plan['name']) or {}).get('unitsPerPercent')
        pct = round(units / upp, 2) if upp else None
        gbp_claude = round(pct / 100 * plan['gbpPerMonth'] * 12 / 52, 2) if pct is not None else None
        gbp_other = round(bills_month * 12 / 365.25 / 24 * hrs, 2)
        top = {}
        for r in inrows:
            if r['_units']: top[r['who']] = top.get(r['who'], 0) + r['_units']
        return {'label': label, 'from': iso(a), 'to': iso(b), 'units': units, 'estimatedUnits': est_units,
                'runs': len(inrows), 'measuredRuns': sum(1 for r in inrows if not r['_est']),
                'unknownRuns': sum(1 for r in inrows if r['_units'] is None),
                'chatRuns': sum(1 for r in inrows if r['kind'] == 'chat'),
                'minutes': round(sum(r.get('minutes') or 0 for r in inrows), 1),
                'githubRuns': ghn, 'deploys': sum(1 for r in inrows if r['kind'] == 'task' and deploy_re.search(r['who'])),
                'netlifyCredits': cfg.get('netlifyCreditsPerDeploy', 15) * sum(1 for r in inrows if r['kind'] == 'task' and deploy_re.search(r['who'])),
                'plan': plan['name'], 'weeklyPercent': pct, 'gbpClaude': gbp_claude, 'gbpOther': gbp_other,
                'gbp': round(gbp_claude + gbp_other, 2) if gbp_claude is not None else None,
                'top': [{'who': w, 'units': round(u)} for w, u in sorted(top.items(), key=lambda x: -x[1])[:3]]}

    loc = now.astimezone(tz)
    def L(y, m, d, h=0): return datetime.datetime(y, m, d, h, tzinfo=tz)
    hours, days, weeks, months = [], [], [], []
    h0 = loc.replace(minute=0, second=0, microsecond=0)
    for i in range(47, -1, -1):
        a = h0 - datetime.timedelta(hours=i)
        if a + datetime.timedelta(hours=1) <= start: continue
        hours.append(bucket(a, a + datetime.timedelta(hours=1), a.strftime('%a %H:00')))
    d0 = L(loc.year, loc.month, loc.day)
    for i in range(30, -1, -1):
        a = (d0 - datetime.timedelta(days=i)); a = L(a.year, a.month, a.day)
        b = a + datetime.timedelta(days=1); b = L(b.year, b.month, b.day)
        if b <= start: continue
        days.append(bucket(a, b, a.strftime('%a %d %b')))
    w0 = d0 - datetime.timedelta(days=d0.weekday())
    for i in range(12, -1, -1):
        a = w0 - datetime.timedelta(days=7 * i); a = L(a.year, a.month, a.day)
        b = a + datetime.timedelta(days=7); b = L(b.year, b.month, b.day)
        if b <= start: continue
        weeks.append(bucket(a, b, 'w/c ' + a.strftime('%d %b')))
    y, m = loc.year, loc.month
    ms = []
    for i in range(12):
        ms.append((y, m)); m -= 1
        if m == 0: y, m = y - 1, 12
    for (y, m) in reversed(ms):
        a = L(y, m, 1); b = L(y + (m == 12), m % 12 + 1, 1)
        if b <= start: continue
        months.append(bucket(a, b, a.strftime('%b %Y')))

    per_who = {}
    month_a = L(loc.year, loc.month, 1)
    for r in rows:
        if r['_at'] >= month_a:
            s = per_who.setdefault(r['who'], {'who': r['who'], 'runs': 0, 'units': 0, 'measuredRuns': 0})
            s['runs'] += 1; s['units'] += r['_units'] or 0; s['measuredRuns'] += 0 if r['_est'] else 1
    plan = plan_at(cfg, now)
    rd_last = sorted(readings, key=lambda r: r.get('at', ''))[-1:] or [None]
    out = {'at': iso(now), 'by': 'UKWR running cost bars (GitHub, free)', 'start': cfg['start'], 'tz': cfg.get('tz'),
           'unitsNote': 'Usage units weigh tokens the way usage is charged: input 1x, cache writes 2x, cache reads 0.1x, output 5x.',
           'plan': {'name': plan['name'], 'gbpPerMonth': plan['gbpPerMonth'], 'sharedWithOtherProjects': True},
           'bills': cfg['bills'], 'billsGbpPerMonth': bills_month,
           'calibration': cal.get(plan['name']), 'calibrationAll': cal,
           'calibrationNote': None if cal.get(plan['name']) else 'Waiting for two quiet Settings, Usage readings on %s, so %% of limit and GBP for Claude are not shown yet.' % plan['name'],
           'latestReading': rd_last[0],
           'hourly': hours, 'daily': days, 'weekly': weeks, 'monthly': months,
           'thisMonthByTask': sorted(per_who.values(), key=lambda s: -s['units']),
           'loggedRunsTotal': len(rows),
           'unlogged': unlogged(status_dir, cfg, rows, now, start, tz)}
    return out, gh

def save(path, content, msg):
    import urllib.request, urllib.error
    tok = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN', '')
    repo = os.environ.get('GITHUB_REPOSITORY', 'ukworkrights/ukwr-checks')
    def call(method, p, data=None):
        rq = urllib.request.Request('https://api.github.com/repos/%s%s' % (repo, p), method=method,
            data=json.dumps(data).encode() if data is not None else None,
            headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json', 'User-Agent': 'UKWorkRightsChecker/1.0'})
        try:
            with urllib.request.urlopen(rq, timeout=30) as r: return r.status, json.loads(r.read() or b'null')
        except urllib.error.HTTPError as e: return e.code, None
    for _ in range(4):
        st, j = call('GET', '/contents/%s?ref=status' % path)
        data = {'message': msg, 'branch': 'status', 'content': base64.b64encode(content.encode()).decode()}
        if st == 200 and j: data['sha'] = j['sha']
        st, _ = call('PUT', '/contents/' + path, data)
        if st in (200, 201): return True
        if st not in (409, 422): return False
    return False

def main(argv):
    if len(argv) < 3: print(__doc__); return 1
    cfg = json.load(open(os.path.join(HERE, 'ukwr-costs-config.json'), encoding='utf-8'))
    out, gh = build(argv[1], cfg)
    os.makedirs(argv[2], exist_ok=True)
    bj = json.dumps(out, indent=1); gj = json.dumps(gh, separators=(',', ':'))
    open(os.path.join(argv[2], 'bars.json'), 'w').write(bj)
    open(os.path.join(argv[2], 'gh-hours.json'), 'w').write(gj)
    m = out['monthly'][-1] if out['monthly'] else {}
    print('bars: %d logged runs since %s; this month %s units, %s runs, %s GitHub runs; calibrated: %s; did not log (7 days): %d'
          % (out['loggedRunsTotal'], out['start'][:10], m.get('units'), m.get('runs'), m.get('githubRuns'), bool(out['calibration']), len(out['unlogged'])))
    if '--save' in argv:
        ok = save('usage/gh-hours.json', gj, 'usage: GitHub run hours') and save('usage/bars.json', bj, 'usage: bars')
        print('saved to the status branch' if ok else 'NOT SAVED to the status branch'); return 0 if ok else 1
    return 0

if __name__ == '__main__':
    sys.exit(main(sys.argv))
