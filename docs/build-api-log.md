# API Build Log

Activity log for adding the FastAPI backend and making the frontend API-first. The working plan is in [build-api-plan.md](build-api-plan.md).

**Attribution key**

- **Owner**: project owner (chgermai). Wrote all requirements, constraints and decisions.
- **Claude**: Claude Code (Claude Opus 5.5), the AI coding assistant. Reviewed the code, drafted the plan, and will write the code once it is approved. Commits it makes carry a `Co-Authored-By: Claude` trailer.

---

## 2026-12-01: Requirements gathering and planning

No code changes in this session. The only files written are this log and the plan.

| #   | Who    | Activity                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| --- | ------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Owner  | Stated the goal: add a FastAPI backend and convert the frontend to be API-first. Asked Claude to hold all processing until told to start.                                                                                                                                                                                                                                                                                                                                                                                                          |
| 2   | Owner  | Context: the static site runs on nginx on an OCI VM (Oracle Linux 9) at https://chgermai.duckdns.org. Data lives in `data/procedures.json`. After the change, the frontend must get **all** data from the API and never read the JSON file directly.                                                                                                                                                                                                                                                                                               |
| 3   | Owner  | Asked for a code review before any code: how the frontend loads and searches procedures, how nginx is configured, and a proposed file layout and endpoint list. Asked Claude to wait for an OK before making changes.                                                                                                                                                                                                                                                                                                                              |
| 4   | Claude | Read `index.html`, `js/app.js`, `README.md`, `docs/build-log.md`, `.gitignore` and the data files. Documented the load/search flow (single fetch, `buildSearchText`, `matches`, `renderList`, `renderChips`, hash `route`). Found that no nginx config is in the repo (deploy details come from the build log and earlier notes), that `data/procedures.json.old` is publicly served, and that SELinux will need `httpd_can_network_connect` for a proxy. Proposed a layout, endpoints and open questions.                                         |
| 5   | Owner  | API requirements: FastAPI under `/api`; Pydantic `Procedure` model matching the JSON exactly, validated on startup and failing loudly; versioned `/api/v1` endpoints (`/procedures` with category/severity/q filters and pagination, `/procedures/{id}` with a clear missing error, `/categories` with counts, `/health`); simple ranked search in its own module; repository interface so a database can replace the JSON later; CORS from an environment variable; documented `/api/docs` for future agentic tools; consistent JSON error shape. |
| 6   | Claude | Revised the plan: repository Protocol + JSON implementation behind `Depends`, separate `search.py` (AND token match, title/keyword-weighted ranking), error envelope, env-based config, OpenAPI `operation_id`s and examples.                                                                                                                                                                                                                                                                                                                      |
| 7   | Owner  | Confirmed requirements were still coming in. Hold on changes.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| 8   | Owner  | Frontend requirements: replace direct JSON loading with API `fetch()` calls and loading/error states; drive list, detail, category filter and search from the API; keep the existing look and behavior (data-source change, not a redesign); a single config value for the API base URL.                                                                                                                                                                                                                                                           |
| 9   | Claude | Mapped these onto the plan (single `API_BASE_URL`, debounced search with request cancellation, existing styles reused). Flagged that ranked search results change result order compared with today's id order.                                                                                                                                                                                                                                                                                                                                     |
| 10  | Owner  | Deployment requirements: pinned `requirements.txt` and local run instructions; systemd unit for uvicorn bound to `127.0.0.1`; nginx snippet proxying `/api/` while still serving static files; **do not touch the live server**, provide files and steps only; README updated.                                                                                                                                                                                                                                                                     |
| 11  | Claude | Planned the systemd unit (dedicated user, venv outside the web root, hardening), an nginx include for the HTTPS server block with deny rules for `/data/`, `/tests/` and `/deploy/`, and VM steps for the owner with checks and rollback. Noted that procedure edits will need an API restart.                                                                                                                                                                                                                                                     |
| 12  | Owner  | Test requirements: pytest + `TestClient` for each endpoint, filters, search, the 404 case, and a test that every procedure in the JSON validates against the model.                                                                                                                                                                                                                                                                                                                                                                                |
| 13  | Claude | Planned `test_data.py`, `test_models.py`, `test_search.py` and `test_api.py` (fixture data via dependency override, plus one real-data smoke test).                                                                                                                                                                                                                                                                                                                                                                                                |
| 14  | Owner  | Constraints: small reviewable commits; do not delete or rewrite `data/procedures.json`; no dependencies beyond FastAPI, uvicorn, pydantic, pytest and httpx without asking; ask instead of assuming.                                                                                                                                                                                                                                                                                                                                               |
| 15  | Claude | Proposed an 8-commit sequence and listed 8 open decisions (D1-D8), each with a proposed default.                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| 16  | Owner  | Confirmed all context and requirements are provided. Asked for this log (`docs/build-api-log.md`) and a working plan (`docs/build-api-plan.md`).                                                                                                                                                                                                                                                                                                                                                                                                   |
| 17  | Claude | Wrote both files. Implementation not started.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |

