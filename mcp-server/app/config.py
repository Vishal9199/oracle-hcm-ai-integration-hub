"""Configuration for the official MCP Server (FastMCP).

Supports DUAL orchestration routing:
- ORCHESTRATION_MODE=local -> Calls local integration-service (:8002)
- ORCHESTRATION_MODE=oic   -> Calls live Oracle Integration Cloud REST Triggers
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

    mcp_server_port: int = 8003
    mcp_transport: Literal["streamable-http", "stdio"] = "streamable-http"
    orchestration_mode: Literal["local", "oic"] = "local"

    # Local integration-service URL (ORCHESTRATION_MODE=local)
    integration_service_base_url: str = "http://127.0.0.1:8002"
    mcp_default_caller_token: str = ""

    # Live Oracle Integration Cloud URLs (ORCHESTRATION_MODE=oic)
    oic_base_url: str = ""
    oic_trigger_employee_profile: str = "/ic/api/integration/v1/flows/rest/EMP_PROFILE_ORCH/1.0/employee-profile"
    oic_trigger_employee_assignment: str = "/ic/api/integration/v1/flows/rest/EMP_ASSIGNMENT_ORCH/1.0/employee-assignment"
    oic_trigger_employee_leave: str = "/ic/api/integration/v1/flows/rest/EMP_LEAVE_ORCH/1.0/employee-leave"
    oic_trigger_leave_request: str = "/ic/api/integration/v1/flows/rest/LEAVE_REQUEST_ORCH/1.0/leave-request"
    oic_trigger_employee_goals: str = "/ic/api/integration/v1/flows/rest/EMP_GOALS_ORCH/1.0/employee-goals"
    oic_trigger_employee_learning: str = "/ic/api/integration/v1/flows/rest/EMP_LEARNING_ORCH/1.0/employee-learning"
    oic_trigger_employee_documents: str = "/ic/api/integration/v1/flows/rest/EMP_DOCUMENTS_ORCH/1.0/employee-documents"
    oic_trigger_withdraw_absence: str = "/ic/api/integration/v1/flows/rest/WITHDRAW_ABSENCE_ORCH/1.0/absences/{absence_id}/withdraw"

    oic_auth_mode: Literal["oauth_client_credentials", "basic"] = "oauth_client_credentials"
    oic_oauth_token_url: str = ""
    oic_oauth_client_id: str = ""
    oic_oauth_client_secret: str = ""
    oic_oauth_scope: str = ""
    oic_basic_username: str = ""
    oic_basic_password: str = ""

    http_timeout_seconds: float = 15.0
    log_level: str = "INFO"

    def resolve_endpoint(self, operation: str, path_params: dict[str, str] | None = None) -> str:
        if self.orchestration_mode == "oic":
            mapping = {
                "employee_profile": self.oic_trigger_employee_profile,
                "employee_assignment": self.oic_trigger_employee_assignment,
                "employee_leave": self.oic_trigger_employee_leave,
                "leave_request": self.oic_trigger_leave_request,
                "withdraw_absence": self.oic_trigger_withdraw_absence,
                "employee_goals": self.oic_trigger_employee_goals,
                "employee_learning": self.oic_trigger_employee_learning,
                "employee_documents": self.oic_trigger_employee_documents,
            }
            path = mapping[operation]
            return f"{self.oic_base_url.rstrip('/')}{path.format(**(path_params or {}))}"

        local_mapping = {
            "employee_profile": "/integrations/employee-profile",
            "employee_assignment": "/integrations/employee-assignment",
            "employee_leave": "/integrations/employee-leave",
            "leave_request": "/integrations/leave-request",
            "withdraw_absence": "/integrations/absences/{absence_id}/withdraw",
            "employee_goals": "/integrations/employee-goals",
            "employee_learning": "/integrations/employee-learning",
            "employee_documents": "/integrations/employee-documents",
        }
        path = local_mapping[operation]
        return f"{self.integration_service_base_url.rstrip('/')}{path.format(**(path_params or {}))}"


settings = Settings()
