# Build Log

## 2026-11-22 — P01 search, browse, escalation panel

**Done**
- Rewrote `js/app.js` around a single fetch of `data/procedures.json`, held in memory.
- Live search across title, symptom, category and keywords. Case-insensitive; every word typed must match (AND), so extra words narrow results.
- Category filter chips generated from the data (no hard-coded categories), combinable with search.
- Result count, "no results" message, and a standing "Can't find your issue? Escalate" note.
- Separate procedure view using URL hashes (`#rb-01`): Back button, refresh and direct links work with no server config. Search text and selected chip survive going back.
- "Escalate if…" sidebar with heavy border; collapses above the steps on narrow screens. Missing/"TBD" values render as a visible "Not defined yet" badge instead of being hidden or guessed.
- Keyboard: `/` focuses search, `Esc` clears it, focus moves to the heading on each view change, visible focus outlines.
- Loading and load-error states.
- Mobile pass: 44px chip touch targets, tighter header padding, long strings wrap, keyboard hint hidden on touch devices.

**What worked**
- Hash routing kept it to one HTML page with no build step and no nginx changes.
- Exporting the pure search helpers to Node let me test the real matching code against the real data without a browser.

**What didn't / notes**
- Test queries "flap", "dns", "certificate" and "vpn" return 0 results: the current 19 procedures don't cover those issues (the original Flapping Circuit and BGP Neighbor Down entries are only in `procedures.json.old`). This is a content gap, not a search bug.
- Escalation values were being filled in during the same session, so the "Not defined yet" state is currently not visible on any real entry.

**Next**
- Content review of procedures (wording, anonymization, history lines inside `resolution[]`).
- P02: move data to a database + API; keep field names stable so `app.js` only needs a new fetch URL.

## 2026-11-22 (later) — Docs, color scheme, deployment fixes

**Done**
- README now documents how the data is processed, the procedure format (field table, example entry), how to add a procedure, and a validation command.
- Applied a color scheme based on Blue Zodiac `#0C243C`, Tiara `#C9D1D5`, Fountain Blue `#55C2C3` and Regent Gray `#7E8C9C`. All colors are CSS variables at the top of `css/styles.css`.
- Deployment: the VM had been recreated, and its web root was a copied snapshot of the files rather than a git clone. Converted it in place into a git checkout of `main`, so deploying is now `git pull` on the server.
- Blocked nginx from serving the `.git` folder (returns 403).
- Plain-HTTP requests by IP were returning 404 for every page. Added a catch-all redirect so the IP now forwards to the HTTPS site, https://chgermai.duckdns.org.

**What worked**
- Checking color contrast before applying the palette. Fountain Blue (2.1:1) and Regent Gray (3.4:1) are too light for text on white, so they're used for fills, accents and borders; secondary text uses a darker Regent Gray (`#4A5868`, 7.3:1).
- Comparing the server's files to the repo history by git hash before overwriting showed the server held an exact copy of an earlier commit, so nothing was lost.
- Validating nginx config (`nginx -t`) and backing up the config before every reload.

**What didn't / notes**
- The IP 404s started when Certbot set up HTTPS. Its port-80 block loaded first, became the default for unmatched hosts, and returned 404. Lesson: after adding HTTPS, test every URL people might use, not just the new one.
- Recreating the VM changed its SSH host key, which triggers a "host identification changed" warning. Verify the new fingerprint from the cloud console before trusting it, rather than deleting the old key blindly.

**Next**
- Submit https://chgermai.duckdns.org as the P01 URL.
- Consider redeploying automatically on push (for example a GitHub Action that runs `git pull` over SSH) for P02.

## 2026-12-05 — FastAPI backend, API-first frontend

