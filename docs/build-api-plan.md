# API Build Plan: FastAPI backend + API-first frontend

Status: **Implemented** on branch `feat/fastapi-backend` (2026-12-05). Deployment has not been run yet; see `deploy/README.md` and risks R1 and R2. Section 10 lists resolved and open decisions; each open one has a proposed default that applies unless changed. Section 11 lists known risks.

Activity and attribution for this work are logged in [build-api-log.md](build-api-log.md).

---

## 1. Goal

Add a FastAPI backend and convert the frontend to be API-first. After the change, the frontend gets **all** of its data from the API. No frontend code reads `data/procedures.json` directly.

## 2. Current state (reviewed 2026-12-02)

### 2.1 How the frontend loads and searches procedures today

Everything happens in `js/app.js`. `index.html` only provides empty containers (`#procedure-list`, `#category-chips`, `#result-count`, `#no-results`, `#procedure-view`) and loads that one script.

| Concern           | Location                                                       | Behavior                                                                                                                                                                                     |
| ----------------- | -------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Load              | `startApp()`, `fetch("data/procedures.json")` (app.js:236-256) | The only data read. It runs once on page load, stores the array in `state.procedures` and adds a `searchText` to each record. On failure it shows an error in the list.                      |
| Search text       | `buildSearchText()` (app.js:19-23)                             | Lowercased join of `title`, `symptom`, `category` and `keywords`.                                                                                                                            |
| Matching          | `matches()` (app.js:27-30)                                     | Splits the query on whitespace. Every term must be a substring (AND). An empty query matches all.                                                                                            |
| Filter and render | `renderList()` (app.js:113-135)                                | Filters by category and query in memory. Renders cards, the "Showing X of Y" count (needs the overall total) and the no-results message.                                                     |
| Category chips    | `renderChips()` (app.js:94-111)                                | "All" plus the sorted distinct categories taken from the loaded data.                                                                                                                        |
| Detail view       | `route()` (app.js:190-207)                                     | The `#rb-NN` hash selects a procedure through `state.procedures.find()`. Unknown ids show `renderNotFound()`. Browse is hidden, not destroyed, so search text and the selected chip survive. |
| Typing            | `input` listener (app.js:211)                                  | Re-filters on every keystroke with no network call. `/` focuses search and `Esc` clears it.                                                                                                  |
| Helpers           | `isTBD`, `buildSearchText`, `matches`                          | Exported for a Node check script (app.js:262). That script is not in the repo.                                                                                                               |

Other observations:

- `data/procedures.json` holds 19 procedures (JSON array). The schema has 10 fields, documented in the README.
- `data/procedures.json.old` is tracked in git and currently **publicly served** by nginx (2 older entries).
- Search results are currently always in file (id) order.

### 2.2 nginx and deploy (from the build log and earlier notes; no config is in the repo)

- Live site: https://chgermai.duckdns.org (OCI VM, Oracle Linux 9, SELinux enforcing).
- Web root `/usr/share/nginx/html` is a git checkout of `main`. Deploy = push, then `git pull` on the VM.
- `conf.d/runbook.conf`: Certbot-managed HTTPS server, port-80 redirect, `location ~ /\.git { deny all; }`.
- `conf.d/00-ip-redirect.conf`: port-80 default server, 301 to the HTTPS domain.
- `default.d/deny-git.conf`.

Effects on this change:

- **No nginx config in the repo.** Decision: add a `deploy/` folder with the full nginx server config, the systemd unit and deploy steps. The owner compares these by hand with the running production config, and we adjust them together (section 7).
- **SELinux** blocks nginx from proxying to a local port by default. It needs `setsebool -P httpd_can_network_connect 1`.
- **The repo checkout is the web root**, so `.git/`, `data/` (including `procedures.json.old`), the backend source and everything else in the repo can be requested. Decision:
  - **Real fix:** move the public part of the site (`index.html`, `css/`, `js/`) into `public/` and point nginx `root` at it. Nothing outside `public/` is reachable as a static file (section 4).
  - **Defense in depth:** nginx also denies `/.git`, `/backend`, `/data`, any dotfile, and `*.old` / `*.bak` files (section 7).
