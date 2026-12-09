# Network Operations Runbook

CMPA-4304 capstone project. A searchable web based runbook that guides network operations staff in mitigating common network issues, or escalating them correctly.

- **Frontend:** plain HTML, CSS and JavaScript in `public/`. No framework or build step. It gets all of its data from the API.
- **Backend:** a read-only FastAPI app in `backend/`, served at `/api/v1`. It is the only code that reads the data. The data comes from `data/procedures.json` by default, or from Oracle Autonomous Database when `RUNBOOK_REPOSITORY=oracle` (see [Data sources](#data-sources)).
- **Production:** nginx serves `public/` and proxies `/api/` to the API, which runs under uvicorn on the same server. See [deploy/README.md](deploy/README.md).

## Project structure

```
public/                 The website (the only folder nginx serves)
  index.html            Page shell: header, Browse view, empty Procedure view
  css/styles.css        All styles (color variables at the top, responsive below 760px)
  js/config.js          API_BASE_URL: the one place the API location is set
  js/app.js             Calls the API; renders list, search, filters, procedure view
backend/                FastAPI app
  main.py               App setup: routes under /api/v1, errors, CORS, docs at /api/docs
  models.py             Pydantic models (Procedure matches the JSON fields exactly)
  repository.py         Data access interface + JSON-file implementation
  db/                   Oracle repository, schema.sql, schema/seed/check commands
  search.py             Search and ranking (self-contained, replaceable)
  synonyms.py           Loads and validates synonyms.json (search synonym groups)
  errors.py             The single JSON error shape
  config.py             Settings from environment variables
  validate.py           `python -m backend.validate`: check the data file
  routers/              One module per endpoint group
  requirements*.txt     Pinned dependencies (runtime, and dev/test)
data/procedures.json    The procedures (the only file you edit to add content)
tests/                  pytest suite
deploy/                 nginx config, systemd unit, deploy script and steps
docs/                   Build logs and the API build plan
```

## Running locally

Needs Python 3.12 or newer. From the repo root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements-dev.txt

RUNBOOK_SERVE_STATIC=1 uvicorn backend.main:app --reload
```

- Site: http://localhost:8000
- API docs: http://localhost:8000/api/docs

`RUNBOOK_SERVE_STATIC=1` makes uvicorn serve `public/` as well, so one command runs the whole site. In production nginx serves `public/` instead. Opening `index.html` directly from disk won't work, because the page needs the API.

Run the tests:

```bash
pytest
```

Tests marked `oracle` need a real database. They're skipped unless `RUNBOOK_DB_USER`, `RUNBOOK_DB_PASSWORD` and `RUNBOOK_DB_DSN` are set. Everything else uses the JSON data or a fake database.

## API

All endpoints are `GET`, return JSON, and live under `/api/v1`. Interactive docs with descriptions and examples are at `/api/docs`, and the OpenAPI spec is at `/api/openapi.json`.

| Endpoint | Returns |
|---|---|
| `/procedures` | Search and list. Optional `q` (search words), `category`, `severity`, `limit` (1–100, default 20) and `offset`. Response: `{"items": [...], "total", "limit", "offset"}`. Items are summaries: `id`, `title`, `category`, `severity` and `symptom`. |
| `/procedures/{id}` | One full procedure (all 10 fields), or 404 `procedure_not_found` |
| `/categories` | `[{"name", "count"}]`, sorted by name |
| `/health` | `{"status", "procedures", "version", "repository", "database"}`. `repository` is `json` or `oracle`. `database` is `not_used`, `ok` or `unreachable`. Returns 503 with `"status": "unavailable"` when the database is unreachable. Never includes connection details. |

Examples:

```bash
curl "http://localhost:8000/api/v1/procedures?q=bgp+provider&limit=5"
curl "http://localhost:8000/api/v1/procedures?category=BGP%20%26%20Routing&severity=High"
curl  http://localhost:8000/api/v1/procedures/rb-03
```

Every error has the same shape:

```json
{ "error": { "code": "procedure_not_found", "message": "No procedure with id 'rb-99'.", "details": null } }
```

The codes are `procedure_not_found`, `not_found`, `method_not_allowed`, `validation_error` (with the bad parameters in `details`), `database_unavailable` (HTTP 503, Oracle mode only), `http_error` and `internal_error`.

### Configuration

| Environment variable | Default | Purpose |
|---|---|---|
| `RUNBOOK_REPOSITORY` | `json` | Data source: `json` or `oracle` |
| `RUNBOOK_DATA_PATH` | `data/procedures.json` | Procedures file (json repository) |
| `RUNBOOK_DB_USER`, `RUNBOOK_DB_PASSWORD`, `RUNBOOK_DB_DSN` | none | Oracle login and TLS `(description=...)` connect string. Required only for `oracle`. Never logged. |
| `RUNBOOK_CORS_ORIGINS` | empty (CORS off) | Comma-separated exact origins allowed to call the API from another site. Not needed in production, where the page and the API share an origin. |
| `RUNBOOK_SERVE_STATIC` | `0` | `1` = also serve `public/` (local dev only) |
| `RUNBOOK_SYNONYMS_PATH` | `backend/synonyms.json` | Search synonym groups. A missing or invalid file stops startup. |

## Data sources

The API reads procedures through a repository interface (`backend/repository.py`). Two implementations return identical results:

| `RUNBOOK_REPOSITORY` | Reads from | Notes |
|---|---|---|
| `json` (default) | `data/procedures.json` | Loaded and validated once at startup. Edits need an API restart, which every deploy does. |
| `oracle` | `PROCEDURES` table in Oracle Autonomous Database | python-oracledb thin mode over TLS, with no wallet and no Oracle client. A connection pool of 1 to 4 connections opens on the first request. Rows are validated with the same model. If the database is down, data endpoints return 503 `database_unavailable` and health reports `"database": "unreachable"`. |

Both repositories filter by category and severity, then rank and page the results with the same shared code, so ordering never differs between them. To get the data into Oracle:

```bash
python -m backend.db.schema --yes   # create PROCEDURES (idempotent)
python -m backend.db.seed --yes     # MERGE data/procedures.json into it (idempotent)
python -m backend.db.check          # OK/FAIL, row count
```

All three read the `RUNBOOK_DB_*` variables (see `.env.example`). On the server, run them through `deploy/db.sh`; see [deploy/README.md](deploy/README.md) section 6. While the API uses Oracle, procedure edits go live after `seed --yes`, not after a restart.

## How the data is processed

1. **Validated at startup.** With the default JSON data source, the API loads `data/procedures.json` once, when it starts. Every record is checked against the `Procedure` model: exactly the 10 fields, correct types, an `id` in `rb-NN` format, no blank text fields, and no duplicate ids. If anything is wrong, the API **refuses to start** and lists every bad record and field. It never serves partial data.
2. **Edits need a restart.** The file is not re-read while the API runs. Locally, `--reload` restarts it when you save Python files. Restart it by hand after editing the data. On the server, `deploy/deploy.sh` restarts the API on **every** deploy.
3. **Search** (`backend/search.py`). The query is split into words. A procedure matches only if **every** word appears (case-insensitive) somewhere in its `title`, `keywords`, `symptom` or `category`, so adding words narrows the results: `bgp firmware` is stricter than `bgp`. Results are ranked: a word in the title counts most (3), then in keywords (2), then in the symptom or category (1). Ties stay in id order. `checks`, `resolution` and `escalate_if` are **not** searched, so put the words people will search for in `keywords`.

   **Synonyms** (`backend/synonyms.json`). Each group lists terms that mean the same thing (`"restart", "reboot", "reload"`). When a search word is a whole term in a group, the other terms in that group also count, at half the weight of the word as typed. If the whole query is a multi-word term (`internet down`), it is searched as one phrase. Procedures that contain more of the typed words as typed always rank first, so an exact match never ranks below a synonym-only one. Every word must still match. Terms must be lowercase, each group needs at least 2 terms, and a term may appear in only one group; otherwise the API refuses to start. Restart the API after editing the file (a routine deploy does this).
4. **Category chips.** The chips come from `/categories`, sorted alphabetically, with "All" first. A new category appears as a chip automatically. Chip and search filters combine, and the server applies both.
5. **In the browser.** Typing waits 200 ms after the last keystroke, then asks the API. A newer request cancels an older one, so results never arrive out of order.
6. **Procedure view.** Each card links to `#<id>` (for example `#rb-03`). The page fetches `/procedures/<id>`, so links can be bookmarked and shared. An `id` that doesn't exist shows "Procedure not found".
7. **Missing values.** The API returns `"TBD"` and other values unchanged. The page shows `severity`, `escalate_if` and `escalate_to` that are blank, empty or `"TBD"` as a visible "Not defined yet" badge (or "Severity: not set") instead of hiding them.
8. **Display only.** All text is inserted as plain text, never as HTML, so tags typed into the JSON appear literally rather than being rendered.

## Deployment

Production is an Oracle Linux 9 VM at https://chgermai.duckdns.org.
- **nginx** serves `public/` and proxies `/api/` to uvicorn on `127.0.0.1:8000`.
- **uvicorn** runs as the `runbook-api` systemd service.
- **The repo checkout** on the server is `/usr/share/nginx/html`.

The server is already set up, so day to day you only need the routine deploy below. First-time setup, rollback and troubleshooting are in [deploy/README.md](deploy/README.md).

### Routine deploy

1. **Check locally first.**
   ```bash
   python -m backend.validate   # if you changed data/procedures.json
   pytest
   ```
2. **Commit and push to `main`.**
3. **Run the deploy script on the server.**
   ```bash
   ssh -i ~/.ssh/oci_runbook opc@132.226.117.233 /usr/share/nginx/html/deploy/deploy.sh
   ```
   It ends with `Deploy OK`, or exits with an error.

The script does the following:
1. Pulls `main` (fast-forward only).
2. Reinstalls Python requirements if `backend/requirements.txt` changed.
3. Validates `data/procedures.json`.
4. **Restarts the API service.**
5. Checks `/api/v1/health`.

> **Every deploy restarts the API service**, even when only procedures changed. The API reads `data/procedures.json` once at startup, so a restart is how data edits go live. The restart takes a second or two, and `/api/...` requests can fail during it. The static pages stay up.

**If the deploy fails**

| Script output | What happened | What to do |
|---|---|---|
| `Data is invalid: NOT restarting runbook-api` | Validation failed. The API was **not** restarted and still serves the last good data. The new static files are already live. | Fix the records listed, push, and deploy again. |
| `Health check failed` and log lines | The API didn't come back after the restart. | Read the log lines the script printed. See Troubleshooting in [deploy/README.md](deploy/README.md). |
| `Not possible to fast-forward` | The server's checkout has local changes or has diverged from `main`. | Look at it with `git status` on the server. Don't force it. |

**Checking a deploy by hand**
```bash
curl -s https://chgermai.duckdns.org/api/v1/health    # {"status":"ok","procedures":<count>,...}
```
Then open the site and search for a keyword from your change.

**When `deploy/nginx/` or `deploy/systemd/` changed**

The script doesn't install these files. It prints a `NOTE` when they change. Install them by hand as in step 2.4 of [deploy/README.md](deploy/README.md):
- **nginx:** run `nginx -t`, then reload nginx.
- **systemd:** run `systemctl daemon-reload`, then restart the service.

## Data format

`data/procedures.json` is a JSON **array** of procedure objects. Every object has the same 10 fields:

| Field | Type | Shown as | Notes |
|---|---|---|---|
| `id` | string | URL (`#rb-03`) | Unique. Format `rb-NN`. Never reuse or change an existing id; links depend on it. |
| `title` | string | Card and page heading | Short, describes the symptom. Searched. |
| `category` | string | Tag and filter chip | Reuse an existing category exactly (spelling and `&` matter) unless you mean to add a new chip. Searched. |
| `severity` | string | Tag | Currently `Critical`, `High` or `Medium`. |
| `symptom` | string | Card summary and "Symptom" section | What the operator sees. Searched. |
| `keywords` | string[] | Not shown | Search terms people will type (`"bgp"`, `"dropped packets"`). Lowercase. Searched. |
| `checks` | string[] | Numbered "Checks" list | Things to confirm before acting, in order. |
| `resolution` | string[] | Numbered "Resolution" list | Steps in order. End with one or more `Follow-up:` steps. |
| `escalate_if` | string[] | "Escalate if…" sidebar | Conditions that mean stop and escalate. Last item starts with `Include:` and lists what to hand over. |
| `escalate_to` | string | "Escalate to:" in the sidebar | Who to contact, e.g. `On-call network engineer`. |

Field names and types must stay exactly as above. The API's `Procedure` model (`backend/models.py`) matches them exactly and rejects anything else. A later move to a database relies on these names too.

Current categories: `Addressing & Switching`, `BGP & Routing`, `Change & Config Management`, `Multicast, Timing & Hardware`, `Platform Services`, `Redundancy & Maintenance`.

### Example entry

```json
{
  "id": "rb-03",
  "title": "Multicast Packets Dropping on One Port",
  "category": "Multicast, Timing & Hardware",
  "severity": "Medium",
  "symptom": "Multicast traffic through one switch port is dropped. A downstream system or monitor goes blind and the port's discard counter climbs steadily.",
  "keywords": ["multicast", "port", "discards", "buffer", "dropped packets", "monitoring gap"],
  "checks": [
    "Check input discards and errors on the port. Note whether they are increasing.",
    "Check whether only multicast through that port is affected and other traffic is fine.",
    "Compare the hardware model and software version with the vendor's known-issue list for stuck buffers or input drops.",
    "Check whether the same traffic arrives cleanly through another path."
  ],
  "resolution": [
    "If the port carries only this traffic and a redundant path exists, the on-call engineer may shut the interface so traffic uses the other path.",
    "Confirm the downstream system or monitor recovers.",
    "Open a vendor case citing the known issue.",
    "Follow-up: schedule the software upgrade the vendor names as the fix."
  ],
  "escalate_if": [
    "There is no redundant path for the traffic.",
    "Discards continue after the port is shut or on other ports.",
    "Include: switch, port, counter values over time, hardware model and software version."
  ],
  "escalate_to": "On-call network engineer"
}
```

## Adding a procedure

1. **Pick an id.** Use the next unused `rb-NN` number. Gaps in the sequence are fine; duplicates are not.
2. **Copy the template** below into `data/procedures.json`. Add it inside the outer `[ ]`, separated from the previous entry by a comma. JSON does not allow a comma after the last entry.
3. **Fill in every field.** If you don't know the escalation details yet, use `"TBD"` (or `["TBD"]` for `escalate_if`). The page will flag it as "Not defined yet" rather than guessing.
4. **Keep content generic.** Content must be fictional or based on public information. Don't include employer names, site names, internal tool names, IP addresses or credentials.
5. **Validate the file** (see below), then check it locally: run the app, search for one of your keywords, open the procedure, and confirm the "Escalate if" sidebar looks right.
6. **Commit, push and deploy.** Follow [Routine deploy](#routine-deploy). The deploy **restarts the API**, which is how the new data goes live (the API reads the file once at startup).

### Template

```json
{
  "id": "rb-NN",
  "title": "",
  "category": "",
  "severity": "TBD",
  "symptom": "",
  "keywords": [],
  "checks": [],
  "resolution": [
    "Follow-up: "
  ],
  "escalate_if": [
    "Include: "
  ],
  "escalate_to": "TBD"
}
```

### Validating the file

A single error (a missing comma, a wrong type, a duplicate id) stops the API from starting, so check before committing. From the repo root, with the virtual environment active:

```bash
python -m backend.validate
```

It prints `OK: <count> procedures`, or lists every record and field that's wrong. `pytest` runs the same check as part of the test suite.
