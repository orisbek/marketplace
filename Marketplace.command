#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v npm >/dev/null && [[ -s "$HOME/.nvm/nvm.sh" ]]; then
  source "$HOME/.nvm/nvm.sh"
fi
if ! docker info >/dev/null 2>&1; then
  open -g -a Docker
  for i in {1..90}; do docker info >/dev/null 2>&1 && break; sleep 2; done
fi
if curl -fsS http://127.0.0.1:5173/ 2>/dev/null |grep -q 'SÁLEM'; then
  bash devops/demo.sh up -d --wait --wait-timeout 180 db catalog orders reviews
  bash devops/local/seed-fashion.sh
  open http://127.0.0.1:5173/
  exit 0
fi
bash devops/demo.sh up -d --wait --wait-timeout 180 db catalog orders reviews
  bash devops/local/seed-fashion.sh
cd frontend
[[ -d node_modules/lucide-react ]] || npm ci --no-fund --no-audit
exec npm run dev -- --host 127.0.0.1 --port 5173 --strictPort --open
