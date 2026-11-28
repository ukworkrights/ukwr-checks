# UKWR checks

Scheduled checks for a UK rights information website. They only read public official pages (GOV.UK, nidirect, mygov.scot,
gov.wales and others) and compare them with the words the website quotes. Results are saved on the `status` branch, and an
issue is opened when something changed. Nothing in this repository can edit, build or publish the website.

- `ukwr-govuk-quick.yml`: every hour, GOV.UK's list of changed pages against the GOV.UK pages quoted; the quoted boxes on any changed page are then checked word for word, and it only flags a box that no longer matches or a page that has gone.
- `ukwr-coming-up.yml`: every morning, new legislation (legislation.gov.uk), UK Parliament bills that moved, and GOV.UK consultations and draft legislation, kept when they touch our topics. A heads-up list only.
- `ukwr-site-up.yml`: every 30 minutes, our homepage, guides page, two guides and build file answer; a finding only when down twice in a row.
- `ukwr-site-links.yml`: daily, every sitemap page, internal link and guide PDF on our site answers.
- `ukwr-site-seo.yml`: weekly, every sitemap page has a title, description, its own canonical, no noindex and one h1; certificate has over 21 days left.
- `ukwr-page-watch.yml`: every day, a fingerprint of every official page quoted.
- `ukwr-quote-check.yml`: Mondays and Thursdays, every quote box word for word against today's official page.