## 2026-12-02: Plan review, findings 1-4

Still planning only. Only `build-api-plan.md` and this log changed.

| #   | Who    | Activity                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| --- | ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Owner  | Finding 1 (no nginx config in repo): add a `deploy/` folder with the full nginx server config, the systemd unit and deploy steps. The owner will compare them by hand with production and adjust them with Claude.                                                                                                                                                                                                                                         |
| 2   | Owner  | Finding 2 (repo checkout is the web root): deny `/.git`, `/backend`, `/data`, any dotfile and `*.old` / `*.bak`. The real fix is to move the public site into a dedicated subfolder and point nginx at it.                                                                                                                                                                                                                                                 |
| 3   | Claude | Asked three clarifying questions. Owner chose `backend/` for the Python code (URLs stay `/api/v1`), `public/` for the site folder, and "update the plan only" for now.                                                                                                                                                                                                                                                                                     |
| 4   | Owner  | Finding 3: SELinux will be updated to allow nginx to reach the API. Finding 4: the deploy script restarts the API service on every deploy; note this in the README.                                                                                                                                                                                                                                                                                        |
| 5   | Claude | Updated the plan: `public/` layout and rationale; `backend/` naming throughout; full nginx config with deny rules (keeping `/.well-known/` open for Certbot renewal); SELinux step; `deploy/deploy.sh` that restarts `runbook-api` on every deploy; first-time setup, switch-over ordering (the move to `public/` and the nginx `root` change must go live together), verification and rollback; new 9-commit sequence; resolved and open decisions split. |

## 2026-12-02: Risks

| #   | Who    | Activity                                                                                                                                                                                                                                                                 |
| --- | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | Owner  | Flagged risks: **High**: Certbot configuration failure after the move to `public/`; must be tested and resolved after the config changes. **Medium**: service user permissions need confirming and updating if needed. Downtime during the switch-over is not a concern. |
| 2   | Claude | Added plan section 11 (risks R1 and R2, each with causes, before/after checks and fixes) and reworded the switch-over step to note the accepted downtime.                                                                                                                |

## 2026-12-05: Implementation

The owner asked Claude to commit the plan and implement it. All work is on branch `feat/fastapi-backend` and has not been pushed. The live server was not touched.

| #   | Who    | Activity |
| --- | ------ | -------- |
| 1   | Owner  | Approved the plan: commit it, then implement. Open decisions D2–D8 went ahead with their defaults. |
| 2   | Claude | Committed the plan and log, then implemented plan section 9 as separate commits: pinned requirements; move of the site into `public/`; `Procedure` model with strict validation and `python -m backend.validate`; repository interface + JSON repository; search module; FastAPI app (routes, error shape, CORS, docs); API-driven frontend with `js/config.js`; `deploy/` (nginx drafts, systemd unit, `deploy.sh`, steps); README. |
| 3   | Claude | Testing: 64 pytest tests pass. Ran uvicorn locally: endpoints, ranked search, 404 shape and `/api/docs` work; `/data/procedures.json` returns 404; invalid data stops startup (exit code 3) and lists every problem. Drove the page in a simulated browser (jsdom) against the live API: load, debounced search, chips, no-results, Esc, procedure view, Back, missing id, direct link. |

