"""Box Connector client via the Sprites 2 internal Connector Gateway.

Zero Box credentials on disk or in env; the gateway injects auth.
Upload path uses `/upload/files/content` (not `/2.0/files/content`).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from .config import Settings, settings

REPO_ROOT = Path(__file__).resolve().parents[2]


class BoxClient:
    def __init__(self, cfg: Settings = settings) -> None:
        self.cfg = cfg
        self.gateway = cfg.sprites_gateway_base.rstrip("/")
        self._client = httpx.AsyncClient(timeout=20.0)
        self._connections: dict[str, str] = {}

    async def close(self) -> None:
        await self._client.aclose()

    async def discover(self) -> dict[str, str]:
        """Discover connector IDs from `GET /v1/gateway/list`, with env fallbacks."""
        found: dict[str, str] = {}
        try:
            resp = await self._client.get(f"{self.gateway}/list")
            if resp.status_code == 200:
                payload = resp.json()
                items: list[Any] = []
                if isinstance(payload, dict):
                    for key in ("connections", "connectors", "gateway", "data", "items"):
                        if isinstance(payload.get(key), list):
                            items.extend(payload[key])
                    if isinstance(payload.get("providers"), dict):
                        for provider, entries in payload["providers"].items():
                            for entry in entries if isinstance(entries, list) else [entries]:
                                if isinstance(entry, dict):
                                    found[str(entry.get("provider", provider)).lower()] = str(entry["id"])
                elif isinstance(payload, list):
                    items = payload
                for item in items:
                    if isinstance(item, dict) and item.get("id"):
                        provider = str(item.get("provider", "")).lower()
                        if provider:
                            found[provider] = str(item["id"])
        except Exception:
            pass

        if self.cfg.box_connection_id:
            found["box"] = self.cfg.box_connection_id
        if self.cfg.openrouter_connection_id:
            found["openrouter"] = self.cfg.openrouter_connection_id
        self._connections = found
        return found

    async def connection_id(self, provider: str) -> str | None:
        if not self._connections:
            await self.discover()
        return self._connections.get(provider.lower())

    def _box_base(self, conn_id: str) -> str:
        return f"{self.gateway}/box/{conn_id}"

    async def list_inbox_files(self) -> list[dict[str, Any]]:
        conn = await self.connection_id("box")
        if not conn:
            return []
        url = f"{self._box_base(conn)}/2.0/folders/{self.cfg.box_inbox_folder_id}/items"
        resp = await self._client.get(
            url, params={"fields": "id,name,size,sha1,created_at", "limit": 200}
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"box_list_http_{resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        return [
            entry for entry in data.get("entries", [])
            if entry.get("type") == "file" and not entry.get("name", "").startswith(".")
        ]

    async def download_file(self, file_id: str) -> bytes:
        conn = await self.connection_id("box")
        if not conn:
            raise RuntimeError("box_connector_unavailable")
        resp = await self._client.get(f"{self._box_base(conn)}/2.0/files/{file_id}/content")
        if resp.status_code >= 400:
            raise RuntimeError(f"box_download_http_{resp.status_code}: {resp.text[:300]}")
        return resp.content

    async def upload_dossier(self, filename: str, markdown: str) -> str | None:
        conn = await self.connection_id("box")
        if not conn:
            return None
        safe = Path(filename).name + ".bulkhead-dossier.md"
        attributes = json.dumps({
            "name": safe,
            "parent": {"id": self.cfg.box_verified_folder_id},
        })
        files = {
            "attributes": (None, attributes, "application/json"),
            "file": (safe, markdown.encode("utf-8"), "text/markdown"),
        }
        base = self._box_base(conn)
        resp = await self._client.post(f"{base}/upload/files/content", files=files)
        if resp.status_code == 409:
            # Box returns item_name_in_use for repeat detonations of the same
            # artifact; update the existing dossier version instead of failing.
            try:
                body = resp.json()
                conflict = (body.get("context_info") or {}).get("conflicts") or {}
                file_id = str(conflict.get("id") or "")
                if body.get("code") == "item_name_in_use" and file_id:
                    update = await self._client.post(
                        f"{base}/upload/files/{file_id}/content",
                        files={
                            "attributes": (None, json.dumps({"name": safe}), "application/json"),
                            "file": (safe, markdown.encode("utf-8"), "text/markdown"),
                        },
                    )
                    if update.status_code < 400:
                        return f"https://app.box.com/file/{file_id}"
                    raise RuntimeError(
                        f"box_upload_http_{update.status_code}: {update.text[:300]}"
                    )
            except RuntimeError:
                raise
            except Exception:
                pass
        if resp.status_code >= 400:
            raise RuntimeError(f"box_upload_http_{resp.status_code}: {resp.text[:300]}")
        try:
            entries = resp.json().get("entries", [])
            if entries and entries[0].get("id"):
                return f"https://app.box.com/file/{entries[0]['id']}"
        except Exception:
            pass
        return None


class LocalBoxClient(BoxClient):
    """Offline stand-in: persists dossiers locally, no connector calls."""

    async def discover(self) -> dict[str, str]:
        self._connections = {}
        return self._connections

    async def list_inbox_files(self) -> list[dict[str, Any]]:
        return []

    async def download_file(self, file_id: str) -> bytes:
        raise RuntimeError("box_connector_unavailable_in_local_mode")

    async def upload_dossier(self, filename: str, markdown: str) -> str | None:
        dest = REPO_ROOT / "data" / "dossiers"
        dest.mkdir(parents=True, exist_ok=True)
        (dest / f"{Path(filename).name}.bulkhead-dossier.md").write_text(markdown, encoding="utf-8")
        return None


def build_box_client(cfg: Settings = settings) -> BoxClient:
    return BoxClient(cfg) if cfg.is_sprites else LocalBoxClient(cfg)