- Oracle Linux 9's default Python is 3.9. The plan targets Python 3.12 from dnf.
- **The live server is not touched by this work.** Deployment is delivered as files plus steps for the owner to run.

## 3. Requirements (as provided)

### API

- FastAPI app under `/api`. Resolved: URLs are under `/api/...`, and the Python code lives in `backend/` (D1).
- Pydantic `Procedure` model matching the existing JSON fields exactly. Validate on startup and fail loudly on bad data.
- Endpoints versioned under `/api/v1`:
  - `GET /procedures`: list, with optional `?category=`, `?severity=`, `?q=` and pagination
  - `GET /procedures/{id}`: single procedure, with a clear error if missing
  - `GET /categories`: category names with procedure counts
  - `GET /health`: simple status check
- Search: simple case-insensitive substring/token match, ranked by title and keyword hits, in its own module (to be improved later).
- Data access through a repository interface (a database will replace it later). No router touches the JSON file.
- CORS configured through an environment variable, with no hardcoded wildcards.
- Auto-generated docs at `/api/docs`, with good descriptions and example responses (for future agentic troubleshooting tools).
- Consistent JSON error shape.

### Frontend

- Replace direct JSON loading with `fetch()` calls to the API, with loading and error states.
- List, detail view, category filter and search are all driven by API responses.
- Keep the existing look (colors) and behavior. This is a data-source change, not a redesign.
- The API base URL is a single config value.

### Deployment

- Pinned `requirements.txt` and local-dev run instructions.
- systemd unit running uvicorn bound to `127.0.0.1`.
- nginx snippet proxying `/api/` to uvicorn while still serving static files.
- **Do not touch the live server.** Provide the files and steps only.
- README updated with setup, endpoints and how to run.

### Tests

- pytest + FastAPI `TestClient` for each endpoint, filter and search behavior, and the 404 case.
- A test that every procedure in the JSON file validates against the model.

### Constraints

- Small, reviewable commits, one logical change each.
- Do not delete or rewrite `data/procedures.json`.
- No dependencies beyond FastAPI, uvicorn, pydantic and pytest (plus httpx for tests) without asking.
- Ask when anything is ambiguous instead of assuming.

## 4. File layout

```
public/                  The only folder nginx serves (nginx root)
  index.html             Moved from repo root; adds <script src="js/config.js"> only
  css/styles.css         Moved, unchanged
  js/config.js           API_BASE_URL (single config value)
  js/app.js              Moved, then made API-driven
data/
  procedures.json        Unchanged; read only by the backend
  procedures.json.old    Unchanged for now (D3); no longer web-reachable
backend/
  __init__.py
  main.py              create_app(): startup data load, CORS, error handlers,
                       routers mounted at /api/v1, docs at /api/docs
  config.py            Settings read from environment variables (stdlib os.environ)
  models.py            Procedure, ProcedureSummary, ProcedurePage, CategoryCount,
                       Health, ErrorBody / ErrorResponse
  errors.py            ApiError + exception handlers -> one error shape
  repository.py        ProcedureRepository (Protocol) + JsonProcedureRepository
  search.py            tokenize(), score(), search(): pure functions, no I/O
  validate.py          `python -m backend.validate`: CLI data check, nonzero exit on failure
  routers/
    __init__.py
    procedures.py      GET /procedures, GET /procedures/{id}
    categories.py      GET /categories
    health.py          GET /health
  requirements.txt     pinned runtime deps
  requirements-dev.txt -r requirements.txt + pytest, httpx (pinned)
tests/
  conftest.py          fixture dataset + TestClient with repository override
  test_data.py         real data/procedures.json validates; ids unique
  test_models.py       bad records fail loudly (type, missing, extra, duplicate id)
  test_search.py       unit tests for search.py
  test_api.py          endpoints, filters, search, pagination, 404/422, error shape
deploy/
  README.md                  Deploy steps: first-time setup, routine deploy, checks, rollback
  deploy.sh                  Routine deploy on the VM: pull, install deps if changed,
                             restart runbook-api (every deploy), health check
  nginx/runbook.conf         Full server config (port-80 redirect + HTTPS server), to compare
                             with /etc/nginx/conf.d/runbook.conf
  nginx/00-ip-redirect.conf  Reference copy of the live port-80 default server (not installed)
  systemd/runbook-api.service  uvicorn on 127.0.0.1:8000
README.md, docs/build-log.md   updated
```

