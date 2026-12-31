"""Normalized error model and FastAPI exception handlers for Mock HCM API."""

from typing import Any
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ErrorDetail(BaseModel):
    errorCode: str
    message: str
    httpStatus: int
    correlationId: str
    retryable: bool
    source: str = "mock-hcm-api"
    details: dict[str, Any] | None = None


class HCMMockError(Exception):
    def __init__(
        self,
        error_code: str,
        message: str,
        http_status: int,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.http_status = http_status
        self.retryable = retryable
        self.details = details


def get_correlation_id(request: Request) -> str:
    return getattr(request.state, "correlation_id", "unknown")


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(HCMMockError)
    async def handle_hcm_error(request: Request, exc: HCMMockError) -> JSONResponse:
        corr_id = get_correlation_id(request)
        payload = ErrorDetail(
            errorCode=exc.error_code,
            message=exc.message,
            httpStatus=exc.http_status,
            correlationId=corr_id,
            retryable=exc.retryable,
            details=exc.details,
        )
        return JSONResponse(
            status_code=exc.http_status,
            content=payload.model_dump(exclude_none=True),
            headers={"X-Correlation-Id": corr_id},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        corr_id = get_correlation_id(request)
        payload = ErrorDetail(
            errorCode="HCM-VALIDATION-001",
            message="Request payload or query parameter failed validation",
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