**Done**
- Added a read-only FastAPI backend (`backend/`) at `/api/v1`: search and list, a single procedure, categories with counts, and health. It validates the data at startup with Pydantic, uses one JSON error shape, and has documented OpenAPI at `/api/docs`.
- The frontend (`public/`) now gets everything from the API; nothing reads `data/procedures.json` directly.
- Moved the website into `public/` so nginx can't serve `.git`, `data/` or the backend source.
- Added `deploy/`: nginx config drafts, a systemd unit, a deploy script (restarts the API on every deploy) and step-by-step instructions.
- 64 pytest tests.
- Detailed plan, decisions, risks and attribution are in `docs/build-api-plan.md` and `docs/build-api-log.md`.

**Next**
- Reconcile the deploy files with production, deploy, and confirm Certbot renewal still works (risk R1).

## 2026-12-05 — Deployed the API to production

**Done**
- Deployed the FastAPI backend and API-first frontend to https://chgermai.duckdns.org, following `deploy/README.md`:
  - Installed Python 3.12.
  - Created the unprivileged `runbook` service user and the venv in `/opt/runbook-api`.
  - Turned on the SELinux boolean so nginx can reach the API.
  - Installed the systemd unit and the new `runbook.conf`, with nginx's root now `public/`.
  - Switched over.
- Reconciled `deploy/nginx/` with production before installing:
  - Certbot uses the nginx authenticator, so the challenge locations were dropped.
  - The port-80 block and the Certbot lines were copied exactly.
  - `00-ip-redirect.conf` was left as it was on the server (it has an IPv6 listen); the repo holds an exact copy.
- Fixed a startup failure on Python 3.12 (`c970561`).
- All post-deploy checks passed:
  - The site, `/api/v1/health` and `/api/docs` work.
  - `/data/...`, `/.git/HEAD` and `/backend/...` return 404.
  - `certbot renew --dry-run` passes (risk R1).
  - The service user's read check passes (risk R2).
- Rewrote the README's Deployment section around routine deploys (`7d6debc`). It covers checking locally, pushing, and running `deploy.sh` over ssh. It explains what the script does, says that every deploy restarts the API, and has a table of what each failure means. It also says when nginx or systemd files must be installed by hand.
- Updated section 3 of `deploy/README.md` to match the README's Routine deploy section, with the same steps, failure table and manual check (`231296d`).

**What worked**
- Comparing every deploy file with the live config before installing. It caught that Certbot uses the nginx authenticator, and an IPv6 listen the redirect draft would have dropped.
- Staging the nginx config and testing it with `nginx -t` before the pull, then switching over in one short step.
- Checking the data in `deploy.sh` before restarting, so bad data can't take the API down.

**What didn't / notes**
- `backend/repository.py` failed at import on the server's Python 3.12. A method named `list` shadowed the builtin in a later annotation. Local tests ran on Python 3.14, which evaluates annotations later and hid the bug. Fixed with `from __future__ import annotations`, plus a regression test that catches it on 3.14 too. Lesson: test on the same Python version as production.

**Next**
- Routine deploys: push, then run `deploy/deploy.sh` on the server. It restarts the API every time.
- P02: swap the JSON repository for a database behind the same repository interface.

## 2026-12-06 — Oracle Autonomous Database repository (branch `feat/oracle-repository`)

**Done**
- Added an Oracle Autonomous Database repository next to the JSON one:
  - **Connection:** python-oracledb thin mode over TLS, so no wallet and no client.
  - **Pool:** lazy, 1 to 4 connections, closed at shutdown.
  - **Queries:** bind variables only.
  - **Errors:** a database failure returns 503 `database_unavailable`.
  - **Default:** JSON stays the default. Oracle is selected with `RUNBOOK_REPOSITORY=oracle`.
- Moved search and paging into the repository interface so both data sources share the ranking code and return identical results. Routes and response shapes are unchanged, apart from two fields added to `/health`: `repository` and `database`. Health returns 503 when the database is unreachable.
- Added `backend/db/schema.sql`, an idempotent `PROCEDURES` table whose list fields are JSON CLOBs with IS JSON checks.
- Added `schema`, `seed` and `check` commands. Seed uses MERGE, requires `--yes`, and reports inserted, updated and unchanged rows.
- Settings come from environment variables. The password and DSN are kept out of logs, errors and `repr`. Added `.env.example`, and `.env` is now ignored by git.
- Deploy:
  - The systemd unit reads `/etc/runbook-api.env`.
  - New `deploy/db.sh` runs the database commands on the server.
  - `deploy/README.md` section 6 covers the setup.