**Why `public/`:** nginx's `root` points at `public/`, so `.git/`, `data/`, `backend/`, `tests/`, `deploy/` and the docs are outside the served tree. A request for `/data/procedures.json` is a plain 404 instead of relying on a deny rule. The deny rules in section 7 are a second layer in case `root` is ever pointed back at the repo root.

The repo checkout stays at `/usr/share/nginx/html`, so its SELinux labels (`httpd_sys_content_t`) carry over to `public/` with no relabeling.

Paths inside `index.html` (`css/styles.css`, `js/app.js`) are relative, so the move needs no edits to them.

## 5. API design

### 5.1 Models (`backend/models.py`)

`Procedure` has exactly the 10 existing fields. Names and types are unchanged.

| Field                                                     | Type      | Validation         |
| --------------------------------------------------------- | --------- | ------------------ |
| `id`                                                      | str       | pattern `^rb-\d+$` |
| `title`, `category`, `severity`, `symptom`, `escalate_to` | str       | non-blank          |
| `keywords`, `checks`, `resolution`, `escalate_if`         | list[str] | list of strings    |

- `model_config = ConfigDict(extra="forbid", strict=True)`: unknown fields and wrong types are errors.
- `"TBD"` is valid and is **returned unchanged**. The API never invents escalation values. Field descriptions tell clients (including agents) that `"TBD"` means "not defined yet; escalate".
- Every field gets a `description`. The model example uses rb-03 from the README (already public).
- `ProcedureSummary`: `id`, `title`, `category`, `severity`, `symptom` (list items; see decision D2).
- `ProcedurePage`: `items`, `total` (matches before pagination), `limit`, `offset`.
- `CategoryCount`: `name`, `count`.
- `Health`: `status`, `procedures` (count), `version`.

### 5.2 Startup validation ("fail loudly")

- `JsonProcedureRepository` loads the file at app startup (lifespan) and validates every record, plus id uniqueness.
- It collects **all** problems (record index/id, field, reason) and raises one error that lists them. uvicorn exits nonzero, so systemd records the failure.
- `python -m backend.validate` runs the same check without a server. It replaces the inline script in the README.

### 5.3 Repository (`backend/repository.py`)

```python
class ProcedureRepository(Protocol):
    def list(self, category: str | None = None, severity: str | None = None) -> list[Procedure]: ...
    def get(self, procedure_id: str) -> Procedure | None: ...
    def categories(self) -> list[CategoryCount]: ...
    def count(self) -> int: ...
```

- `JsonProcedureRepository(path)` keeps validated records in memory. Filters are exact and case-insensitive.
- Routers receive the repository through `Depends(get_repository)`. Tests override it with `app.dependency_overrides`.
- A later `SqlProcedureRepository` implements the same methods. Routers and frontend do not change.

### 5.4 Search (`backend/search.py`)

- `search(procedures, q) -> list[Procedure]` is the only function routers call.
- Tokens are the query lowercased and split on whitespace.
- **Match:** every token must be a substring of at least one of `title`, `symptom`, `category` or `keywords` (AND, the same as today).
- **Rank:** for each token, +3 if found in `title`, +2 in `keywords`, +1 in `symptom` or `category`. Sort by score descending, ties by `id`.
- An empty or missing `q` returns everything in `id` order.

