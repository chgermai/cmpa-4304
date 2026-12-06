#!/usr/bin/env bash
# Routine deploy, run on the VM as opc after pushing to GitHub:
#   /usr/share/nginx/html/deploy/deploy.sh
#
# 1. git pull (fast-forward only)
# 2. reinstall Python requirements if backend/requirements.txt changed
# 3. validate the procedure data (abort before restarting if it is invalid,
#    so the running API keeps serving the last good data)
# 4. restart the API service. This happens on EVERY deploy: the API reads
#    the data once at startup, so a restart is how procedure edits go live.
# 5. health check; on failure print the service log and exit nonzero
#
# nginx config in deploy/nginx/ is NOT applied by this script; see deploy/README.md.

set -euo pipefail

REPO_DIR="${REPO_DIR:-/usr/share/nginx/html}"
VENV="${VENV:-/opt/runbook-api/venv}"
SERVICE="${SERVICE:-runbook-api}"
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:8000/api/v1/health}"
export PYTHONDONTWRITEBYTECODE=1

cd "$REPO_DIR"

old=$(git rev-parse HEAD)
git pull --ff-only
new=$(git rev-parse HEAD)
echo "Code: ${old:0:7} -> ${new:0:7}"

if [ "$old" != "$new" ] && ! git diff --quiet "$old" "$new" -- backend/requirements.txt; then
    echo "backend/requirements.txt changed: installing requirements"
    sudo "$VENV/bin/pip" install --quiet -r backend/requirements.txt
fi

if [ "$old" != "$new" ] && ! git diff --quiet "$old" "$new" -- deploy/nginx deploy/systemd; then
    echo "NOTE: deploy/nginx or deploy/systemd changed. Apply those by hand (deploy/README.md)."
fi

echo "Validating procedure data"
if ! "$VENV/bin/python" -m backend.validate data/procedures.json; then
    echo "Data is invalid: NOT restarting $SERVICE (it keeps serving the last good data)." >&2
    exit 1
fi

echo "Restarting $SERVICE"
sudo systemctl restart "$SERVICE"

for _ in $(seq 1 10); do
    if curl -fsS "$HEALTH_URL"; then
        echo
        echo "Deploy OK"
        exit 0
    fi
    sleep 1
done

echo "Health check failed: $HEALTH_URL" >&2
sudo journalctl -u "$SERVICE" -n 30 --no-pager >&2
exit 1
