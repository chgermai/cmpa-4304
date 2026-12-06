# Deploying the runbook (OCI VM)

Steps for the Oracle Linux 9 VM that serves https://chgermai.duckdns.org.

- **nginx** serves `public/` and proxies `/api/` to the API.
- **uvicorn** runs the API on `127.0.0.1:8000` under systemd, as the unprivileged `runbook` user.
- **The repo checkout stays at `/usr/share/nginx/html`.** Only its `public/` folder is web-visible.

| File | Installs to |
|---|---|
| `nginx/runbook.conf` | `/etc/nginx/conf.d/runbook.conf` |
| `nginx/00-ip-redirect.conf` | `/etc/nginx/conf.d/00-ip-redirect.conf` |
| `systemd/runbook-api.service` | `/etc/systemd/system/runbook-api.service` |
| `deploy.sh` | run in place from the checkout |

> **The two nginx files are drafts.** They were written from the build log, not copied from the server. Compare each with the live file and reconcile the differences **before** installing. Do this especially for the Certbot lines in `runbook.conf`.

---

## 1. Before you start (baseline)

```bash
# Certbot: how does renewal work today? (risk R1)
sudo cat /etc/letsencrypt/renewal/chgermai.duckdns.org.conf   # note authenticator = and webroot_path =
sudo certbot renew --dry-run                                    # must pass now, so we have a baseline
systemctl list-timers | grep -i certbot                         # renewal timer is active

# Live nginx config, to compare with deploy/nginx/
sudo cat /etc/nginx/conf.d/runbook.conf /etc/nginx/conf.d/00-ip-redirect.conf
ls /etc/nginx/default.d/

# Permissions along the path the service will read (risk R2)
namei -l /usr/share/nginx/html/data/procedures.json
sudo -n true && echo "opc has passwordless sudo"
```

If `authenticator = webroot`, the `/.well-known/acme-challenge/` locations in `runbook.conf` must use a `root` equal to `webroot_path`. The draft uses `/usr/share/nginx/html`, the old web root. If `authenticator = nginx`, keep the `# managed by Certbot` lines exactly as they are in the live file.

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

Install the files from GitHub (`main` must already contain them) without pulling the checkout yet.
```bash
cd /usr/share/nginx/html && git fetch
sudo cp -a /etc/nginx/conf.d/runbook.conf       /etc/nginx/conf.d/runbook.conf.bak-$(date +%Y%m%d)
sudo cp -a /etc/nginx/conf.d/00-ip-redirect.conf /etc/nginx/conf.d/00-ip-redirect.conf.bak-$(date +%Y%m%d)
git show origin/main:deploy/nginx/runbook.conf             | sudo tee /etc/nginx/conf.d/runbook.conf >/dev/null
git show origin/main:deploy/nginx/00-ip-redirect.conf      | sudo tee /etc/nginx/conf.d/00-ip-redirect.conf >/dev/null
git show origin/main:deploy/systemd/runbook-api.service    | sudo tee /etc/systemd/system/runbook-api.service >/dev/null
sudo restorecon -v /etc/nginx/conf.d/*.conf /etc/systemd/system/runbook-api.service
sudo systemctl daemon-reload
sudo nginx -t                                    # check: syntax is ok / test is successful
```
nginx keeps running the old config until it is reloaded in 2.5.

> **Backups in conf.d:** nginx only loads `*.conf` files from `conf.d/`, so the `.bak-*` backups above are ignored by nginx.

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

After pushing to GitHub:

```bash
ssh -i ~/.ssh/oci_runbook opc@132.226.117.233 /usr/share/nginx/html/deploy/deploy.sh
```

`deploy.sh` does the following:
1. Pulls (fast-forward only).
2. Reinstalls requirements if `backend/requirements.txt` changed.
3. Validates the procedure data.
4. **Restarts the API service.**
5. Checks `/api/v1/health`.

> **Every deploy restarts the API service**, even when only procedures changed. The API reads `data/procedures.json` once at startup, so restarting is how data edits go live. If the data is invalid, the script stops **before** restarting, and the running API keeps serving the last good data.

Changes to `deploy/nginx/` or `deploy/systemd/` are not applied automatically. The script prints a reminder, and you apply them as in step 2.4 (copy from the checkout, `nginx -t`, then reload nginx or run `daemon-reload` and restart the service).

## 4. Rollback

```bash
# nginx: restore the backups from 2.4
sudo cp -a /etc/nginx/conf.d/runbook.conf.bak-YYYYMMDD       /etc/nginx/conf.d/runbook.conf
sudo cp -a /etc/nginx/conf.d/00-ip-redirect.conf.bak-YYYYMMDD /etc/nginx/conf.d/00-ip-redirect.conf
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
