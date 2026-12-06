# Deploying the runbook (OCI VM)

Steps for the Oracle Linux 9 VM that serves https://chgermai.duckdns.org.

- **nginx** serves `public/` and proxies `/api/` to the API.
- **uvicorn** runs the API on `127.0.0.1:8000` under systemd, as the unprivileged `runbook` user.
- **The repo checkout stays at `/usr/share/nginx/html`.** Only its `public/` folder is web-visible.

| File | Installs to |
|---|---|
| `nginx/runbook.conf` | `/etc/nginx/conf.d/runbook.conf` |
| `systemd/runbook-api.service` | `/etc/systemd/system/runbook-api.service` |
| `deploy.sh` | run in place from the checkout |
| `db.sh` | run in place: database check, schema and seed (section 6) |
| (you create it) | `/etc/runbook-api.env`: data source and database settings, root-owned, mode 600 (section 6) |

> **`nginx/runbook.conf` replaces the live file.** Its port-80 block and its `# managed by Certbot` lines are copied from the live server. Compare it with the live file before installing.
>
> **`nginx/00-ip-redirect.conf` is a reference copy only.** It is not installed; the live file stays as it is.

---

## 1. Before you start (baseline)

```bash
# Certbot: renewal baseline (risk R1)
sudo grep authenticator /etc/letsencrypt/renewal/chgermai.duckdns.org.conf   # expected: authenticator = nginx
sudo certbot renew --dry-run                                    # must pass now, so we have a baseline
systemctl list-timers | grep -i certbot                         # renewal timer is active

# Live nginx config, to compare with deploy/nginx/
sudo cat /etc/nginx/conf.d/runbook.conf
ls /etc/nginx/default.d/

# Permissions along the path the service will read (risk R2)
namei -l /usr/share/nginx/html/data/procedures.json
sudo -n true && echo "opc has passwordless sudo"
```

Certbot uses the **nginx** authenticator. During renewal it finds the server block for `chgermai.duckdns.org` and temporarily adds its own challenge handling, so `runbook.conf` has no `/.well-known/acme-challenge/` location. What renewal needs is that the `server_name` and the `# managed by Certbot` lines stay exactly as on the live server.

## 2. First-time setup

Run as `opc`. Each step ends with a check. Steps 2.1–2.4 prepare the server without changing what it serves. Step 2.5 is the switch-over. The site returns 404 between the pull and the nginx reload, and this downtime has been accepted.

**2.1 Python 3.12**
```bash
sudo dnf install -y python3.12
python3.12 --version                     # check: Python 3.12.x
```

**2.2 Service user and empty venv**
```bash
sudo useradd --system --no-create-home --shell /sbin/nologin runbook
sudo python3.12 -m venv /opt/runbook-api/venv
id runbook && ls -ld /opt/runbook-api/venv       # check: user and venv exist
```

**2.3 SELinux: allow nginx to connect to the API**
```bash
sudo setsebool -P httpd_can_network_connect 1    # -P persists across reboots
getsebool httpd_can_network_connect              # check: --> on
```

**2.4 Stage the nginx config and systemd unit**

This installs only `runbook.conf` and the systemd unit. `00-ip-redirect.conf` is left alone. Install the files from GitHub (`main` must already contain them) without pulling the checkout yet.
```bash
cd /usr/share/nginx/html && git fetch
sudo cp -a /etc/nginx/conf.d/runbook.conf       /etc/nginx/conf.d/runbook.conf.bak-$(date +%Y%m%d)
git show origin/main:deploy/nginx/runbook.conf             | sudo tee /etc/nginx/conf.d/runbook.conf >/dev/null
git show origin/main:deploy/systemd/runbook-api.service    | sudo tee /etc/systemd/system/runbook-api.service >/dev/null
sudo restorecon -v /etc/nginx/conf.d/runbook.conf /etc/systemd/system/runbook-api.service
sudo systemctl daemon-reload
sudo nginx -t                                    # check: syntax is ok / test is successful
```
nginx keeps running the old config until it is reloaded in 2.5.

> **Backup in conf.d:** nginx only loads `*.conf` files from `conf.d/`, so the `.bak-*` backup above is ignored by nginx.

