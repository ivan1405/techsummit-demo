#!/usr/bin/env bash
set -euo pipefail

export LLM_PROVIDER=none ANTHROPIC_API_KEY= MCP_ANALYST_TOKEN=analyst-demo-token
project="techsummit-e2e-$(date +%s)-$$"
compose=(docker compose --env-file /dev/null -p "$project" -f docker-compose.yml -f e2e/compose.yml)
cleanup() {
  local status=$?
  if (( status != 0 )); then "${compose[@]}" logs --tail=50 || true; fi
  "${compose[@]}" down -v --remove-orphans
}
trap cleanup EXIT
"${compose[@]}" up --build -d --wait
export E2E_URL="http://$("${compose[@]}" port ui 80)"
npm --prefix e2e test
