from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_env: str = "development"
    app_name: str = "bookloop-backend"
    log_level: str = "INFO"

    # Database
    database_url: str

    # Anthropic
    anthropic_api_key: str
    
    # Voyage AI (embeddings)
    voyage_api_key: str = ""

    # Clerk
    clerk_jwt_issuer: str = ""
    clerk_jwks_url: str = ""

    # External APIs
    google_books_base_url: str = "https://www.googleapis.com/books/v1"
    google_books_api_key: str = ""

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()