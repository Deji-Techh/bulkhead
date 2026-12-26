#!/usr/bin/env bash
# Provision the two-Sprite Bulkhead airlock on Fly.io Sprites 2.
# Every REST call includes Sprites-Api-Version: 2026-12-01 (OpenAPI ground truth:
# docs/sprites-2-openapi.json). Requires FLY_API_TOKEN=fm2_... with org_admin.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API="${SPRITES_API_BASE:-https://api.sprites.dev/v1}"
VERSION="${SPRITES_API_VERSION:-2026-12-01}"
CONTROL="${CONTROL_SPRITE_NAME:-bulkhead-control}"
CHAMBER="${CHAMBER_SPRITE_NAME:-bulkhead-chamber}"
CHECKPOINT="${GOLDEN_CHECKPOINT_ID:-v1}"

: "${FLY_API_TOKEN:?Set FLY_API_TOKEN to a Sprites 2 fm2_ root token}"
command -v jq >/dev/null || { echo "jq required"; exit 1; }

# Sprites 2 OpenAPI accepts both `Bearer fm2_...` and `FlyV1 fm2_...`.
if [[ "${FLY_API_TOKEN}" == FlyV1\ * ]]; then
  AUTH_HEADER=("Authorization: ${FLY_API_TOKEN}")
else
  AUTH_HEADER=("Authorization: Bearer ${FLY_API_TOKEN}")
fi
HEADERS=(-H "${AUTH_HEADER[0]}" -H "Sprites-Api-Version: ${VERSION}")

api() {
  curl -fsS "${HEADERS[@]}" "$@"
}

create_sprite() {
  local name="$1"
  local status
  status="$(curl -sS -o /tmp/opencode/bulkhead-create-${name}.json -w '%{http_code}' \
    -X POST "${API}/sprites" "${HEADERS[@]}" -H 'Content-Type: application/json' \
    -d "$(jq -n --arg n "$name" '{name: $n, config: {ephemeral_disk: false}}')")"
  if [[ "$status" == "409" ]]; then
    echo "Sprite ${name} already exists"
  elif [[ "$status" == "201" ]]; then
    echo "Created Sprite ${name}"
  else
    echo "Create failed (${status}): $(cat /tmp/opencode/bulkhead-create-${name}.json)"
    exit 1
  fi
}

sprite_exec() {
  local name="$1" command="$2" timeout="${3:-120000}"
  local resp
  resp="$(api -X POST "${API}/sprites/${name}/exec" \
    -H 'Content-Type: application/json' \
    -d "$(jq -n --arg c "$command" --argjson t "$timeout" '{command: $c, timeout_ms: $t}')")"
  echo "$resp" | jq -r 'select(.type=="stdout" or .type=="stderr") | .data // empty'
  if echo "$resp" | jq -s -e 'any(.[]; .type == "error")' >/dev/null; then
    echo "exec error on ${name}: $(echo "$resp" | jq -c 'select(.type=="error")')" >&2
    return 1
  fi
}

fs_write() {
  local name="$1" remote="$2" local="$3"
  local query
  query="$(jq -rn --arg p "$remote" '"path=" + ($p | @uri) + "&mkdirParents=true"')"
  curl -fsS -X PUT "${API}/sprites/${name}/fs/write?${query}" "${HEADERS[@]}" \
    -H 'Content-Type: application/octet-stream' \
    --data-binary "@${local}" >/dev/null
}

echo "==> 1/7 Provision Sprites (Virginia/iad default base image)"
create_sprite "${CHAMBER}"
create_sprite "${CONTROL}"

echo "==> 2/7 Install zero-secret chamber engine into ${CHAMBER}:/opt/bulkhead"
sprite_exec "${CHAMBER}" "sudo mkdir -p /opt/bulkhead && sudo chown -R \$(id -un):\$(id -gn) /opt/bulkhead"
for file in detonate.py fs_snapshot.py static_pdf.py static_zip.py requirements.txt; do
  fs_write "${CHAMBER}" "/opt/bulkhead/${file}" "${ROOT}/chamber/${file}"
done
sprite_exec "${CHAMBER}" \
  "python3 -m pip install --break-system-packages -q pymupdf python-magic" 300000

echo "==> 3/7 Apply deny-all egress policy BEFORE golden checkpoint"
api -X POST "${API}/sprites/${CHAMBER}/policy/network" \
  -H 'Content-Type: application/json' \
  -d '{"rules":[{"domain":"*","action":"deny"}]}' >/dev/null

# The chamber detonator runs as the default Sprite user and creates home/tmp
# under /tmp/quarantine; native fs/write creates /tmp/quarantine as root.
sprite_exec "${CHAMBER}" \
  "sudo mkdir -p /tmp/quarantine && sudo chown -R \$(id -un):\$(id -gn) /tmp/quarantine"

echo "==> 4/7 Create golden checkpoint ${CHECKPOINT} (sealed, deny-all, zero secrets)"
api -X POST "${API}/sprites/${CHAMBER}/checkpoint" \
  -H 'Content-Type: application/json' \
  -d "$(jq -n --arg id "$CHECKPOINT" '{id: $id, comment: "Bulkhead golden sealed chamber"}')" \
  | jq -r 'select(.type=="error") | .error' >&2 || true

echo "==> 5/7 Mint least-privilege sprite-pinned root token for ${CHAMBER}"
# Verified platform rule: POST /restore requires org-level root authority; a
# ttl+narrowed child token pinned with `sprites` gets 403 on restore. A root
# token with `sprite` is bound to this one Sprite only (no org-wide access).
TOKEN_JSON="$(api -X POST "${API}/tokens" -H 'Content-Type: application/json' \
  -d "$(jq -n --arg name "$CHAMBER" '{
      description: "bulkhead-control chamber-only token",
      sprite: $name
    }')")"
mkdir -p "${ROOT}/infra/secrets"
umask 077
echo "$TOKEN_JSON" | jq -r '.token' > "${ROOT}/infra/secrets/chamber_token"
echo "Wrote ${ROOT}/infra/secrets/chamber_token (chmod 600). Set SPRITES_CHAMBER_TOKEN on ${CONTROL}."

echo "==> 6/7 Provision Managed OpenRouter connector (no BYOK)"
if api -X POST "${API}/oauth/connections/provision" \
    -H 'Content-Type: application/json' \
    -d '{"provider":"openrouter"}' > "${ROOT}/infra/secrets/openrouter.json"; then
  echo "OpenRouter connection: $(jq -r '.connection.id // "unknown"' "${ROOT}/infra/secrets/openrouter.json")"
else
  echo "OpenRouter already provisioned or unavailable; discover via GET /v1/gateway/list"
fi

echo "==> 7/7 Connect Box via Fly dashboard (OAuth), then run infra/deploy_control.sh"
echo "    Box inbox: /Bulkhead-Inbox | verified dossiers: /Bulkhead-Verified"
echo "    Set BOX_CONNECTION_ID / OPENROUTER_CONNECTION_ID on ${CONTROL} or leave blank for auto-discovery."