- Tests: a contract test runs against both repositories, plus a pytest marker `oracle` that skips real-database tests unless the credentials are set. 116 pass and 17 are skipped.

**What worked**
- A fake connection pool let me test the Oracle repository's binds, row mapping, 503 handling and log safety without a database.
- Sorting and ranking in shared Python code instead of SQL `ORDER BY`, so results can't drift with database sort settings.

**What didn't / notes**
- The DSN's parentheses break `. ./.env` in bash, which reads them as an array. `db.sh` and the `.env.example` tip load the file line by line instead.
- The first round of work didn't connect to a database, by design: there was no connection until the owner confirmed the credentials were in place.
- uvicorn doesn't show the app's own log messages (for example "Using oracle repository"), because it only sets up logging for its own messages. Health reports the same information.
- Python 3.12 isn't installed on the development Mac (only 3.14), so the suite ran on 3.14 only. New modules use `from __future__ import annotations`, as the 3.12 fix requires.

**Tested against the real database (after the owner added the Mac's IP to the ACL)**
- Credentials sat in `~/.config/runbook/oracle.env` (mode 600, outside OneDrive), loaded line by line in each command and never printed.
- `check`: connected; failed only on the missing table (ORA-00942), as expected.
- `schema --yes` twice: table created, then left as is.
- `seed --yes` twice: 19 inserted, then 0 inserted, 0 updated, 19 unchanged.
- `check`: `PROCEDURES has 19 rows`.
- `pytest -m oracle`: 17 passed, including parity with the JSON repository. Full suite: 133 passed, none skipped.
- The API in Oracle mode returned the same health, search results and 404s as JSON mode. A scan of the log found no password, DSN or host.

**Merged**
- Fast-forwarded `main` to the branch (`015c19f`; no merge commit, since `main` hadn't moved). Tests on `main`: 116 passed, 17 `oracle` skipped (no credentials loaded). Pushed `main`.
- Deleted `feat/oracle-repository` locally and on GitHub after confirming it was fully merged.
- Effect on the next server deploy: `deploy.sh` installs `oracledb`, and the API stays on JSON until the updated systemd unit and `/etc/runbook-api.env` are installed.

**Next**
- On the server: deploy, install the env file and updated unit, then run `check`. The database is already seeded, so `seed --yes` will report 19 unchanged. The owner decides when to flip `RUNBOOK_REPOSITORY`.

## 2026-12-08 — Synonym search (branch `feat/synonym-search`, merged)

**What was built**
- `backend/synonyms.json` (owner's file): groups of terms that mean the same thing. `backend/synonyms.py` validates it at startup; a missing or invalid file stops the API.
- Search expands each word through its group. A synonym-only hit counts half as much as the word as typed, and procedures with more words found as typed always rank first. Every word must still match. Queries in no group return the same results as before.
- Both repositories get the same synonyms, so JSON and Oracle return identical results.

**Tests**
- One existing test changed, with the owner's approval: `test_ties_keep_input_order` expects score 2 instead of 1 (weights doubled). Its ranking check is unchanged.
- The Oracle parity tests first failed because the database held 19 procedures and the JSON file 25. After the owner approved, `seed --yes` inserted 6. `pytest -m oracle`: 31 passed; full suite with the database: 184 passed.

**Merged**
- Fast-forwarded `main` to `59d8b2f` and pushed. Tests on `main`: 153 passed, 31 `oracle` skipped (no credentials loaded).
- Deleted `feat/synonym-search` locally and on GitHub after confirming it was fully merged.

**Next**
- On the server: routine `deploy.sh` run to pick up the synonyms.

