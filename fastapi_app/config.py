"""FastAPI application configuration using Pydantic settings."""
from pathlib import Path

from pydantic_settings import BaseSettings

from regions import ALL_OPERATORS, EVERY_NETWORK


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

    # Gauteng region (Rea Vaya, A Re Yeng). Off until its data is loaded and
    # checked: while off, every request is Cape Town and the switch is hidden.
    gauteng_enabled: bool = False

    # Database
    db_path: str = str(Path(__file__).parent.parent / "data" / "myciti.duckdb")

    # Cache settings
    cache_ttl: int = 300  # 5 minutes default TTL
    connection_pool_size: int = 5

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
# Which operators each value may see within a region lives in regions.py.
OPERATORS = ALL_OPERATORS
OPERATOR_FILTERS = (EVERY_NETWORK,) + OPERATORS
