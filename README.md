<img src="assets/icon.svg" width="64" height="64" alt="Bulkhead Blast Aperture">

# BULKHEAD

**Detonate untrusted files. Rewind the machine.**

A zero-trust detonation airlock for PDFs, ZIP archives, and Python/Shell scripts built natively on **Fly.io Sprites 2** and **Sprites Connectors**. Built for Fly.io Hack-mas 2026 (Grand Prize + Box Partner Prize).

## Architecture — Five Non-Negotiable Pillars

1. **Two-Sprite Hardware Isolation:** `bulkhead-control` (public `:8080`) orchestrates `bulkhead-chamber` (private, deny-all egress) inside Firecracker microVM isolation.
2. **Credential-Free Connectors:** Zero API keys on the chamber. Box and Managed OpenRouter calls route through Fly's internal Connector Gateway (`http://sprite.internal/v1/gateway/...`).
3. **Least-Privilege Sprite-Pinned Token:** Control holds a token minted by `POST /v1/tokens` with `{"sprite": "bulkhead-chamber"}` — bound to that single Sprite (needed for `POST /restore`, which Sprites 2 restricts to org-level tokens), with no org-wide access and no access to `bulkhead-control`.
4. **Let Code Decide, Let the Model Explain:** Verdict (`CLEAN` / `SUSPICIOUS` / `HOSTILE`) and `risk_score` (0–100) are 100% deterministic Python rules. The LLM only formats the Forensic Dossier and can never downgrade a verdict.
5. **Sub-Second Rewind + Egress Proof:** After each detonation, control exports Fly's Egress Audit API, computes the dirty filesystem diff, and calls `POST /restore` to return to golden checkpoint `v1` — proving `T-0 hash === T+2 hash` (`0 bytes persisted`).

## Single-Screen Blast Chamber UI

- Ceramic / Graphite industrial instrument themes (toggle in top bar), sharp 1px seams, tabular-nums telemetry.
- Built-in **SYSTEM TOUR** (`TOUR` button or `T`): a 7-step spotlight walkthrough that explains each panel, the two-Sprite isolation boundary, the deterministic verdict engine, Box/OpenRouter connector roles, and the `T-0 === T+2` rewind proof. Auto-opens once on first visit and can be replayed anytime.
- 5-stage pipeline rail (`INTAKE → SNAPSHOT → DETONATE → AUDIT → REWIND`) with real millisecond timings.
- Live SSE terminal stream, 3-position Time-Travel Scrubber (`T-0 BASELINE | T+1 DIRTY | T+2 POST-ROLLBACK`), Verdict + Zero-Trust Connector Proof + Forensic Dossier / Disk Diff.
- 3 safe adversarial demo fixtures: `trojan_invoice.pdf`, `poisoned_repo.zip`, `clean_q4_receipt.pdf` (RFC 2606 `.invalid` domains only).

## Local Quickstart (No Fly.io account needed)

```bash
python3 -m venv .venv && .venv/bin/pip install -r chamber/requirements.txt
.venv/bin/pip install fastapi uvicorn httpx aiosqlite python-multipart sse-starlette pydantic-settings pytest
.venv/bin/python fixtures/build_fixtures.py
npm --prefix control/ui install && npm --prefix control/ui run build
.venv/bin/uvicorn control.app.main:app --host 127.0.0.1 --port 8080
# Open http://127.0.0.1:8080  (BULKHEAD_MODE=local by default)
.venv/bin/pytest -q control/tests/
```

## 3-Step Fly.io Sprites 2 Deployment

Ground truth OpenAPI spec (v2, `2026-12-01`) is saved in `docs/sprites-2-openapi.json`.

```bash
# 0. Verify live spec
curl -sS "https://api.sprites.dev/openapi.json?version=2026-12-01" -o docs/sprites-2-openapi.json

# 1. Provision both Sprites, deny-all egress, golden checkpoint v1, scoped child token, Managed OpenRouter
export FLY_API_TOKEN=fm2_...
bash infra/setup_sprites.sh

# 2. Connect Box via Fly dashboard OAuth (Box does not support provisioned keys),
#    then deploy control
bash infra/deploy_control.sh
```

**Box + OpenRouter:** Box requires OAuth in the Fly dashboard (`Sprites → Connectors → Box`); create `/Bulkhead-Inbox` and `/Bulkhead-Verified` folders and set `BOX_INBOX_FOLDER_ID` / `BOX_VERIFIED_FOLDER_ID`. Managed OpenRouter is provisioned via `POST /v1/oauth/connections/provision {"provider":"openrouter"}` and defaults to `LLM_MODEL=openrouter/free` (free-tier routing, no credits required). Adding prepaid credits in the connector dashboard unlocks paid models by changing `LLM_MODEL`; if the LLM is unavailable, the deterministic Markdown dossier fallback still works and verdicts are unaffected.

**Verified platform notes:** `POST /restore` requires an org-level token caveated with `sprite: bulkhead-chamber` (a `ttl`-narrowed child token gets `403`); egress audit records land with up to ~1 minute of lag, so the control plane polls briefly after rewind to attach real `policy_denied` proof.

## Verified Platform Rules

- Every `https://api.sprites.dev/v1/...` call sends `Sprites-Api-Version: 2026-12-01`.
- `exec`, `restore`, and `policy/network/audit` stream NDJSON — parsed line-by-line.
- Binary artifact transfer uses `PUT /fs/write` with `Content-Type: application/octet-stream` (base64-chunked over `/exec` above the 16 MiB cap; uploads capped at 25 MB).
- Deny-all network policy is applied **before** golden checkpoint `v1` (first policy rule cold-restarts the Sprite).
- Single-flight `asyncio.Lock` + 5s per-IP cooldown respect the 30/min restore rate limit.

See [plan.md](plan.md) for the full engineering handover and verification gates.
