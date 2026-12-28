<img src="assets/icon.svg" width="64" height="64" alt="Bulkhead Blast Aperture">

# BULKHEAD

**Detonate untrusted files. Rewind the machine.**

An autonomous zero-trust detonation agent for PDFs, ZIP archives, and Python/Shell scripts, built on **Fly.io Sprites 2** and **Sprites Connectors** for Fly.io Hack-mas 2026 (Grand Prize + Box Partner Prize).

- **Live app:** https://bulkhead-control-camyq.sprites.app
- **Source:** https://github.com/Deji-Techh/bulkhead
- **Box folders:** `/Bulkhead-Inbox` (untrusted intake) → `/Bulkhead-Verified` (Forensic Dossiers)

## What it does

1. `bulkhead-control` (public `:8080`) pulls files from Box `/Bulkhead-Inbox` via the credential-free **Box Connector**, or accepts an upload / one of 3 safe adversarial demo fixtures.
2. It transfers the artifact to `bulkhead-chamber` — a private Firecracker microVM with **zero secrets**, a **deny-all outbound egress policy**, and golden checkpoint `v1`.
3. Static PDF/ZIP forensics, prompt-injection canaries, and isolated behavioral execution emit live JSONL telemetry over SSE.
4. Deterministic Python rules compute `CLEAN` / `SUSPICIOUS` / `HOSTILE` and `risk_score` (0–100). Managed **OpenRouter** can only draft the dossier summary — it can never override the verdict. On the free tier, rate limits may cause the dossier to use the deterministic Markdown fallback instead.
5. Control exports Fly's real **Egress Audit**, computes the dirty filesystem diff, and calls `POST /restore v1` (~1.5–3.5s), proving `T-0 hash === T+2 hash` (`0 BYTES PERSISTED`). The Markdown Forensic Dossier is uploaded to Box `/Bulkhead-Verified` with an `OPEN IN BOX` link (skipped if the Box gateway is temporarily unreachable; verdicts are unaffected).

Only `bulkhead-control` holds a token, and it is pinned solely to `bulkhead-chamber`; no Box or LLM keys exist on disk or in env vars.

## Try it

Open https://bulkhead-control-camyq.sprites.app and click **TOUR** (or `T`) for a 7-step walkthrough of every panel. Then click **RUN DEMO PAYLOAD** (`Trojan Invoice PDF`, `Poisoned Repo ZIP`, `Clean Receipt PDF`), drag in your own file, or click **SYNC BOX**. Scrub `T-0 / T+1 / T+2` to see the rollback proof. Ceramic / Graphite themes toggle in the top bar.

## Verified

- `pytest -q control/tests/` → 3/3 pass
- Live `poisoned_repo.zip` → `HOSTILE 100/100`, `T-0 === T+2`, real `policy_denied` Egress Audit for `c2.evil-demo.invalid`, dossier uploaded to Box
- Live `clean_q4_receipt.pdf` → `CLEAN 0/100`, `0 BYTES PERSISTED`
- UI checked at 1280×720 (zero scroll, both themes, 7-step tour) and 390×844 (mobile tabs)

## Run locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r chamber/requirements.txt
.venv/bin/pip install fastapi uvicorn httpx aiosqlite python-multipart sse-starlette pydantic-settings pytest
.venv/bin/python fixtures/build_fixtures.py
npm --prefix control/ui install && npm --prefix control/ui run build
.venv/bin/uvicorn control.app.main:app --host 127.0.0.1 --port 8080
```

`BULKHEAD_MODE=local` (default) simulates the chamber with no Fly account needed.

## Deploy to Sprites 2

Ground-truth API spec: `docs/sprites-2-openapi.json` (version `2026-12-01`).

```bash
export FLY_API_TOKEN=fm2_...          # Sprites 2 root token
bash infra/setup_sprites.sh           # both Sprites, deny-all policy, checkpoint v1, scoped token, OpenRouter
# Connect Box in Fly dashboard: https://fly.io/dashboard/deji-tech/sprites/connectors/new?type=box&sprite=bulkhead-control
export BOX_INBOX_FOLDER_ID=... BOX_VERIFIED_FOLDER_ID=...
bash infra/deploy_control.sh          # builds UI, pushes control plane, registers :8080 service
```

See [plan.md](plan.md) for the original engineering handover and verification gates.
