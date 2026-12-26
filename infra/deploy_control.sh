#!/usr/bin/env bash
# Build the Vite UI, push bulkhead-control to Sprite 1, register :8080 service.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API="${SPRITES_API_BASE:-https://api.sprites.dev/v1}"
VERSION="${SPRITES_API_VERSION:-2026-12-01}"
CONTROL="${CONTROL_SPRITE_NAME:-bulkhead-control}"

: "${FLY_API_TOKEN:?Set FLY_API_TOKEN to a Sprites 2 fm2_ root token}"
command -v jq >/dev/null || { echo "jq required"; exit 1; }

# Sprites 2 OpenAPI accepts both `Bearer fm2_...` and `FlyV1 fm2_...`.
if [[ "${FLY_API_TOKEN}" == FlyV1\ * ]]; then
  AUTH_HEADER=("Authorization: ${FLY_API_TOKEN}")
else
  AUTH_HEADER=("Authorization: Bearer ${FLY_API_TOKEN}")
fi
HEADERS=(-H "${AUTH_HEADER[0]}" -H "Sprites-Api-Version: ${VERSION}")

sprite_exec() {
  local name="$1" cmd="$2" timeout="${3:-120000}"
  local resp
  resp="$(curl -fsS -X POST "${API}/sprites/${name}/exec" "${HEADERS[@]}" \
    -H 'Content-Type: application/json' \
    -d "$(jq -n --arg c "$cmd" --argjson t "$timeout" '{command: $c, timeout_ms: $t}')")"
  echo "$resp" | jq -r 'select(.type=="stdout" or .type=="stderr") | .data // empty'
  if echo "$resp" | jq -s -e 'any(.[]; .type == "error")' >/dev/null; then
    echo "exec error on ${name}: $(echo "$resp" | jq -c 'select(.type=="error")')" >&2
    return 1
  fi
}

fs_write() {
  local name="$1" remote="$2" local="$3" query
  query="$(jq -rn --arg p "$remote" '"path=" + ($p | @uri) + "&mkdirParents=true"')"
  curl -fsS -X PUT "${API}/sprites/${name}/fs/write?${query}" "${HEADERS[@]}" \
    -H 'Content-Type: application/octet-stream' \
    --data-binary "@${local}" >/dev/null
}

echo "==> 1/5 Build Vite + React + Tailwind v4 UI"
npm --prefix "${ROOT}/control/ui" run build

echo "==> 2/5 Push control plane, static UI, and demo fixtures to ${CONTROL}"
sprite_exec "${CONTROL}" "sudo mkdir -p /opt/bulkhead /data && sudo chown -R \$(id -un):\$(id -gn) /opt/bulkhead /data"
while IFS= read -r -d '' file; do
  rel="${file#${ROOT}/}"
  fs_write "${CONTROL}" "/opt/bulkhead/${rel}" "${file}"
done < <(find \
  "${ROOT}/control/app" \
  "${ROOT}/control/ui/dist" \
  "${ROOT}/fixtures/out" \
  "${ROOT}/docs" \
  -type f -print0)

fs_write "${CONTROL}" "/opt/bulkhead/control/pyproject.toml" "${ROOT}/control/pyproject.toml"

echo "==> 3/5 Install control dependencies"
sprite_exec "${CONTROL}" \
  "python3 -m pip install --break-system-packages -q fastapi uvicorn httpx aiosqlite python-multipart sse-starlette pydantic-settings" 300000

echo "==> 4/5 Write least-privilege environment (chmod 600)"
CHAMBER_TOKEN="${SPRITES_CHAMBER_TOKEN:-$(cat "${ROOT}/infra/secrets/chamber_token" 2>/dev/null || true)}"
: "${CHAMBER_TOKEN:?Set SPRITES_CHAMBER_TOKEN or run infra/setup_sprites.sh first}"
ENV_BODY="$(cat <<EOF
BULKHEAD_MODE=sprites
SPRITES_API_BASE=${SPRITES_API_BASE:-https://api.sprites.dev/v1}
SPRITES_API_VERSION=${VERSION}
SPRITES_CHAMBER_TOKEN=${CHAMBER_TOKEN}
SPRITES_GATEWAY_BASE=http://sprite.internal/v1/gateway
CHAMBER_SPRITE_NAME=${CHAMBER_SPRITE_NAME:-bulkhead-chamber}
GOLDEN_CHECKPOINT_ID=${GOLDEN_CHECKPOINT_ID:-v1}
BOX_CONNECTION_ID=${BOX_CONNECTION_ID:-}
BOX_INBOX_FOLDER_ID=${BOX_INBOX_FOLDER_ID:-0}
BOX_VERIFIED_FOLDER_ID=${BOX_VERIFIED_FOLDER_ID:-0}
OPENROUTER_CONNECTION_ID=${OPENROUTER_CONNECTION_ID:-}
LLM_MODEL=${LLM_MODEL:-openai/gpt-4o-mini}
DB_PATH=/data/bulkhead.db
DETONATION_TIMEOUT_MS=15000
MAX_UPLOAD_BYTES=26214400
EOF
)"
ENV_FILE="$(mktemp)"
chmod 600 "${ENV_FILE}"
printf '%s\n' "${ENV_BODY}" > "${ENV_FILE}"
fs_write "${CONTROL}" "/opt/bulkhead/.env" "${ENV_FILE}"
sprite_exec "${CONTROL}" "sudo chown \$(id -un):\$(id -gn) /opt/bulkhead/.env && chmod 600 /opt/bulkhead/.env"
rm -f "${ENV_FILE}"

echo "==> 5/5 Register supervised HTTP service on :8080 with process + public URL"
curl -fsS -X PUT "${API}/sprites/${CONTROL}/services/http" "${HEADERS[@]}" \
  -H 'Content-Type: application/json' \
  -d '{
    "desired_state": "running",
    "restart": "always",
    "endpoint": {"port": 8080, "protocol": "http"},
    "process": {
      "cwd": "/opt/bulkhead",
      "shell": "python3 -m uvicorn control.app.main:app --host 0.0.0.0 --port 8080"
    }
  }' >/dev/null
curl -fsS -X PUT "${API}/sprites/${CONTROL}" "${HEADERS[@]}" \
  -H 'Content-Type: application/json' -d '{"url_settings":{"auth":"public"}}' >/dev/null

echo "Done. Control public URL:"
curl -fsS "${HEADERS[@]}" "${API}/sprites/${CONTROL}" | jq -r '.url // "check dashboard"'
