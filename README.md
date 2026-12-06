# UKWR checks

Scheduled checks for a UK rights information website. They only read public official pages (GOV.UK, nidirect, mygov.scot,
gov.wales and others) and compare them with the words the website quotes. Results are saved on the `status` branch, and an
issue is opened when something changed. Nothing in this repository can edit, build or publish the website.

- `ukwr-govuk-quick.yml`: every hour, GOV.UK's list of changed pages against the GOV.UK pages quoted; the quoted boxes on any changed page are then checked word for word, and it only flags a box that no longer matches or a page that has gone.
- `ukwr-coming-up.yml`: Monday mornings (every morning until 3 Dec 2026), new legislation (legislation.gov.uk), UK Parliament bills that moved, and GOV.UK consultations and draft legislation, kept when they touch our topics. A heads-up list only.
- `ukwr-site-up.yml`: every hour (every 30 minutes until 3 Dec 2026), our homepage, guides page, two guides and build file answer; a finding only when down twice in a row.
- `ukwr-site-links.yml`: daily, every sitemap page, internal link and guide PDF on our site answers.
- `ukwr-site-seo.yml`: weekly, every sitemap page has a title, description, its own canonical, no noindex and one h1; certificate has over 21 days left.
- `ukwr-page-watch.yml`: every day, a fingerprint of every official page quoted.
- `ukwr-quote-check.yml`: Mondays and Thursdays, every quote box word for word against today's official page; it also lists boxes whose words are not on the linked page as a visitor sees it.
- `ukwr-law-box-check.yml`: every night, the boxes that quote legislation.gov.uk: source line against link, original-version links, and 300 links read (words still in the law, dead links, Prospective, extent, changes not yet applied). About 26 nights for the whole list.
- `ukwr-site-pages.yml`: daily, our own page source: raw link code, titles, footer links, redirects, robots.txt, dead help links, passed dates in quotes, adviser lines, licence and disclaimer, "Official sources differ" order.
- `ukwr-watch-the-watcher.yml`: every 6 hours, opens an issue if the Site up check has not run for 3 hours (the checks are started by a Netlify watcher; this one does not depend on it). Since 5 Dec 2026 it also watches the Claude tasks themselves: a task that should have logged a run (`tools/ukwr-claude-tasks.json`) and has not gets one issue, closed when it turns up.
- `ukwr-inbox-look.yml` (5 Dec 2026): daily, looks at the owner's mailbox over IMAP (counts only, never a subject, sender or body) and wakes the Claude inbox task only when something new has arrived; nothing is woken on a quiet day.
- `ukwr-law-applied.yml` (5 Dec 2026): Mondays, the four laws that changed on 30 Nov 2026 before legislation.gov.uk applied the changes (`tools/ukwr-law-applied.json`): a finding, and a Claude task woken, only the Monday a change has been applied (or the nidirect page in item 4 changes its words).
- `ukwr-download-watch.yml` (5 Dec 2026, owner's card #229): daily, the official templates only given as Word downloads (`tools/ukwr-download-watch.json`: Acas redundancy appeal letter, shared parental leave templates). Only the words count. Each file read is saved to the status branch (`download-watch/files/`); a change opens one issue with the lines added and taken out and a link to the new document. A Claude task is woken only for a file a site page quotes. After a change is dealt with: `python3 tools/ukwr-download-watch.py --rebase <id>` in a checks pull request.
- `ukwr-part-quote-count.yml` (5 Dec 2026): Mondays, counts the part-quote findings the nightly law box check keeps quiet on its running list; a count for the admin Checks tab, never a finding.

- `ukwr-dated-lines.yml` (2 Dec 2026): daily, every date in the official words of the quote boxes that is today or later (`dated-lines/report-latest.json` on the status branch); on the day it opens an issue and wakes the build from finding task to read those pages.
- `ukwr-library.yml` (1 Dec 2026): Wednesdays, saves every official source the guides quote as readable text on the "library" branch, then runs the whole passage check (`tools/ukwr-whole-passage.py`).
- `ukwr-answer-wake.yml` (3 Dec 2026): started only by the admin Checks tab when the owner answers a question card; wakes the build from finding task with the issue number only (the answer stays on the private site repo).
- `ukwr-records-wake.yml` (1 Dec 2026): Mondays only (the afternoon wake was taken out on 6 Dec 2026), wakes the Claude records task to copy the brief and cost lines to the private site repo's records branch.
- `ukwr-usage-bars.yml` (30 Nov 2026): hourly, turns the running cost log (`usage/usage.jsonl`) into the bars on the admin app (`usage/bars.json`).
- `ukwr-checks-smoke-test.yml` (28 Nov 2026): on a pull request that changes a check script, a short run of the checks plus the offline tests; writes nothing anywhere.
- `ukwr-delete-old-branches.yml` (5 Dec 2026): a one-off button (Actions tab, Run workflow); deletes only branches whose pull request is merged or closed, or that hold nothing main lacks.

Every script names itself honestly: `UKWorkRightsChecker/1.0 (+https://ukworkrights.co.uk/our-sources-and-checks.html; hello@ukworkrights.co.uk)`. It reads public pages only, slowly, and stops when a site asks it to slow down.
- Build marker (30 Nov 2026): `tools/ukwr-building.py` keeps `status/building.json` on the status branch while a Claude build runs, so a second build never starts on top of it. The backup wake skips while it is on.
- Running cost bars (30 Nov 2026): every Claude upkeep run adds one line to `usage/usage.jsonl` on the status branch (`tools/ukwr-usage.py log`, with the run's measured usage). Every hour `tools/ukwr-usage-bars.py` turns them into hourly, daily, weekly and monthly bars (`usage/bars.json`) for the admin app, with the bills in `tools/ukwr-costs-config.json`. Upkeep only, from 1 Dec 2026.

- `tools/ukwr-slot-guard.py` (5 Dec 2026, fix plan 11c): the first step of the timetabled daily and weekly checks. If the check already finished within its window (its status row), the rest of the run is skipped: the Netlify watcher starts a check when GitHub is late, and GitHub's own late run used to read every official page a second time. Runs started by hand or by the watcher always run.
