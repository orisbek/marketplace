#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
file=devops/.env.local
if [ ! -e "$file" ]; then
  (umask 077
   for key in POSTGRES_PASSWORD INTERNAL_TOKEN WEBHOOK_TOKEN ROOT_PASSWORD UPLOADER_SECRET MODERATION_SECRET; do
     echo "$key=$(openssl rand -hex 24)"
   done > "$file")
fi
set -a
source "$file"
export POSTGRES_USER=mp POSTGRES_DB=mp
set +a
demo_compose() { docker compose -p mpdemo --env-file "$file" -f docker-compose.yml -f compose.demo.yaml -f compose.k3s.yaml "$@"; }
case "${1:-start}" in
  start)
    demo_compose up --build -d --wait --wait-timeout 180
    bash devops/local/seed-fashion.sh
    unset POSTGRES_PASSWORD INTERNAL_TOKEN WEBHOOK_TOKEN ROOT_PASSWORD UPLOADER_SECRET MODERATION_SECRET
    cd frontend
    [ -d node_modules/lucide-react ] || npm ci --no-audit --no-fund
    exec npm run dev -- --host 127.0.0.1 --port 5173 --strictPort ;;
  stop-lab) demo_compose stop k3s ;;
  stop) demo_compose stop ;;
  *) demo_compose "$@" ;;
esac
