#!/usr/bin/env bash
# Run a database command on the VM with the settings from /etc/runbook-api.env,
# as the unprivileged runbook user:
#
#   sudo /usr/share/nginx/html/deploy/db.sh check
#   sudo /usr/share/nginx/html/deploy/db.sh schema --yes
#   sudo /usr/share/nginx/html/deploy/db.sh seed [--yes]
#
# Needs sudo because the env file is root-only (mode 600). The file is read
# line by line rather than sourced: the DSN contains parentheses, which bash
# would parse as an array. Nothing from the file is printed.

set -euo pipefail

ENV_FILE="${ENV_FILE:-/etc/runbook-api.env}"
REPO_DIR="${REPO_DIR:-/usr/share/nginx/html}"
VENV="${VENV:-/opt/runbook-api/venv}"

usage() { echo "usage: sudo $0 check | schema [--yes] | seed [--yes]" >&2; exit 2; }

[ $# -ge 1 ] || usage
command="$1"; shift
case "$command" in check|schema|seed) ;; *) usage ;; esac

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo (the env file is readable by root only)." >&2; exit 1; }
[ -r "$ENV_FILE" ] || { echo "FAIL: $ENV_FILE not found" >&2; exit 1; }

while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
        ''|\#*) ;;
        RUNBOOK_*=*) export "$line" ;;
    esac
done < "$ENV_FILE"

cd "$REPO_DIR"
exec runuser -u runbook -- env PYTHONDONTWRITEBYTECODE=1 "$VENV/bin/python" -m "backend.db.$command" "$@"
