"""Configuration for the Enterprise Integration Service (OIC-style Orchestration).

Supports switching cleanly between:
- HCM_MODE=oracle -> Real Oracle Fusion Cloud HCM REST API
- HCM_MODE=mock   -> Offline Mock Oracle HCM API (dev/SIT only)
"""

from pathlib import Path
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_ENV_FILE), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    integration_service_port: int = 8002
    hcm_mode: Literal["oracle", "mock"] = "mock"

    # Real Oracle Fusion Cloud HCM settings (HCM_MODE=oracle)
    oracle_hcm_base_url: str = "https://YOUR-POD-HOSTNAME.fa.YOUR-REGION.oraclecloud.com"
    oracle_hcm_rest_version: str = "11.13.18.05"
    oracle_hcm_rest_framework_version: str = "4"
    oracle_auth_mode: Literal["oauth_client_credentials", "oauth_jwt_assertion", "basic"] = "oauth_client_credentials"

    oracle_oauth_token_url: str = ""
    oracle_oauth_client_id: str = ""
    oracle_oauth_client_secret: str = ""
    oracle_oauth_scope: str = ""

    # RS256 JWT User Assertion settings (recommended for Oracle Fusion IAM/IDCS)
    oracle_oauth_jwt_subject: str = ""
    oracle_oauth_jwt_key_id: str = ""
    oracle_oauth_private_key_path: str = ""

    # Basic auth (initial non-prod connectivity testing only)
    oracle_basic_username: str = ""
    oracle_basic_password: str = ""

    # Offline Mock HCM settings (HCM_MODE=mock)
    mock_hcm_base_url: str = "http://127.0.0.1:8001"
    mock_oauth_client_id: str = "demo-integration-client"
    mock_oauth_client_secret: str = "demo-local-only-secret"

    # Inbound caller JWT validation (Boundary 1 -> Boundary 2)
    app_jwt_secret: str = "dev-local-only-change-me-32-chars-minimum"
    app_jwt_issuer: str = "oracle-hcm-ai-integration-hub"
    app_jwt_audience: str = "hcm-integration-api"

    # Resilience / Retry / Circuit Breaker / Observability
    environment: Literal["dev", "staging", "prod"] = "dev"
    http_timeout_seconds: float = 10.0
    retry_max_attempts: int = 3
    retry_base_delay_seconds: float = 0.2
    retry_max_delay_seconds: float = 2.0
    circuit_breaker_threshold: int = 5
    circuit_breaker_cooldown_seconds: float = 30.0
    customer_profile_path: str = ""
    log_level: str = "INFO"

    def validate_production_safety(self) -> None:
        if self.environment == "prod" and "CHANGE_ME" in self.app_jwt_secret.upper():
            raise RuntimeError("APP_JWT_SECRET must be set to a strong secret in prod environment")
        if self.environment == "prod" and self.app_jwt_secret == "dev-local-only-change-me-32-chars-minimum":
            raise RuntimeError("Refusing to start in prod with default dev APP_JWT_SECRET")

    @property
    def active_hcm_root(self) -> str:
        base = self.oracle_hcm_base_url if self.hcm_mode == "oracle" else self.mock_hcm_base_url
        return f"{base.rstrip('/')}/hcmRestApi/resources/{self.oracle_hcm_rest_version}"

    @property
    def active_token_url(self) -> str:
        if self.hcm_mode == "oracle":
            return self.oracle_oauth_token_url
        return f"{self.mock_hcm_base_url.rstrip('/')}/oauth/token"


settings = Settings()
