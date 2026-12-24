#!/usr/bin/env python3
"""UKWR looks test (5 Dec 2026). Offline tests for the free looks added in the phone-first plan (parts 5, 7a, 7b):
the inbox look's no-secrets path, the 30 Nov law changes check against canned pages (a fake curl on PATH), the part-quote
count against a tiny status branch, the download watch against canned Word files, and the status writer's handling of their rows. Run by the smoke test. Needs no network.
Usage: ukwr-looks-test.py        (exit 0 = all passed)"""
import os, sys, json, subprocess, tempfile, shutil, stat

HERE = os.path.dirname(os.path.abspath(__file__))
fails = []
def check(name, cond, extra=''):
    print(('ok   ' if cond else 'FAIL ') + name + (' ' + extra if extra and not cond else ''))
    if not cond: fails.append(name)
def run(cmd, env=None, cwd=None):
    e = dict(os.environ); e.update(env or {})
    r = subprocess.run(cmd, capture_output=True, text=True, env=e, cwd=cwd, timeout=120)
    return r.returncode, (r.stdout + r.stderr)

tmp = tempfile.mkdtemp(prefix='ukwr-looks-')
try:
    # 1. inbox look without mailbox secrets: not set up yet (heads-up, exit 0, 5 Dec 2026), no wake attempted
    out = os.path.join(tmp, 'il'); st = os.path.join(tmp, 'st'); os.makedirs(st)
    rc, log = run([sys.executable, os.path.join(HERE, 'ukwr-inbox-look.py'), out, st], env={'GMAIL_USER': '', 'GMAIL_APP_PASSWORD': ''})
    rep = json.load(open(os.path.join(out, 'report.json')))
    check('inbox look: no secrets gives heads-up (not set up yet) and exit 0', rc == 0 and rep['result'] == 'heads-up' and 'GMAIL_USER' in rep['why'], log[-200:])
    check('inbox look: report never holds a subject, sender or body', not any(k in json.dumps(rep).lower() for k in ('subject', 'from:', 'body')))

    # 1b. inbox look v2 (19 Dec 2026, the owner: "update my email look to include everything"): canned emails, no mailbox.
    # Every email counts; listed senders are counted by name; an official email's links are matched to the quoted pages
    # (a tracked link followed, a GOV.UK part folded to its guide); a matched page GitHub cannot read goes on the unread list.
    import gzip
    st2 = os.path.join(tmp, 'st2'); os.makedirs(os.path.join(st2, 'page-watch')); os.makedirs(os.path.join(st2, 'status'))
    json.dump({'ran_at': '2026-12-18T13:20:00+00:00', 'counts': {'newest_uid': 4}}, open(os.path.join(st2, 'status', 'inbox-look.json'), 'w'))
    with gzip.open(os.path.join(st2, 'page-watch', 'fingerprints.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'https://www.mygov.scot/foster-care': {}, 'https://www.gov.uk/holiday-entitlement-rights': {}, 'https://www.gov.uk/other': {}}, f)
    json.dump({'unread': [{'url': 'https://www.mygov.scot/foster-care', 'status': '202', 'boxes': 3}]}, open(os.path.join(st2, 'page-watch', 'report-latest.json'), 'w'))
    eml = lambda frm, body: 'From: %s\nSubject: Private words\nContent-Type: text/html; charset=utf-8\n\n%s' % (frm, body)
    mail = [
        {'uid': 3, 'from': 'noreply@notifications.gov.scot', 'eml': eml('noreply@notifications.gov.scot', '<a href="https://www.mygov.scot/old">old</a>')},
        {'uid': 5, 'from': 'gov.scot <noreply@notifications.gov.scot>', 'eml': eml('noreply@notifications.gov.scot',
            '<a href="https://www.mygov.scot/foster-care/?utm_source=x">a</a> <a href="https://lnks.gd/l/abc">b</a> <a href="https://www.gov.scot/news/x">c</a>')},
        {'uid': 6, 'from': 'LinkedIn <newsletters-noreply@linkedin.com>', 'eml': eml('newsletters-noreply@linkedin.com', '<a href="https://www.gov.uk/other">o</a>')},
        {'uid': 7, 'from': 'A Friend <friend@example.com>', 'eml': eml('friend@example.com', '<a href="https://www.gov.uk/other">o</a>')}]
    mf = os.path.join(tmp, 'mail.json'); json.dump(mail, open(mf, 'w'))
    ff = os.path.join(tmp, 'follow.json'); json.dump({'https://lnks.gd/l/abc': 'https://www.gov.uk/holiday-entitlement-rights/entitlement'}, open(ff, 'w'))
    out2 = os.path.join(tmp, 'il2')
    rc, log = run([sys.executable, os.path.join(HERE, 'ukwr-inbox-look.py'), out2, st2],
                  env={'GMAIL_USER': 'x@example.com', 'GMAIL_APP_PASSWORD': 'abcd', 'UKWR_INBOX_TEST_MAIL': mf, 'UKWR_INBOX_TEST_FOLLOW': ff,
                       'UKWR_INBOX_GAP': '0', 'ROUTINE_INBOX_URL': '', 'ROUTINE_INBOX_TOKEN': '', 'ROUTINE_C_URL': '', 'ROUTINE_C_TOKEN': '', 'UKWR_SITE_READ_TOKEN': ''})
    rep = json.load(open(os.path.join(out2, 'report.json'))); c = rep['counts']
    check('inbox look v2: every new email counts (3 after the last look, the older one left out)', rc == 0 and c.get('new_mail') == 3, log[-300:])
    check('inbox look v2: listed senders counted by name, the friend not', c.get('listed') == {'LinkedIn newsletters': 1, 'gov.scot daily news update': 1} and c.get('news') == 1, json.dumps(c))
    check('inbox look v2: official links matched (query cut, tracked link followed, GOV.UK part folded), news links never matched',
          rep.get('matched') == ['https://www.mygov.scot/foster-care', 'https://www.gov.uk/holiday-entitlement-rights'], json.dumps(rep.get('matched')))
    check('inbox look v2: a matched page GitHub cannot read is on the unread list for the home reader',
          [x['url'] for x in rep.get('unread', [])] == ['https://www.mygov.scot/foster-care'] and rep['unread'][0]['status'] == '202')
    check('inbox look v2: report never holds a subject, a sender address or an email\'s words',
          not any(k in json.dumps(rep).lower() for k in ('subject', 'from:', 'body', 'private words', 'friend', 'notifications.gov.scot', 'linkedin.com')))
    check('inbox look v2: findings with nothing woken when the wake secrets are missing', rep['result'] == 'findings' and 'not set up' in rep['why'], rep['why'])

    # 1c. the Brief writer keeps the news list the inbox task wrote to news.json (19 Dec 2026): at most 15, none older than 7 days
    import importlib.util, datetime
    spec = importlib.util.spec_from_file_location('ukwr_brief_t', os.path.join(HERE, 'ukwr-brief.py')); bm = importlib.util.module_from_spec(spec); spec.loader.exec_module(bm)
    bm.gh = lambda path: []
    bd = os.path.join(tmp, 'brief'); os.makedirs(bd); bp = os.path.join(bd, 'brief.json'); json.dump({'needsYou': []}, open(bp, 'w'))
    td = datetime.date.today()
    items = [{'title': 'Item %d' % i, 'link': 'https://example.org/%d' % i, 'from': 'The Week', 'date': td.isoformat()} for i in range(20)]
    items.append({'title': 'Old', 'link': 'https://example.org/old', 'from': 'The Week', 'date': (td - datetime.timedelta(days=8)).isoformat()})
    json.dump({'items': [{'link': 'no title'}, items[-1]] + items[:-1]}, open(os.path.join(bd, 'news.json'), 'w'))
    keep_argv = sys.argv; sys.argv = ['ukwr-brief.py', bp]; bm.main(); sys.argv = keep_argv
    nw = json.load(open(bp)).get('news')
    check('brief: news from news.json, at most 15, nothing older than 7 days or without a title', isinstance(nw, list) and len(nw) == 15 and all(n['title'] != 'Old' for n in nw), json.dumps(nw)[:200])

    # 2. the 30 Nov law changes check against canned pages: a fake curl answers from files by URL
    fake = os.path.join(tmp, 'bin'); os.makedirs(fake)
    pages = os.path.join(tmp, 'pages'); os.makedirs(pages)
    def page(name, text): open(os.path.join(pages, name), 'w', encoding='utf-8').write(text)
    unapplied = ('<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation" xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata">'
                 '<ukm:Metadata><ukm:UnappliedEffects><ukm:UnappliedEffect RequiresApplied="true" AffectingURI="http://www.legislation.gov.uk/id/%s" AffectedProvisions="reg. 3" Type="words substituted"/></ukm:UnappliedEffects></ukm:Metadata>'
                 '<Body><P>%s</P></Body></Legislation>')
    applied = ('<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation" xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata">'
               '<ukm:Metadata><dc:modified xmlns:dc="http://purl.org/dc/elements/1.1/">2026-12-07</dc:modified></ukm:Metadata><Body><P>%s</P></Body></Legislation>')
    page('uksi_2025_1042_regulation_3_data.xml', unapplied % ('uksi/2026/1195', 'take steps to make safe as a matter of urgency'))          # item 1: not yet
    page('uksi_2020_312_regulation_3_data.xml', applied % 'the landlord must ensure that any investigative or remedial work is done')     # item 2: applied, old words gone
    page('nisr_2004_63_regulation_36_data.xml', unapplied % ('nisr/2026/178', 'for a period of two years from the date of that check'))  # item 3: not yet
    page('articles_small-claims-process', '<html><body><p>You can make a small claim for up to £30,000 in Northern Ireland.</p></body></html>')     # item 4: still says
    page('guide-repairs-damp-mould-england.html', '<html><body>box <a href="https://www.legislation.gov.uk/uksi/2026/1196/regulation/4">SI 2026/1196</a></body></html>')   # still carries the amending box
    page('guide-landlord-obligations-england.html', '<html><body>no amending box here</body></html>')
    curl = os.path.join(fake, 'curl')
    open(curl, 'w').write('#!/usr/bin/env python3\nimport sys,os,re\nargs=sys.argv[1:]\nurl=[a for a in args if a.startswith("http")][-1]\n'
                          'name=re.sub(r"^https?://[^/]+/","",url).rstrip("/").replace("/","_")\n'
                          'p=os.path.join(%r,name)\nw="\\n%%{http_code}" in " ".join(args)\n'
                          'if os.path.exists(p):\n    sys.stdout.write(open(p,encoding="utf-8").read()+("\\n200" if w else ""))\nelse:\n    sys.stdout.write("\\n404" if w else "")\n' % pages)
    os.chmod(curl, os.stat(curl).st_mode | stat.S_IEXEC)
    out = os.path.join(tmp, 'la')
    rc, log = run([sys.executable, os.path.join(HERE, 'ukwr-law-applied.py'), out, st, '--dry-run'],
                  env={'PATH': fake + os.pathsep + os.environ.get('PATH', ''), 'UKWR_PAUSE': '0'})
    rep = json.load(open(os.path.join(out, 'report.json')))
    states = {x['id']: x['state'] for x in rep['items']}
    check('law applied: item still listed as yet to be applied is not_yet', states.get('awaab-law-reg3') == 'not_yet', json.dumps(states))
    check('law applied: applied change with the amending box still on a guide is applied_todo', states.get('electrical-safety-reg3') == 'applied_todo', json.dumps(states))
    check('law applied: applied_todo names only the guide that still carries the box', [x for x in rep['items'] if x['id'] == 'electrical-safety-reg3'][0].get('guides_todo') == ['guide-repairs-damp-mould-england.html'])
    check('law applied: nidirect page with the words is still_says', states.get('small-claims-ni-nidirect') == 'still_says')
    check('law applied: result is findings with one finding', rep['result'] == 'findings' and rep['counts']['changed'] == 1 and rc == 0, log[-200:])
    # nidirect changes its words, and the amending box comes off: done, and a nidirect finding
    page('articles_small-claims-process', '<html><body><p>You can make a small claim for up to £60,000 in Northern Ireland.</p></body></html>')
    page('guide-repairs-damp-mould-england.html', '<html><body>re-quoted box, amending box gone</body></html>')
    rc, log = run([sys.executable, os.path.join(HERE, 'ukwr-law-applied.py'), out, st, '--dry-run'],
                  env={'PATH': fake + os.pathsep + os.environ.get('PATH', ''), 'UKWR_PAUSE': '0'})
    rep = json.load(open(os.path.join(out, 'report.json')))
    states = {x['id']: x['state'] for x in rep['items']}
    check('law applied: guide without the amending link is done', states.get('electrical-safety-reg3') == 'done', json.dumps(states))
    check('law applied: nidirect without the words is changed, with today\'s sentence', states.get('small-claims-ni-nidirect') == 'changed' and '£60,000' in [x for x in rep['items'] if x['id'] == 'small-claims-ni-nidirect'][0]['detail'])
    # everything unread: check looks broken, exit 1
    shutil.rmtree(pages); os.makedirs(pages)
    rc, log = run([sys.executable, os.path.join(HERE, 'ukwr-law-applied.py'), out, st, '--dry-run'],
                  env={'PATH': fake + os.pathsep + os.environ.get('PATH', ''), 'UKWR_PAUSE': '0'})
    rep = json.load(open(os.path.join(out, 'report.json')))
    check('law applied: nothing readable is check looks broken and exit 1', rc == 1 and rep['result'] == 'check looks broken')

    # 3. the part-quote count on a tiny status branch
    lb = os.path.join(st, 'law-box-check'); os.makedirs(lb)
    json.dump({'after': 'x', 'rounds': '0', 'at': '2026-12-05T08:59:04+00:00', 'open': {
        'part_quote|guide-a.html|https://www.legislation.gov.uk/uksi/2020/312/regulation/3|unit1': '2026-12-04',
        'part_quote|guide-a.html|https://www.legislation.gov.uk/uksi/2020/312/regulation/4|unit2': '2026-11-20',
        'part_quote|guide-b.html|https://www.legislation.gov.uk/asp/2016/21/section/2|unit3': '2026-12-03',
        'extent|guide-c.html|https://www.legislation.gov.uk/ukpga/1996/18/section/1|x': '2026-12-01'}}, open(os.path.join(lb, 'state.json'), 'w'))
    json.dump({'at': '2026-12-05T08:59:04+00:00', 'left_this_round': 4399, 'kinds': {'part_quote': 2}}, open(os.path.join(lb, 'report-latest.json'), 'w'))
    out = os.path.join(tmp, 'pq')
    rc, log = run([sys.executable, os.path.join(HERE, 'ukwr-part-quote-count.py'), out, st])
    rep = json.load(open(os.path.join(out, 'report.json'))); c = rep['counts']
    check('part-quote count: open, guides and top guide', c['open'] == 3 and c['guides'] == 2 and c['top_guides'][0] == ['guide-a.html', 2], json.dumps(c))
    check('part-quote count: top law groups provisions of one law', c['top_laws'][0] == ['uksi/2020/312', 2], json.dumps(c['top_laws']))
    check('part-quote count: whole trip not done while rounds is 0', c['whole_trip_done'] is False and rep['result'] == 'ok' and rc == 0)
    # the status writer copies result, why and counts for these jobs
    stw = os.path.join(tmp, 'stw'); os.makedirs(stw)
    rc, log = run([sys.executable, os.path.join(HERE, 'ukwr-status-write.py'), 'part-quote-count', out, stw, '0', 'local', '7', 'test'])
    row = json.load(open(os.path.join(stw, 'status', 'part-quote-count.json')))
    check('status writer: part-quote-count row carries the counts and why', rc == 0 and row['result'] == 'ok' and row['counts'].get('open') == 3 and 'part-quote findings open' in row['why'], log[-200:])
    rc, log = run([sys.executable, os.path.join(HERE, 'ukwr-status-write.py'), 'inbox-look', os.path.join(tmp, 'il'), stw, '1', 'local', '1', 'test'])
    row = json.load(open(os.path.join(stw, 'status', 'inbox-look.json')))
    check('status writer: a failed inbox look turns the row red (exit 1)', rc == 1 and row['result'] == 'failed')
    # 4. the download watch (5 Dec 2026, card #229) against canned files: a copy of the script with a test table, a binary-safe fake curl
    import zipfile, io
    def docx(lines):
        b = io.BytesIO(); z = zipfile.ZipFile(b, 'w')
        z.writestr('word/document.xml', '<w:document><w:body>' + ''.join('<w:p><w:r><w:t>%s</w:t></w:r></w:p>' % l for l in lines) + '</w:body></w:document>')
        z.close(); return b.getvalue()
    dt = os.path.join(tmp, 'dwt'); os.makedirs(os.path.join(dt, 'ukwr-download-watch'))
    shutil.copy(os.path.join(HERE, 'ukwr-download-watch.py'), dt)
    shutil.copy(os.path.join(HERE, 'ukwr_polite.py'), dt)   # 9 Dec 2026: the robots.txt helper it imports
    shutil.copy(os.path.join(HERE, 'ukwr_wake.py'), dt)   # 10 Dec 2026: the one wake helper (single source plan step 2)
    shutil.copy(os.path.join(HERE, 'ukwr_notice.py'), dt)   # 10 Dec 2026: the notice helper it writes its issue words with (single source plan step 4)
    dp = os.path.join(tmp, 'dwpages'); os.makedirs(dp)
    def put(name, data): open(os.path.join(dp, name), 'wb').write(data if isinstance(data, bytes) else data.encode())
    put('templates', '<a href="/files/2026-07/Letter-template.docx">Word</a> <a href="/files/Form_2.docx">Word</a>')
    put('files_2026-07_Letter-template.docx', docx(['Dear [name],', 'I am writing to appeal.']))
    put('files_Form_2.docx', docx(['Form one']))
    json.dump({'items': [{'id': 'letter', 'name': 'Letter', 'page': 'https://ex.gov/templates', 'file': 'https://ex.gov/files/2026-07/Letter-template.docx', 'stem': 'lettertemplate', 'words_sha256': '', 'pages': ['letter-x.html']},
                         {'id': 'form', 'name': 'Form', 'page': 'https://ex.gov/templates', 'file': 'https://ex.gov/files/Form_2.docx', 'stem': 'form', 'words_sha256': '', 'pages': []}]},
              open(os.path.join(dt, 'ukwr-download-watch.json'), 'w'))
    dcurl = os.path.join(tmp, 'dbin'); os.makedirs(dcurl)
    open(os.path.join(dcurl, 'curl'), 'w').write('#!/usr/bin/env python3\nimport sys,os,re\nargs=sys.argv[1:]\nurl=[a for a in args if a.startswith("http")][-1]\n'
        'name=re.sub(r"^https?://[^/]+/","",url).rstrip("/").replace("/","_")\np=os.path.join(%r,name)\nw="\\n%%{http_code}" in " ".join(args)\n'
        'if os.path.exists(p):\n    sys.stdout.buffer.write(open(p,"rb").read()+(b"\\n200" if w else b""))\nelse:\n    sys.stdout.write("\\n404" if w else "")\n' % dp)
    os.chmod(os.path.join(dcurl, 'curl'), 0o755)
    denv = {'PATH': dcurl + os.pathsep + os.environ.get('PATH', ''), 'UKWR_PAUSE': '0'}
    rc, log = run([sys.executable, os.path.join(dt, 'ukwr-download-watch.py'), '--rebase', 'all'], env=denv)
    check('download watch: --rebase writes the words and sha256', rc == 0 and os.path.exists(os.path.join(dt, 'ukwr-download-watch', 'letter.txt')) and json.load(open(os.path.join(dt, 'ukwr-download-watch.json')))['items'][0]['words_sha256'], log[-200:])
    out = os.path.join(tmp, 'dw')
    rc, log = run([sys.executable, os.path.join(dt, 'ukwr-download-watch.py'), out, st, '--dry-run'], env=denv)
    rep = json.load(open(os.path.join(out, 'report.json')))
    check('download watch: same words is ok, and today\'s files are saved', rc == 0 and rep['result'] == 'ok' and rep['counts']['same'] == 2 and os.path.exists(os.path.join(out, 'files', 'letter.docx')), log[-200:])
    put('files_2026-07_Letter-template.docx', docx(['Dear [name],', 'I am writing to formally appeal.']))
    rc, log = run([sys.executable, os.path.join(dt, 'ukwr-download-watch.py'), out, st, '--dry-run'], env=denv)
    rep = json.load(open(os.path.join(out, 'report.json'))); x = [i for i in rep['items'] if i['id'] == 'letter'][0]
    check('download watch: changed words are a finding with the lines added and taken out', rep['result'] == 'findings' and x['state'] == 'changed' and x['added'] == ['I am writing to formally appeal.'] and x['taken_out'] == ['I am writing to appeal.'], json.dumps(x)[:300])
    check('download watch: task A only for a file a page quotes', rep['woken'] == ['dry run: 1 for task A, nobody woken'], json.dumps(rep['woken']))
    put('templates', '<a href="/files/2026-12/Letter-template.docx">Word</a> <a href="/files/Form_2.docx">Word</a>')
    put('files_2026-12_Letter-template.docx', docx(['Dear [name],', 'I am writing to appeal.']))
    rc, log = run([sys.executable, os.path.join(dt, 'ukwr-download-watch.py'), out, st, '--dry-run'], env=denv)
    rep = json.load(open(os.path.join(out, 'report.json'))); x = [i for i in rep['items'] if i['id'] == 'letter'][0]
    check('download watch: a new upload with the same words is moved', x['state'] == 'moved' and '2026-12' in x['file_now'], json.dumps(x)[:300])
    put('templates', '<p>no links</p>')
    rc, log = run([sys.executable, os.path.join(dt, 'ukwr-download-watch.py'), out, st, '--dry-run'], env=denv)
    rep = json.load(open(os.path.join(out, 'report.json'))); x = [i for i in rep['items'] if i['id'] == 'form'][0]
    check('download watch: page no longer linking the file is link_gone', x['state'] == 'link_gone', json.dumps(x)[:300])
    stw2 = os.path.join(tmp, 'stw2'); os.makedirs(stw2)
    rc, log = run([sys.executable, os.path.join(HERE, 'ukwr-status-write.py'), 'download-watch', out, stw2, '0', 'local', '1', 'test'])
    row = json.load(open(os.path.join(stw2, 'status', 'download-watch.json')))
    check('status writer: download watch row is findings and the files are on the status branch', row['result'] == 'findings' and os.path.exists(os.path.join(stw2, 'download-watch', 'files', 'letter.docx')), log[-200:])
    # 24 Dec 2026: listing items (files a site's robots.txt says not to open): only the page is read, the file never
    tb = os.path.join(dt, 'ukwr-download-watch.json'); keep = open(tb).read()
    def ni(size, date, name='Fees%20list.pdf'): put('pub', '<p>Date published: 1 March 2026</p><p>Last updated: %s</p><a href="https://ni.gov/sites/default/files/2026-03/%s" class="file-link">Fees list<span class="meta">Adobe PDF (%s)</span></a>' % (date, name, size))
    json.dump({'items': [{'id': 'ni-fees', 'kind': 'listing', 'name': '', 'page': 'https://ni.gov/pub', 'file': 'https://ni.gov/sites/default/files/2026-03/Fees%20list.pdf', 'boxes': 3, 'pages': ['guide-x.html']}]}, open(tb, 'w'))
    def look():
        rc, log = run([sys.executable, os.path.join(dt, 'ukwr-download-watch.py'), out, st, '--dry-run'], env=denv)
        rep = json.load(open(os.path.join(out, 'report.json'))); return rep, rep['items'][0]
    ni('10 KB', '2 March 2026')
    rc, log = run([sys.executable, os.path.join(dt, 'ukwr-download-watch.py'), '--rebase', 'all'], env=denv)
    b = json.load(open(tb))['items'][0]
    check('download watch: --rebase of a listing item keeps the link words, size and dates', (b['name'], b['size_shown'], b['dates']) == ('Fees list', 'Adobe PDF (10 KB)', '1 March 2026 / 2 March 2026'), json.dumps(b))
    rep, x = look()
    check('download watch: a listing item that has not moved is the same, with the file never fetched', rep['result'] == 'ok' and x['state'] == 'same' and rep['counts']['requests'] == 1, json.dumps(x))
    ni('11 KB', '2 March 2026'); rep, x = look()
    check('download watch: a new size at the same address is a finding, and nobody is woken', x['state'] == 'changed' and '11 KB' in x['detail'] and rep['woken'] == ['dry run: 0 for task A, nobody woken'], json.dumps(x))
    check('download watch: its issue asks a person to open the file', any('may not open' in str(l) for l in rep['notice']['lines']) and any('3 boxes' in str(l) for l in rep['notice']['lines']), json.dumps(rep['notice'])[:400])
    ni('10 KB', '9 April 2026'); rep, x = look()
    check('download watch: a new date on the page is a finding', x['state'] == 'changed' and '9 April 2026' in x['detail'], json.dumps(x))
    ni('10 KB', '2 March 2026', 'Fees-new.pdf'); rep, x = look()
    check('download watch: a page that links another file instead is link_gone', x['state'] == 'link_gone', json.dumps(x))
    open(tb, 'w').write(keep)
    shutil.rmtree(dp); os.makedirs(dp)
    rc, log = run([sys.executable, os.path.join(dt, 'ukwr-download-watch.py'), out, st, '--dry-run'], env=denv)
    rep = json.load(open(os.path.join(out, 'report.json')))
    check('download watch: nothing readable is check looks broken and exit 1', rc == 1 and rep['result'] == 'check looks broken')
finally:
    shutil.rmtree(tmp, ignore_errors=True)
# 15 Dec 2026: the law box check's knock-on scan has its own offline test; it runs here so the smoke test covers it
krc, klog = run([sys.executable, os.path.join(HERE, 'ukwr-knock-on-test.py')])
check('knock-on scan test', krc == 0, klog[-600:])
print('%d checks, %d failed' % (len(fails) + 0 if False else 0, len(fails)) if False else ('looks test: %s' % ('all passed' if not fails else '%d failed: %s' % (len(fails), '; '.join(fails)))))
sys.exit(1 if fails else 0)