**2.5 Switch-over**
```bash
cd /usr/share/nginx/html && git pull --ff-only                       # brings in public/ and backend/
sudo /opt/runbook-api/venv/bin/pip install -r backend/requirements.txt

# check (risk R2): the service user can read the code and data
sudo -u runbook test -r data/procedures.json && sudo -u runbook test -r backend/main.py && echo "read ok"

sudo systemctl enable --now runbook-api
curl -s http://127.0.0.1:8000/api/v1/health                          # check: {"status":"ok",...}
sudo systemctl reload nginx                                          # site serves public/ from here on
sudo ausearch -m avc -ts recent                                      # check: no SELinux denials
```
If the read check fails (risk R2), grant **read** access only, for example by putting `runbook` in a group that can read the checkout. Never give it write access. Record any change in `deploy/`.

**2.6 Verify**
```bash
curl -sI https://chgermai.duckdns.org/ | head -1                     # 200
curl -s  https://chgermai.duckdns.org/api/v1/health                  # {"status":"ok",...}
curl -sI https://chgermai.duckdns.org/api/docs | head -1             # 200
for p in /data/procedures.json /data/procedures.json.old /.git/HEAD /backend/main.py /README.md.bak; do
  printf '%s ' "$p"; curl -s -o /dev/null -w '%{http_code}\n' "https://chgermai.duckdns.org$p"
done                                                                  # all 404
curl -sI http://132.226.117.233/ | head -1                           # 301 to the HTTPS domain
sudo certbot renew --dry-run                                          # risk R1: must pass
```
Open the site in a browser, search for `bgp`, open a procedure, and use Back.

**The change is not done until `certbot renew --dry-run` passes after the switch-over (risk R1).**

## 3. Routine deploy

Use this for every deploy after first-time setup. The README's [Routine deploy](../README.md#routine-deploy) section has the same steps.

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
| `Health check failed` and log lines | The API didn't come back after the restart. | Read the log lines the script printed. See [section 5](#5-troubleshooting). |
| `Not possible to fast-forward` | The server's checkout has local changes or has diverged from `main`. | Look at it with `git status` on the server. Don't force it. |

**Checking a deploy by hand**
```bash
curl -s https://chgermai.duckdns.org/api/v1/health    # {"status":"ok","procedures":<count>,...}
```
Then open the site and search for a keyword from your change.

**When `deploy/nginx/` or `deploy/systemd/` changed**

The script doesn't install these files. It prints a `NOTE` when they change. Install them by hand as in step 2.4:
- **nginx:** back up the live file, copy the new one from the checkout, run `sudo nginx -t`, then `sudo systemctl reload nginx`.
- **systemd:** copy the unit, run `sudo systemctl daemon-reload`, then `sudo systemctl restart runbook-api`.

## 4. Rollback

```bash
# nginx: restore the backup from 2.4
sudo cp -a /etc/nginx/conf.d/runbook.conf.bak-YYYYMMDD       /etc/nginx/conf.d/runbook.conf
sudo nginx -t && sudo systemctl reload nginx

# API
sudo systemctl disable --now runbook-api

# Code: go back to the last commit before the move into public/
cd /usr/share/nginx/html && git checkout --detach <commit-before-public-move>
# later, to return:  git checkout main && deploy/deploy.sh
```

## 5. Troubleshooting

| Symptom | Look at |
|---|---|
| `runbook-api` won't start | `journalctl -u runbook-api -n 50`. Invalid data lists every bad record and field. Run `python -m backend.validate` locally. |
| `/api/...` returns 502 | Service down (`systemctl status runbook-api`), or the SELinux boolean is off (`getsebool httpd_can_network_connect`, `ausearch -m avc -ts recent`) |
| Whole site returns 404 | nginx `root` is not `/usr/share/nginx/html/public`, or the pull didn't happen |
| Permission denied in the service log | Risk R2: check `namei -l` on the path and the `runbook` user's read access |
| `/api/...` returns 503 `database_unavailable`, health shows `"database": "unreachable"` | Oracle mode only. Run `sudo deploy/db.sh check`. The service log shows only the Oracle error code (for example `DPY-6005`). To fall back to JSON right away, see 6.6. |

## 6. Oracle Autonomous Database (optional data source)

The API can read procedures from Oracle Autonomous Database instead of `data/procedures.json`. **JSON stays the default.** The API uses Oracle only when `/etc/runbook-api.env` sets `RUNBOOK_REPOSITORY=oracle`.

- **Connection:** python-oracledb in thin mode over TLS. You don't need an Oracle client or a wallet.
- **App user:** `runbook_app` (CREATE SESSION, CREATE TABLE, 100M quota on DATA).
- **Secrets:** the password and DSN live only in `/etc/runbook-api.env`. They never go in the repo, and the API never logs or returns them.