**Deviations from the plan**
- Added `tests/test_repository.py` and `pytest.ini`, which weren't listed in the plan.
- `backend/dependencies.py` holds the `get_repository` dependency. The file loader lives in `repository.py`, so only the repository reads the data file.
- The repository sorts ids by number, so `rb-9` comes before `rb-10`.
- `deploy.sh` validates the data **before** restarting the service. Invalid data leaves the running API on the last good data.
- The deploy steps were reordered so the pull happens before the venv install and service start. The original order would have started a service whose code wasn't on the server yet.

**What didn't / notes**
- The nginx configs couldn't be checked with `nginx -t`, and the systemd unit couldn't be checked, because neither tool is on the development Mac. Both get checked on the VM (`deploy/README.md`).
- The pinned versions were tested locally on Python 3.14. They were only checked to *install* on Python 3.12 for Linux, which is what the VM runs.
- pytest prints one deprecation warning: Starlette's TestClient now prefers `httpx2` over `httpx`. httpx was kept, because adding a dependency needs the owner's approval.
- Not tested in a real browser. The jsdom run covers the behavior, but not the visual look.

## 2026-12-05: nginx reconciled with production

| #   | Who    | Activity |
| --- | ------ | -------- |
| 1   | Owner  | Compared `deploy/` with production. Certbot uses the `nginx` authenticator. Provided the live port-80 server block. The live `00-ip-redirect.conf` has an IPv6 listen the draft lacked, so it won't be installed. Step 2.4 installs only `runbook.conf` and the systemd unit. |
| 2   | Claude | `runbook.conf`: removed the `/.well-known/acme-challenge/` locations, copied the port-80 block verbatim, kept the `# managed by Certbot` lines, kept `root` at `public/`, the `/api/` proxy and the deny rules (the dotfile rule replaces the old `location ~ /\.git`). Updated `deploy/README.md` (install table, baseline, step 2.4, rollback) and risk R1 in the plan. Marked `00-ip-redirect.conf` as not installed and waiting for the live content. |
| 3   | Owner  | Provided the live `00-ip-redirect.conf`. |
| 4   | Claude | Replaced the repo copy with the live content verbatim (reference only, not installed). |

## 2026-12-05: Python 3.12 fix

| #   | Who    | Activity |
| --- | ------ | -------- |
| 1   | Owner  | Found that `backend/repository.py` fails on the VM's Python 3.12 with "TypeError: 'function' object is not subscriptable". The `list` method in `ProcedureRepository` and `InMemoryProcedureRepository` shadows the builtin in the later annotation `list[CategoryCount]`. Specified the fix (`from __future__ import annotations`) and the commit message. |
| 2   | Claude | Reproduced the error on Python 3.14 by reading the annotations (3.14 evaluates them only when read, which is why the local tests passed). Applied the fix, checked that no other class in `backend/` defines a method named after a builtin, and added a regression test that resolves the annotations. 66 tests pass. Python 3.12 was not available locally. Committed as `c970561` and pushed to `main`. |
| 3   | Owner  | Verified the fix works on the VM. |

**Lesson:** test on the same Python version as production. The local tests ran on 3.14, whose deferred annotations hid an import-time failure that 3.12 hits.

## 2026-12-05: Production deployment

