"""Configuration for the offline Mock Oracle Fusion HCM REST API.

NOTE: This service is strictly for offline development, SIT simulation, and
automated testing when HCM_MODE=mock. It is NOT Oracle Fusion Cloud HCM.
"""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_ENV_FILE), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mock_hcm_port: int = 8001
    mock_hcm_db_path: str = "./mock-hcm-api/data/hcm_mock.db"
    oracle_hcm_rest_version: str = "11.13.18.05"

    # Mock OAuth 2.0 / JWT settings (NEVER use defaults in production)
    app_jwt_secret: str = "dev-local-only-change-me-32-chars-minimum"
    app_jwt_issuer: str = "oracle-hcm-ai-integration-hub"
    app_jwt_audience: str = "hcm-integration-api"
    app_jwt_ttl_seconds: int = 3600

    mock_oauth_client_id: str = "demo-integration-client"
    mock_oauth_client_secret: str = "demo-local-only-secret"

    # Fault injection defaults
    mock_timeout_sleep_seconds: float = 2.0
    log_level: str = "INFO"

    @property
    def db_file(self) -> Path:
        path = Path(self.mock_hcm_db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def api_prefix(self) -> str:
        return f"/hcmRestApi/resources/{self.oracle_hcm_rest_version}"


settings = Settings()