### 5.5 Endpoints (all under `/api/v1`)

| Method & path          | operation_id     | Params                                                                              | 200 response                         | Errors                    |
| ---------------------- | ---------------- | ----------------------------------------------------------------------------------- | ------------------------------------ | ------------------------- |
| `GET /procedures`      | `listProcedures` | `q`, `category`, `severity`, `limit` (1-100, default 20), `offset` (>=0, default 0) | `ProcedurePage`                      | 422 bad params            |
| `GET /procedures/{id}` | `getProcedure`   | path `id`                                                                           | `Procedure`                          | 404 `procedure_not_found` |
| `GET /categories`      | `listCategories` | none                                                                                | `list[CategoryCount]` sorted by name | none                      |
| `GET /health`          | `getHealth`      | none                                                                                | `Health`                             | none                      |

- Order of operations for `GET /procedures`: repository filter (category, severity), then search/rank, then paginate.
- An unknown category or severity returns an empty page, not an error.

### 5.6 Error shape (`backend/errors.py`)

```json
{
  "error": {
    "code": "procedure_not_found",
    "message": "No procedure with id 'rb-99'.",
    "details": null
  }
}
```

| Source                              | Status   | code                                                  |
| ----------------------------------- | -------- | ----------------------------------------------------- |
| Missing procedure                   | 404      | `procedure_not_found`                                 |
| Unknown route / other HTTPException | 404 etc. | `not_found` / `http_error`                            |
| Request validation                  | 422      | `validation_error` (`details` = offending params)     |
| Unhandled exception                 | 500      | `internal_error` (stack trace logged, never returned) |

### 5.7 Configuration (environment variables, `backend/config.py`)

| Variable               | Default                | Purpose                                                                                                                  |
| ---------------------- | ---------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `RUNBOOK_DATA_PATH`    | `data/procedures.json` | Data file used by the JSON repository                                                                                    |
| `RUNBOOK_CORS_ORIGINS` | empty (CORS off)       | Comma-separated exact origins. Production is same-origin through nginx, so it needs none. A value of `*` logs a warning. |
| `RUNBOOK_SERVE_STATIC` | `0`                    | `1` = local dev only: also serve the `public/` folder at `/`, the same tree nginx serves in production                   |

### 5.8 Docs

- Swagger UI at `/api/docs`, OpenAPI JSON at `/api/openapi.json`, ReDoc off.
- App description, tags, per-endpoint summary and description, field descriptions, examples for success and for 404/422 errors.
- Stable `operation_id`s for tool and agent generation.

## 6. Frontend changes

All frontend files live in `public/` after the move (section 4).

- `public/js/config.js`: `window.RUNBOOK_CONFIG = { API_BASE_URL: "/api/v1" }`. Relative, so it works locally and behind nginx unchanged.
- **Load:** `GET /categories` (chips, plus the overall total from the summed counts) and `GET /procedures?limit=100`.
- **Search and chip changes:** 200 ms debounce, then `GET /procedures?q=&category=&limit=100`. An `AbortController` cancels the in-flight request so stale replies can't overwrite newer ones.
- **Detail view:** `GET /procedures/{id}`. A 404 shows the existing "Procedure not found" view.
- **Loading states:** the existing "Loading procedures…" on first load, "Searching…" in the result count while a search is in flight, and "Loading…" in the procedure view.
- **Error states:** the API's `error.message` (or a network-failure message) in the existing `.status.error` style.
- Removed: `buildSearchText`, `matches` and the `data/procedures.json` fetch. Kept: `isTBD`, DOM helpers, hash routing, `/` and `Esc` shortcuts, focus handling, and state that survives returning to Browse.
- No CSS changes. `index.html` only gains the config script tag.
- Known limit: `limit=100` covers current and planned content. More than 100 procedures would need paging in the UI.

