"""Canonical enums for AgentFabric core domain (zero vendor/framework dependencies)."""

from enum import StrEnum


class Environment(StrEnum):
    DEV = "DEV"
    SIT = "SIT"
    UAT = "UAT"
    PROD = "PROD"


class LifecycleStatus(StrEnum):
    DRAFT = "DRAFT"
    REVIEW = "REVIEW"
    TESTING = "TESTING"
    APPROVED = "APPROVED"
    PUBLISHED = "PUBLISHED"
    DISABLED = "DISABLED"


class AccessMode(StrEnum):
    READ = "READ"
    WRITE = "WRITE"


class RiskLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class PolicyEffect(StrEnum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"


class ApprovalType(StrEnum):
    USER_CONFIRMATION = "USER_CONFIRMATION"
    MANAGER_APPROVAL = "MANAGER_APPROVAL"
    DUAL_APPROVAL = "DUAL_APPROVAL"
    ADMIN_APPROVAL = "ADMIN_APPROVAL"


class ApprovalStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class TransactionStatus(StrEnum):
    PENDING = "PENDING"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVED = "APPROVED"
    EXECUTING = "EXECUTING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"
    VERIFIED = "VERIFIED"
    CANCELLED = "CANCELLED"


class VerificationStatus(StrEnum):
    NOT_STARTED = "NOT_STARTED"
    VERIFIED = "VERIFIED"
    NOT_FOUND = "NOT_FOUND"
    UNCERTAIN = "UNCERTAIN"
    FAILED = "FAILED"


class ExecutionMode(StrEnum):
    LIVE = "LIVE"
    DRY_RUN = "DRY_RUN"
    SHADOW = "SHADOW"
    REPLAY = "REPLAY"


class ConnectionStatus(StrEnum):
    CONNECTED = "CONNECTED"
    DEGRADED = "DEGRADED"
    DISCONNECTED = "DISCONNECTED"
    UNKNOWN = "UNKNOWN"