### 6.0 Prerequisites (OCI console)

- **TLS:** under the Autonomous Database's **Network** settings, *Mutual TLS (mTLS) authentication* is **not required**. TLS without a wallet only works then.
- **Access control list:** the database's ACL allows the VM's public IP (or the VM reaches the database through a private endpoint).
- **DSN:** copy the **TLS** connection string (the `(description=...)` string, not mTLS) from *Database connection*.

### 6.1 Code and dependencies

Run a routine deploy (section 3). `deploy.sh` installs the new requirements (`oracledb` and its dependencies) because `backend/requirements.txt` changed. Then install the updated systemd unit, which now has `EnvironmentFile=-/etc/runbook-api.env`:

```bash
cd /usr/share/nginx/html
sudo install -m 644 deploy/systemd/runbook-api.service /etc/systemd/system/runbook-api.service
sudo restorecon -v /etc/systemd/system/runbook-api.service
sudo systemctl daemon-reload && sudo systemctl restart runbook-api
curl -s http://127.0.0.1:8000/api/v1/health    # check: "repository":"json","database":"not_used"
```

### 6.2 Create the env file

```bash
sudo install -m 600 -o root -g root /dev/null /etc/runbook-api.env
sudoedit /etc/runbook-api.env
sudo ls -l /etc/runbook-api.env                 # check: -rw------- root root
```

Format: `KEY=value`, one per line, no quotes, no `export`. Start with the **JSON set**. The database variables can already be present; the API ignores them while `RUNBOOK_REPOSITORY=json`, but `db.sh` uses them.

```ini
# JSON set (current live default)
RUNBOOK_REPOSITORY=json
RUNBOOK_DB_USER=runbook_app
RUNBOOK_DB_PASSWORD=<password>
RUNBOOK_DB_DSN=<TLS (description=...) connect string, on one line>
```

The **Oracle set** is the same file with one line changed:

```ini
# Oracle set
RUNBOOK_REPOSITORY=oracle
RUNBOOK_DB_USER=runbook_app
RUNBOOK_DB_PASSWORD=<password>
RUNBOOK_DB_DSN=<TLS (description=...) connect string, on one line>
```

The API needs all three `RUNBOOK_DB_*` values only when `RUNBOOK_REPOSITORY=oracle`. If any is missing, the service refuses to start, and the log names the missing variable but not its value.

### 6.3 Check, create the table, seed

`deploy/db.sh` reads the env file, then runs the command as the `runbook` user. Each command prints a single OK or FAIL line, with no password, DSN or host.

```bash
cd /usr/share/nginx/html
sudo deploy/db.sh check            # OK: connected; ... or FAIL: ORA-00942: PROCEDURES table not found
sudo deploy/db.sh schema           # dry run: shows what it would run
sudo deploy/db.sh schema --yes     # creates PROCEDURES (safe to re-run)
sudo deploy/db.sh seed             # dry run: validates data/procedures.json, no connection
sudo deploy/db.sh seed --yes       # OK: 19 inserted, 0 updated, 0 unchanged
sudo deploy/db.sh check            # OK: connected; PROCEDURES has 19 rows
```

`seed --yes` uses MERGE, so you can run it again safely. It reports inserted, updated and unchanged rows. It never deletes rows that aren't in the file; it lists them instead.

### 6.4 Switch the API to Oracle (when you decide)

```bash
sudoedit /etc/runbook-api.env                    # RUNBOOK_REPOSITORY=oracle
sudo systemctl restart runbook-api
curl -s http://127.0.0.1:8000/api/v1/health      # check: "repository":"oracle","database":"ok","procedures":19
curl -s "https://chgermai.duckdns.org/api/v1/procedures?q=bgp&limit=3"
```

Then open the site and search, open a procedure, and use Back.

### 6.5 Procedure edits while on Oracle

`deploy.sh` still validates `data/procedures.json` and restarts the API, but **the API now reads the database, not the file.** After a deploy that changes procedures, push the changes to the database:

```bash
sudo /usr/share/nginx/html/deploy/db.sh seed --yes
```

There's no need to restart: the Oracle repository reads the table on every request.

### 6.6 Fall back to JSON

```bash
sudoedit /etc/runbook-api.env                    # RUNBOOK_REPOSITORY=json
sudo systemctl restart runbook-api
curl -s http://127.0.0.1:8000/api/v1/health      # check: "repository":"json"
```

Deleting the env file works too: the leading `-` in `EnvironmentFile=-` lets the service start without it, and it then uses JSON.

