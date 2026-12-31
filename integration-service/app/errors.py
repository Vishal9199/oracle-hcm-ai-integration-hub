"""Enterprise error classification and normalized error response envelope."""

from typing import Any
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class NormalizedError(BaseModel):
    errorCode: str
    message: str
    httpStatus: int
    correlationId: str
    retryable: bool
    source: str = "integration-service"
    details: dict[str, Any] | None = None


class IntegrationError(Exception):
    def __init__(
        self,
        error_code: str,
        message: str,
        http_status: int,
        retryable: bool = False,
        source: str = "integration-service",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.http_status = http_status
        self.retryable = retryable
        self.source = source
        self.details = details


def classify_http_status(status_code: int) -> tuple[str, bool]:
    """Maps downstream HTTP status codes to enterprise error codes & retry policy."""
    if status_code == 400:
        return "HCM-VALIDATION-001", False
    if status_code == 401:
        return "HCM-AUTH-401", False
    if status_code == 403:
        return "HCM-AUTHZ-403", False
    if status_code == 404:
        return "HCM-NOTFOUND-404", False
    if status_code == 409:
        return "HCM-CONFLICT-409", False
    if status_code == 429:
        return "HCM-THROTTLED-429", True
    if status_code == 503:
        return "HCM-UNAVAILABLE-503", True
    if status_code >= 500:
        return "HCM-SERVER-500", False  # Investigate / controlled retry on GET only
    return f"HCM-HTTP-{status_code}", False


def parse_downstream_error_message(body_text: str, content_type: str | None) -> str:
    """Extracts human-readable errors from both Oracle Fusion HCM & mock responses."""
    import json

    if not body_text:
        return "Downstream HCM API returned an empty error response"
    if content_type and "json" in content_type.lower():
        try:
            data = json.loads(body_text)
            if isinstance(data, dict):
                # Mock / Integration normalized format
                if "message" in data and isinstance(data["message"], str):
                    return data["message"]
                # Real Oracle Fusion REST API RFC-7807 / o:errorDetails format
                if "detail" in data and isinstance(data["detail"], str):
                    return data["detail"]
                if "o:errorDetails" in data and isinstance(data["o:errorDetails"], list):
                    msgs = [
                        d.get("detail") or d.get("title", "")
                        for d in data["o:errorDetails"]
                        if isinstance(d, dict)
                    ]
                    joined = "; ".join(m for m in msgs if m)
                    if joined:
                        return joined
                if "title" in data and isinstance(data["title"], str):
                    return data["title"]
        except ValueError:
            pass
    return body_text[:400]


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(IntegrationError)
    async def handle_integration_error(
        request: Request, exc: IntegrationError
    ) -> JSONResponse:
        corr_id = getattr(request.state, "correlation_id", "unknown")
        payload = NormalizedError(
            errorCode=exc.error_code,
            message=exc.message,
            httpStatus=exc.http_status,
            correlationId=corr_id,
            retryable=exc.retryable,
            source=exc.source,
            details=exc.details,
        )
        return JSONResponse(
            status_code=exc.http_status,
            content=payload.model_dump(exclude_none=True),
            headers={"X-Correlation-Id": corr_id},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        corr_id = getattr(request.state, "correlation_id", "unknown")
        payload = NormalizedError(
            errorCode="INT-VALIDATION-001",
            message="Integration request payload failed schema validation",
            httpStatus=400,
            correlationId=corr_id,
            retryable=False,
            details={"errors": exc.errors()},
        )
        return JSONResponse(
            status_code=400,
            content=payload.model_dump(exclude_none=True),
            headers={"X-Correlation-Id": corr_id},
        )