## 7. Deployment deliverables (files + steps only; live server untouched)

Everything lives in `deploy/`. The owner compares each file by hand with the running production config, and we adjust the repo copies together before anything changes on the VM.

### 7.1 Dependencies and local dev

- `backend/requirements.txt` and `backend/requirements-dev.txt`, pinned and checked to install on Python 3.12.
- Local dev (README):
  ```bash
  python3.12 -m venv .venv && source .venv/bin/activate
  pip install -r backend/requirements-dev.txt
  RUNBOOK_SERVE_STATIC=1 uvicorn backend.main:app --reload
  # site: http://localhost:8000   docs: http://localhost:8000/api/docs
  pytest
  ```

### 7.2 nginx (`deploy/nginx/`)

`runbook.conf` is a **full** server config, written to replace `/etc/nginx/conf.d/runbook.conf` after comparison:

- **Port-80 server** for `chgermai.duckdns.org`: copied **exactly** from the live server, including its `# managed by Certbot` lines (301 to HTTPS for the domain).
- **HTTPS server:**
  - The `# managed by Certbot` lines (`listen 443 ssl`, `ssl_certificate`, `ssl_certificate_key`, `include /etc/letsencrypt/options-ssl-nginx.conf`, `ssl_dhparam`) are kept as on the live server.
  - `root /usr/share/nginx/html/public;` and `try_files $uri $uri/ =404;` for the static site.
  - `location /api/` proxies to `http://127.0.0.1:8000` and passes `Host`, `X-Real-IP`, `X-Forwarded-For` and `X-Forwarded-Proto`.
  - **Deny rules** (defense in depth; `root` at `public/` is the real fix). Each returns 404 so the response doesn't confirm the path exists:
    - `/.git` and any other dotfile or dot-folder. This replaces the old `location ~ /\.git` rule.
    - `/backend` and `/data`
    - any path ending in `.old` or `.bak`
- No `/.well-known/acme-challenge/` location: Certbot uses the **nginx** authenticator, which adds its own challenge handling during renewal (risk R1).
- `00-ip-redirect.conf`: **not installed.** The live file has an IPv6 listen the first draft lacked. The repo copy is a reference copy of the live file, and the live file stays unchanged.
- `default.d/deny-git.conf` becomes redundant once the dotfile rule is in the server block. The steps leave it in place; removing it is the owner's choice.

### 7.3 SELinux

nginx must be allowed to connect to the API on `127.0.0.1:8000`. The steps use the boolean:

```bash
sudo setsebool -P httpd_can_network_connect 1   # -P = persists across reboots
getsebool httpd_can_network_connect             # check: "--> on"
```

No relabeling is needed: `public/`, `backend/` and `data/` sit inside the existing checkout, which is already labeled `httpd_sys_content_t`.

### 7.4 systemd (`deploy/systemd/runbook-api.service`)

- Runs `/opt/runbook-api/venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000`, with `WorkingDirectory=/usr/share/nginx/html` and the service user (D8).
- `Environment=` lines for the settings in section 5.7.
- `Restart=on-failure`, plus `NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome` and `PrivateTmp`.
- Because the data is validated at startup, a bad `procedures.json` makes the service fail to start. `systemctl status runbook-api` and `journalctl -u runbook-api` show which record and field failed.

### 7.5 Deploy script (`deploy/deploy.sh`)

The script runs on the VM and does the routine deploy in one step:

1. `git pull` (fast-forward only) in `/usr/share/nginx/html`
2. Install the requirements into the venv if `backend/requirements.txt` changed
3. **Restart the API service on every deploy** (`systemctl restart runbook-api`). The API reads the data once at startup, so this picks up procedure edits as well as code changes.
4. Health check: `curl -fsS http://127.0.0.1:8000/api/v1/health`. On failure the script exits nonzero and prints the last journal lines.

