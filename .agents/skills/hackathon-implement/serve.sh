#!/bin/bash
# Per-issue dev servers for a worktree. Usage: serve.sh <issue-number> [stop]
# Run from the worktree root. Installs deps and env files if missing, picks free
# ports starting at 8000+N (backend) and 5200+N (frontend), and prints the URL.
# Running it again restarts the servers of issue N instead of starting a second set.
set -euo pipefail
N=${1:?usage: serve.sh <issue-number> [stop]}
state=/tmp/hackathon-issue-$N

stop() {
  # Kill by port, the listening process is a child of the one we started.
  for port in $(cat "$state.ports" 2>/dev/null); do
    lsof -ti tcp:"$port" -sTCP:LISTEN | xargs kill 2>/dev/null || true
  done
  rm -f "$state.ports"
}

if [ "${2:-}" = stop ]; then
  stop
  echo "stopped servers for issue $N"
  exit 0
fi
stop
sleep 1

demo=$(git worktree list --porcelain | head -1 | cut -d' ' -f2)

# Free disk: remove other issue worktrees whose issue was closed over 10 minutes ago
# (its thread is done by then), that are clean and have nothing unpushed.
git fetch -q origin || true
git worktree list --porcelain | awk '/^worktree/{w=$2} /^branch refs\/heads\/issue-/{sub("refs/heads/","",$2); print w, $2}' |
while read -r w b; do
  [ "$w" = "$PWD" ] && continue
  n=${b#issue-}; n=${n%%-*}
  closed=$(gh issue view "$n" --json closedAt --jq '.closedAt // ""' 2>/dev/null) || continue
  [ -n "$closed" ] || continue
  [ $(( $(date +%s) - $(date -j -u -f '%Y-%m-%dT%H:%M:%SZ' "$closed" +%s) )) -gt 600 ] || continue
  [ -z "$(git -C "$w" status --porcelain)" ] && [ "$(git rev-list --count origin/main.."$b")" = 0 ] || continue
  git worktree remove --force "$w" && git branch -q -D "$b" && echo "removed finished worktree $b"
done || true
ls .env.local* >/dev/null 2>&1 || cp "$demo"/.env.local* .
[ -d .venv ] || uv sync -q
[ -d frontend/node_modules ] || (cd frontend && npm ci --silent)

busy() { lsof -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }
B=$((8000 + N)); F=$((5200 + N))
while busy $B || busy $F; do B=$((B + 100)); F=$((F + 100)); done

# --reload so backend edits are live, a stale backend answers new routes with 404.
nohup .venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port $B --reload --reload-dir backend > "$state-backend.log" 2>&1 &
# exec, so no wrapper shell stays behind holding the caller's stdout (a piped call would hang).
(cd frontend && BACKEND_PORT=$B exec nohup node_modules/.bin/vite --port $F --strictPort > "$state-frontend.log" 2>&1) &
echo "$B $F" > "$state.ports"

for _ in $(seq 30); do
  if curl -sf "http://localhost:$F/api/health" >/dev/null; then
    echo "app http://localhost:$F  backend http://127.0.0.1:$B  logs $state-*.log"
    exit 0
  fi
  sleep 1
done
echo "servers did not come up, see $state-*.log" >&2
exit 1
