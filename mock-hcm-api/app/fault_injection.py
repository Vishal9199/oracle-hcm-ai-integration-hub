"""Runtime fault injection controller for testing retry, backoff, and reconciliation.

Supports modes:
- normal       : Normal operation
- timeout      : Delays response beyond integration client timeout
- 500          : Simulated internal server error (retryable or investigate)
- 503          : Simulated service unavailable (retryable)
- 429          : Simulated rate limit throttling (retryable with Retry-After)
- invalid-data : Simulated malformed / validation error (400, non-retryable)
"""

import asyncio
from dataclasses import dataclass
from typing import Literal
from fastapi import Request
from app.errors import HCMMockError

FailureMode = Literal["normal", "timeout", "500", "503", "429", "invalid-data"]
VALID_MODES: set[str] = {"normal", "timeout", "500", "503", "429", "invalid-data"}


@dataclass
class FaultState:
    mode: FailureMode = "normal"
    remaining_count: int | None = None  # None = persistent until reset
    delay_seconds: float = 12.0


class FaultInjector:
    def __init__(self) -> None:
        self._state = FaultState()

    def get_state(self) -> dict:
        return {
            "mode": self._state.mode,
            "remainingCount": self._state.remaining_count,
            "delaySeconds": self._state.delay_seconds,
        }

    def set_mode(
        self,
        mode: str,
        count: int | None = None,
        delay_seconds: float | None = None,
    ) -> dict:
        if mode not in VALID_MODES:
            raise HCMMockError(
                error_code="HCM-MOCK-001",
                message=f"Unsupported failure mode '{mode}'. Valid: {sorted(VALID_MODES)}",
                http_status=400,
                retryable=False,
            )
        self._state.mode = mode  # type: ignore[assignment]
        self._state.remaining_count = count
        if delay_seconds is not None:
            self._state.delay_seconds = delay_seconds
        return self.get_state()

    def _consume_mode(self, header_override: str | None) -> tuple[str, float]:
        if header_override and header_override in VALID_MODES:
            return header_override, self._state.delay_seconds

        mode = self._state.mode
        delay = self._state.delay_seconds
        if mode != "normal" and self._state.remaining_count is not None:
            self._state.remaining_count -= 1
            if self._state.remaining_count <= 0:
                self._state.mode = "normal"
                self._state.remaining_count = None
        return mode, delay

    async def maybe_inject(self, request: Request) -> None:
        header_override = request.headers.get("X-Mock-Failure-Mode")
        mode, delay = self._consume_mode(header_override)

        if mode == "normal":
            return
        if mode == "timeout":
            await asyncio.sleep(delay)
            return
        if mode == "500":
            raise HCMMockError(
                error_code="HCM-SERVER-500",
                message="Simulated Oracle Fusion HCM internal server error",
                http_status=500,
                retryable=True,
            )
        if mode == "503":
            raise HCMMockError(
                error_code="HCM-UNAVAILABLE-503",
                message="Simulated Oracle Fusion HCM service temporarily unavailable",
                http_status=503,
                retryable=True,
            )
        if mode == "429":
            raise HCMMockError(
                error_code="HCM-RATE-429",
                message="Simulated Oracle Fusion HCM API rate limit exceeded",
                http_status=429,
                retryable=True,
                details={"retryAfterSeconds": 1},
            )
        if mode == "invalid-data":
            raise HCMMockError(
                error_code="HCM-VALIDATION-002",
                message="Simulated invalid payload rejected by downstream HCM business rule",
                http_status=400,
                retryable=False,
            )


fault_injector = FaultInjector()