The README states plainly that **every deploy restarts the API service**, both in the deploy section and in "Adding a procedure".

### 7.6 Deploy steps (`deploy/README.md`)

The steps are for the owner to run. Each step has a check.

**First-time setup**

1. `sudo dnf install python3.12`
2. Create the service user, then create the venv in `/opt/runbook-api` and install the requirements.
3. SELinux boolean (7.3).
4. Install the systemd unit, then `systemctl enable --now runbook-api` and check `curl 127.0.0.1:8000/api/v1/health`.
5. Back up `/etc/nginx/conf.d/runbook.conf`. Install the repo version (only `runbook.conf` and the systemd unit are installed), then run `sudo nginx -t`.
6. **Switch-over:** install the new nginx config and run `nginx -t` (step 5), run `git pull`, then reload nginx. The site returns 404 between the pull and the reload. The owner has accepted this brief downtime.
7. Verify:
   - the site loads and search works
   - `https://chgermai.duckdns.org/api/v1/health` responds
   - `/api/docs` loads
   - `/data/procedures.json`, `/data/procedures.json.old`, `/.git/HEAD` and `/backend/main.py` all return 404
   - Certbot renewal still works: see risk R1 (section 11) for the checks

**Routine deploy:** push to GitHub, then on the VM run `deploy/deploy.sh`.

**Rollback:** restore the backed-up nginx configs, run `nginx -t` and reload. Stop and disable `runbook-api`. Then `git checkout` the last commit before the move into `public/`.

## 8. Tests

- `test_data.py`: every record in the real `data/procedures.json` validates against `Procedure`, and ids are unique.
- `test_models.py`: wrong type, missing field, extra field and duplicate id each fail with an error that names the record and field.
- `test_search.py`: AND matching, case-insensitivity, ranking order (title > keywords > symptom/category), empty query returns id order.
- `test_api.py`: runs `TestClient` against a fixture dataset, so content edits can't break it.
  - **Endpoints:** health, list, detail and categories shapes. Category counts sum to the total.
  - **Filters:** category and severity alone and combined, case-insensitive, unknown value returns an empty page.
  - **Search:** narrowing, ranking, combined with filters.
  - **Pagination:** `limit`/`offset` slicing, `total` unaffected, out-of-range `limit` returns 422 in the error shape.
  - **Errors:** missing id returns 404 `procedure_not_found` in the error shape, unknown route returns 404 in the error shape.
  - **Smoke test:** one test against the real data through the app (rb-03 loads, `q=bgp` returns results).

## 9. Commit sequence

One logical change per commit, each with its tests:

1. `chore`: `.gitignore` (venv, caches), pinned `backend/requirements*.txt`
2. `refactor`: move `index.html`, `css/` and `js/` into `public/`. No content changes; `git mv` only, so history follows the files.
3. `feat(backend)`: models, startup validation, `python -m backend.validate`, `test_models.py`, `test_data.py`
4. `feat(backend)`: repository interface + JSON repository
5. `feat(backend)`: search module + `test_search.py`
6. `feat(backend)`: app, config, CORS, error shape, routers, OpenAPI docs + `test_api.py`
7. `feat(frontend)`: `public/js/config.js` + API-driven `app.js`
8. `chore(deploy)`: nginx configs, systemd unit, `deploy.sh`, `deploy/README.md`
9. `docs`: README (structure, setup, endpoints, run, deploy, restart on every deploy) + build log

Commit 2 breaks the live site if it is pulled on the VM before the nginx `root` changes. The switch-over step (7.6, step 6) applies the two back to back; the short downtime is accepted. The VM is not touched until the owner runs those steps.

## 10. Decisions

### Resolved