| #   | Who    | Activity |
| --- | ------ | -------- |
| 1   | Owner  | Deployed to the VM following `deploy/README.md`, including the Python 3.12 fix. Reported that all checks passed: site and API up, private paths return 404, `certbot renew --dry-run` passes (R1), and the service user's read check passes (R2). |
| 2   | Claude | Added the deployment entries to `docs/build-log.md` and this log. Marked risks R1 and R2 as resolved and the plan as deployed. |
| 3   | Owner  | Asked for the README to be updated for routine deploys. |
| 4   | Claude | Rewrote the README's Deployment section around the routine deploy: steps, what `deploy.sh` does, restart on every deploy, failure table, manual check, and hand-installed config changes (`7d6debc`). |
| 5   | Owner  | Asked for section 3 of `deploy/README.md` to match. |
| 6   | Claude | Rewrote that section with the same steps, restart note, failure table and manual check, linked to its own Troubleshooting section, and spelled out the commands for installing changed nginx or systemd files (`231296d`). |

## 2026-12-06: Oracle Autonomous Database repository

Branch `feat/oracle-repository`. Not pushed or merged, at the owner's instruction. No database connection has been made.

| #   | Who    | Activity |
| --- | ------ | -------- |
| 1   | Owner  | Specified an Oracle Autonomous Database backend: python-oracledb thin mode with TLS and no wallet; app user `runbook_app`; env-only config (`RUNBOOK_REPOSITORY`, `RUNBOOK_DB_*`) with secrets never logged; schema with JSON CLOBs; a pool of 1 to 4; 503 `database_unavailable`; health reporting the repository and database reachability; seed with MERGE and `--yes`, and a check command; an `oracle` test marker and contract test; an `EnvironmentFile` for systemd; JSON stays the live default. Hard rules: no DB connection until told the env vars are set, never handle the password, small commits on the branch, don't merge. |
| 2   | Claude | Asked three questions. Owner chose: table columns match the model only (no `summary` column; the model's field is `symptom`); move search and paging into the repository (`list(q, category, severity, limit, offset)`); health returns 503 when the database is unreachable. |
| 3   | Claude | Implemented in 9 commits: oracledb requirement, `.env.example`, `.env` ignore; repository interface refactor with `health()`/`close()`, `DatabaseUnavailable` and 503 handling; env settings with secrets out of `repr`; `schema.sql`; `OracleProcedureRepository`; `schema`/`seed`/`check` commands; `oracle` marker and contract tests; systemd `EnvironmentFile`, `deploy/db.sh` and deploy README section 6; README and logs. |
| 4   | Claude | Tests: 116 passed, 17 `oracle` tests skipped (no credentials set). Checked that oracledb 26.2.0 and its dependencies install on Python 3.12 for Linux aarch64 and x86_64, and checked the pool parameters against the library without connecting. Python 3.12 wasn't available locally, so the suite ran on 3.14 only. |

| 5   | Owner  | Added the Mac's IP to the database ACL and put the credentials in `~/.config/runbook/oracle.env` (mode 600). Asked Claude to run all steps. |
| 6   | Claude | Confirmed the variables weren't in its shell (checked presence only), then loaded the owner's file line by line in each command without printing it. Ran `check` (missing table, as expected), `schema --yes` twice (idempotent), `seed --yes` twice (19 inserted, then 19 unchanged), and `check` (19 rows). `pytest -m oracle`: 17 passed; full suite: 133 passed. Ran the API in Oracle mode: same results as JSON mode, no secrets in the log. |
| 7   | Owner  | Asked Claude to push the branch. Claude confirmed no `.env` file is tracked, then pushed `feat/oracle-repository`. It was not merged. |
| 8   | Owner  | Asked Claude to merge the branch into `main`. |
| 9   | Claude | Fast-forwarded `main` to `015c19f` (no merge commit), ran the tests (116 passed, 17 `oracle` skipped), and pushed `main`. |
| 10  | Owner  | Asked Claude to delete the branch. |
| 11  | Claude | Confirmed `feat/oracle-repository` was fully merged, then deleted it locally and on GitHub. `main` is the only branch. |

**Additions beyond the request:** `python -m backend.db.schema --yes` (applies `schema.sql`, since the VM has no Oracle client) and `deploy/db.sh` (runs the database commands on the VM with the root-only env file, as the `runbook` user).

**Next**

- On the VM: deploy, install the env file and updated unit, then run check (deploy README section 6). The database is already seeded. The owner decides when to switch to `RUNBOOK_REPOSITORY=oracle`.

## 2026-12-08: Synonym search

Branch `feat/synonym-search`, merged into `main` and deleted at the owner's request. The Oracle schema and credentials were not changed; the database was reseeded with the owner's approval (row 9).

| #   | Who    | Activity |
| --- | ------ | -------- |
| 1   | Owner  | Added `backend/synonyms.json` (groups of terms that mean the same thing) and asked for synonym search: validate the file at startup and fail fast; expand each query token through its group, and treat a whole-query multi-word term as one token; synonym-only hits at half the weight of exact hits (weights doubled so both stay integers); an all-exact match must never rank below a synonym-only one; keep AND matching; queries in no group must not change; identical results from JSON and Oracle. |
| 2   | Claude | Recorded the `bgp` (and `routing`) results before changing any code. Added `backend/synonyms.py` and its validation tests (`6724a40`), the search change (`0731b38`), and startup wiring that passes the same synonyms to both repositories (`a73425c`). Ranking sorts first by how many tokens were found as typed, then by score. |
| 3   | Claude | Stopped when `test_ties_keep_input_order` failed: it asserts the raw score of `routing` is 1, which becomes 2 once weights are doubled. Its ranking assertion still passed. |
| 4   | Owner  | Approved changing that expected score from 1 to 2. |
| 5   | Claude | Changed only that score (in `0731b38`). Added synonym search tests and JSON/Oracle parity tests for synonym queries (`fccb921`), and README notes (`24a0d0e`). Full suite: 153 passed, 31 `oracle` tests skipped. |
| 6   | Claude | Tried the `oracle` tests: the database didn't respond from the Mac's current IP, so the run was stopped. The owner updated the ACL. |
| 7   | Claude | Reran: 18 passed, 13 failed. Every failure was a JSON-vs-Oracle parity test, including the 7 that predate this work: the database still held the 19 procedures seeded on 2026-12-06, while `data/procedures.json` now has 25 (commit `bc40e94`). The tests comparing Oracle with the shared search on its own data passed. |
| 8   | Owner  | Approved seeding the database. |
| 9   | Claude | `seed --yes`: 6 inserted, 0 updated, 19 unchanged; `check`: 25 rows. `pytest -m oracle`: 31 passed. Full suite with the database: 184 passed. |
| 10  | Owner  | Asked Claude to push the branch. Claude confirmed no env or credentials file is tracked, then pushed `feat/synonym-search`. |
| 11  | Owner  | Asked Claude to merge the branch into `main`. |
| 12  | Claude | Fast-forwarded `main` to `59d8b2f` (no merge commit), ran the tests (153 passed, 31 `oracle` skipped, no credentials loaded), and pushed `main`. The push also published the owner's `bc40e94 fix: update procedures`, which hadn't been pushed before. |
| 13  | Owner  | Asked Claude to delete the branch. |
| 14  | Claude | Confirmed `feat/synonym-search` was fully merged, then deleted it locally and on GitHub. `main` is the only branch. |

**Additions beyond the request:** optional `RUNBOOK_SYNONYMS_PATH` setting (defaults to `backend/synonyms.json`); the validator also rejects terms with leading, trailing or repeated spaces and a term repeated within one group.

**Noted, not changed:** synonyms match as substrings, so short terms can hit inside longer words: `gre` matches "aggregation" (a `vpn` search returns rb-07), `fib` matches "fiber", `isp` matches "display".

**Next**

- On the server: a routine `deploy.sh` run. It restarts the API, which loads and validates `backend/synonyms.json` at startup.
- Optional: match short synonyms as whole words only (see "Noted, not changed").
