from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    database_url: str = "postgresql://postgres:postgres@localhost:5432/mintkitchen"
    jwt_secret_key: str = "spo-products-super-secret-key-change-in-production-2026"
    access_token_expire_minutes: int = 1440  # 24 hours

    # --- RecipeAPI.io integration (https://recipeapi.io/api/v1) ---
    # Free plan: 500 requests/month, max per_page=10, 10 req/sec.
    recipeapi_key: str = ""
    recipeapi_base_url: str = "https://recipeapi.io/api/v1"
    recipeapi_timeout: float = 5.0

    model_config = SettingsConfigDict(
        env_file=(
            BASE_DIR / ".env",
            BASE_DIR.parent / ".env",
            ".env",
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
