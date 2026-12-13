"""FastAPI application configuration using Pydantic settings."""
from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    # API Keys
    esp_api_key: str = ""  # EskomSePush API key

    # Application settings
    log_level: str = "INFO"
    reload: bool = False
    enable_docs: bool = False  # /docs, /redoc, /openapi.json (local dev only)
    # "Report a wrong time" link in the footer; hidden until this is set.
    feedback_email: str = ""

    # Host allowlist (see fastapi_app/security.py).
    # Comma-separated Host names the app answers. Empty = any host, except on
    # Render (RENDER is set there), where it defaults to the public domain.
    allowed_hosts: str = ""

    # /.well-known/security.txt
    security_contact: str = "mailto:security@halte.co.za"

    # Database
    db_path: str = str(Path(__file__).parent.parent / "data" / "myciti.duckdb")

    # Cache settings
    cache_ttl: int = 300  # seconds a search result is reused

    # Per-IP rate limit on /search and /api/* (see fastapi_app/rate_limit.py).
    # Requests per minute; 0 turns the limit off.
    rate_limit_per_minute: int = 120

    # Timezone
    timezone: str = "Africa/Johannesburg"

    class Config:  # pylint: disable=too-few-public-methods
        """pydantic-settings options: read .env, case-insensitive names."""

        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


settings = Settings()

# Network filters accepted by search, stop boards, journeys and the API.
# "both" is the historical value for "every network" and stays for old links.
OPERATORS = ("myciti", "uct", "metrorail")
OPERATOR_FILTERS = ("both",) + OPERATORS
