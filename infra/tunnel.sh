#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
if [ ! -f .env.tunnel ]; then
    python3 - <<'PY'
import secrets
with open(".env.tunnel", "x") as f:
    print("PUBLIC_HOST=quantflow.example.com", file=f)
    print("QF_RELEASE=", file=f)
    print("TUNNEL_TOKEN=", file=f)
    for key in ("DJANGO_SECRET", "POSTGRES_PASSWORD", "APP_PASSWORD"):
        print(key, secrets.token_urlsafe(48), sep="=", file=f)
PY
fi
chmod 600 .logininfo .env.tunnel
unset TOSS_AUTO_ORDERS TOSS_MANUAL_ORDERS TUNNEL_TOKEN PUBLIC_HOST DJANGO_SECRET POSTGRES_PASSWORD APP_PASSWORD
exec docker compose --env-file .env.tunnel -p quantflow-tunnel -f compose.tunnel.yaml "$@"