| #   | Decision                                                                                                                                             | Source            |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------- |
| D1  | URLs under `/api/v1/...`; Python code in **`backend/`**                                                                                              | Owner, 2026-12-02 |
| —   | `deploy/` holds the full nginx server config, the systemd unit and the deploy steps. The owner compares them with production and we adjust together. | Owner, 2026-12-02 |
| —   | Public site moves into **`public/`**; nginx `root` points there. nginx also denies `/.git`, `/backend`, `/data`, dotfiles and `*.old` / `*.bak`.     | Owner, 2026-12-02 |
| —   | SELinux will be updated to allow nginx to reach the API (`httpd_can_network_connect`).                                                               | Owner, 2026-12-05 |
| —   | The deploy script restarts the API service on every deploy; the README says so.                                                                      | Owner, 2026-12-02 |

### Open (default applies unless changed)

| #   | Question                                                                                                                              | Proposed default      |
| --- | ------------------------------------------------------------------------------------------------------------------------------------- | --------------------- |
| D2  | Should `/procedures` items be summaries or full procedures? Full objects save an agent a second call; summaries keep responses small. | Summaries             |
| D3  | `data/procedures.json.old`: delete it, or leave it? It is no longer web-reachable after the move to `public/`.                        | Leave it              |
| D4  | UI result order while searching: ranked (best first) or id order as today?                                                            | Ranked                |
| D5  | Pinning: direct dependencies only, or a full lock of everything installed (starlette, pydantic-core, anyio, ...)?                     | Full lock             |
| D6  | Git: commit on a new branch `feat/fastapi-backend`, without pushing?                                                                  | Yes                   |
| D7  | Base URL: separate `public/js/config.js` or a constant at the top of `app.js`?                                                        | `public/js/config.js` |
| D8  | systemd service user: new unprivileged `runbook` user or `opc` (which has passwordless sudo)?                                         | `runbook`             |

## 11. Risks

| #   | Level    | Risk                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | Mitigation and check                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| --- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| R1 | **High** | **Certbot renewal fails after the move to `public/` and the nginx config replacement.** Certbot uses the **nginx** authenticator (confirmed by the owner). During renewal it finds the server block for `chgermai.duckdns.org` and temporarily adds its own challenge handling. Renewal breaks if the replaced `runbook.conf` changes the `server_name`, the `# managed by Certbot` lines, or the port-80 block Certbot created. The certificate keeps working until it expires, so a failure surfaces up to about 60 days later as an expired certificate. | **Before the change:** confirm `authenticator = nginx` in `/etc/letsencrypt/renewal/chgermai.duckdns.org.conf` and run `sudo certbot renew --dry-run` to get a baseline. **In the repo config:** the port-80 block is copied verbatim from the live server, the `# managed by Certbot` lines in the 443 block are kept as live, and there is no `/.well-known/acme-challenge/` location (the nginx authenticator doesn't need one). **After the config change:** run `sudo certbot renew --dry-run` again. It must pass before the change counts as done. Also check that the renewal timer is still active (`systemctl list-timers \| grep certbot`). **Status:** must be tested and resolved after the config changes. |
| R2  | Medium   | **Service user permissions are not confirmed.** The plan runs the API as a new `runbook` user (D8), but the checkout at `/usr/share/nginx/html` is owned by `opc`. Its current file modes, the venv at `/opt/runbook-api`, and the systemd hardening (`ProtectSystem=strict`, `ProtectHome`) all affect whether the service can read `backend/` and `data/`. `deploy.sh` runs as `opc` and needs `sudo` for `systemctl restart`.                                                                                                                                                                                 | **Before setup:** confirm ownership and modes along the path (`namei -l /usr/share/nginx/html/data/procedures.json`) and that `opc` still has passwordless sudo. **After setup:** `sudo -u runbook test -r /usr/share/nginx/html/data/procedures.json && echo ok`, then start the service and check `journalctl -u runbook-api` for permission errors. **If they fail:** grant read access only (for example group read via a shared group), never write access, and update the unit and steps in `deploy/`.                                                                                                                                                                                                                                                                   |
