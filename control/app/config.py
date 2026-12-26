"""Environment contract for bulkhead-control (Sprite 1)."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    bulkhead_mode: str = "local"  # "sprites" | "local"
    sprites_api_base: str = "https://api.sprites.dev/v1"
    sprites_api_version: str = "2026-12-01"
    sprites_chamber_token: str = ""
    sprites_gateway_base: str = "http://sprite.internal/v1/gateway"
    chamber_sprite_name: str = "bulkhead-chamber"
    golden_checkpoint_id: str = "v1"
    box_connection_id: str = ""
    box_inbox_folder_id: str = "0"
    box_verified_folder_id: str = "0"
    openrouter_connection_id: str = ""
    llm_model: str = "openai/gpt-4o-mini"
    db_path: str = "/data/bulkhead.db"
    detonation_timeout_ms: int = 15000
    max_upload_bytes: int = 26214400  # 25 MB (below 32 MB Connector cap)

    @property
    def is_sprites(self) -> bool:
        return self.bulkhead_mode.lower() == "sprites"

    @property
    def local_db_path(self) -> Path:
        path = Path(self.db_path)
        if self.is_sprites:
            return path
        return Path(__file__).resolve().parents[2] / "data" / "bulkhead.db"


settings = Settings()
