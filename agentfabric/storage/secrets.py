"""SecretProvider abstraction — DB records store ONLY `secret_ref`, NEVER plaintext secrets.

Local dev uses `LocalEnvironmentSecretProvider` (`env://VAR_NAME`).
Cloud providers (`AzureKeyVaultProvider`, `AWSSecretsManagerProvider`, `OCIVaultProvider`)
are explicit production blueprints that raise `NotImplementedError` until wired to live SDKs.
"""

from abc import ABC, abstractmethod
import os


class SecretProvider(ABC):
    @abstractmethod
    def get_secret(self, secret_ref: str) -> str | None: ...

    @abstractmethod
    def set_secret(self, secret_ref: str, value: str) -> None: ...

    @abstractmethod
    def rotate_secret(self, secret_ref: str, new_value: str) -> None: ...

    @abstractmethod
    def delete_secret(self, secret_ref: str) -> bool: ...


class LocalEnvironmentSecretProvider(SecretProvider):
    """Dev-only SecretProvider backed by process environment variables (`env://KEY`)."""

    @staticmethod
    def _env_key(secret_ref: str) -> str:
        if secret_ref.startswith("env://"):
            return secret_ref[len("env://") :]
        return secret_ref

    def get_secret(self, secret_ref: str) -> str | None:
        return os.environ.get(self._env_key(secret_ref))

    def set_secret(self, secret_ref: str, value: str) -> None:
        os.environ[self._env_key(secret_ref)] = value

    def rotate_secret(self, secret_ref: str, new_value: str) -> None:
        os.environ[self._env_key(secret_ref)] = new_value

    def delete_secret(self, secret_ref: str) -> bool:
        return os.environ.pop(self._env_key(secret_ref), None) is not None


class InMemorySecretProvider(SecretProvider):
    """Deterministic unit-test SecretProvider (never persists to disk)."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    def get_secret(self, secret_ref: str) -> str | None:
        return self._store.get(secret_ref)

    def set_secret(self, secret_ref: str, value: str) -> None:
        self._store[secret_ref] = value

    def rotate_secret(self, secret_ref: str, new_value: str) -> None:
        if secret_ref not in self._store:
            raise KeyError(f"Cannot rotate missing secret_ref '{secret_ref}'")
        self._store[secret_ref] = new_value

    def delete_secret(self, secret_ref: str) -> bool:
        return self._store.pop(secret_ref, None) is not None


class _UnconfiguredCloudVault(SecretProvider):
    provider_name: str = "cloud-vault"

    def _fail(self) -> None:
        raise NotImplementedError(
            f"{self.provider_name} is a production blueprint and is not connected to a live vault."
        )

    def get_secret(self, secret_ref: str) -> str | None:
        self._fail()
        return None

    def set_secret(self, secret_ref: str, value: str) -> None:
        self._fail()

    def rotate_secret(self, secret_ref: str, new_value: str) -> None:
        self._fail()

    def delete_secret(self, secret_ref: str) -> bool:
        self._fail()
        return False


class AzureKeyVaultProvider(_UnconfiguredCloudVault):
    provider_name = "Azure Key Vault"


class AWSSecretsManagerProvider(_UnconfiguredCloudVault):
    provider_name = "AWS Secrets Manager"


class OCIVaultProvider(_UnconfiguredCloudVault):
    provider_name = "OCI Vault"
