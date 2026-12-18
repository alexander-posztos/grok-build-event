#!/usr/bin/env bash
set -euo pipefail

# Deploy a pinned git commit of this repo to Google Cloud Run.
# Usage: ./deploy.sh [git-ref]   (defaults to HEAD)

REF="${1:-HEAD}"
SERVICE="${SERVICE:-grok-whiteboard}"
REGION="${REGION:-europe-west1}"
PROJECT="${PROJECT:-posztos-site}"
MIN_INSTANCES="${MIN_INSTANCES:-1}"

ROOT="$(git rev-parse --show-toplevel)"
FULL_SHA="$(git -C "$ROOT" rev-parse "${REF}^{commit}")"
SHORT_SHA="$(git -C "$ROOT" rev-parse --short=7 "$FULL_SHA")"
BUILD_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
STAMP="$(date -u +%H%M%S)"

if [[ "$REF" == "HEAD" ]] && [[ -n "$(git -C "$ROOT" status --porcelain -- backend frontend Dockerfile pyproject.toml uv.lock)" ]]; then
  echo "Note: deploying committed tree $SHORT_SHA only (uncommitted local edits are excluded)."
fi

STAGE="$(mktemp -d)"
ENV_FILE="$(mktemp)"
cleanup() {
  rm -rf "$STAGE" "$ENV_FILE"
}
trap cleanup EXIT

# Export the exact committed tree so the deployed container matches the git SHA.
git -C "$ROOT" archive "$FULL_SHA" | tar -x -C "$STAGE"

cat > "$STAGE/.build-info.json" <<EOF
{"git_commit": "${FULL_SHA}", "build_time": "${BUILD_TIME}"}
EOF

# Load runtime secrets from .secrets/.env.local or .env.local into a temporary YAML env file.
python3 - "$ROOT" "$ENV_FILE" "$FULL_SHA" "$BUILD_TIME" <<'PY'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
out = Path(sys.argv[2])
full_sha = sys.argv[3]
build_time = sys.argv[4]

keys = ("MAZED_API_KEY", "LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")
env = {}
for candidate in (root / ".env.local", root / ".secrets" / ".env.local"):
    if not candidate.is_file():
        continue
    for raw in candidate.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k in keys and v:
            env[k] = v

env["GIT_COMMIT"] = full_sha
env["BUILD_TIME"] = build_time

# JSON is valid YAML for gcloud --env-vars-file and avoids escaping issues.
out.write_text(json.dumps(env, indent=2), encoding="utf-8")
PY

echo "Deploying ${SERVICE} at commit ${FULL_SHA} (${SHORT_SHA}) to ${PROJECT}/${REGION}..."

gcloud run deploy "$SERVICE" \
  --source "$STAGE" \
  --project "$PROJECT" \
  --region "$REGION" \
  --allow-unauthenticated \
  --port 8080 \
  --memory 1Gi \
  --cpu 1 \
  --min-instances "$MIN_INSTANCES" \
  --max-instances 1 \
  --timeout 3600 \
  --no-cpu-throttling \
  --env-vars-file "$ENV_FILE" \
  --labels "git-commit=${SHORT_SHA}" \
  --revision-suffix "c-${SHORT_SHA}-${STAMP}"

URL="$(gcloud run services describe "$SERVICE" --project "$PROJECT" --region "$REGION" --format='value(status.url)')"
REV="$(gcloud run services describe "$SERVICE" --project "$PROJECT" --region "$REGION" --format='value(status.latestReadyRevisionName)')"
CREATED="$(gcloud run revisions describe "$REV" --project "$PROJECT" --region "$REGION" --format='value(metadata.creationTimestamp)')"

echo ""
echo "Live URL:   ${URL}"
echo "Commit:     ${FULL_SHA}"
echo "Revision:   ${REV}"
echo "Created at: ${CREATED}"
echo "Health:     $(curl -fsS "${URL}/api/health")"
