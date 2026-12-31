"""Canonical semantic payload validator."""

from datetime import date
from typing import Any
from agentfabric.semantic.ontology.entities import CANONICAL_ONTOLOGY


def validate_canonical(entity: str, payload: dict[str, Any]) -> list[str]:
    """Returns a list of validation error strings (empty list = valid)."""
    errors: list[str] = []
    ont = CANONICAL_ONTOLOGY.get(entity)
    if not ont:
        return [f"Unknown canonical entity '{entity}'"]
    if not payload.get(ont.primary_key):
        errors.append(f"Missing required primary key '{ont.primary_key}' for {entity}")
    for field_name, field_type in ont.fields.items():
        if field_name in payload and payload[field_name] is not None and field_type == "date":
            try:
                date.fromisoformat(str(payload[field_name]))
            except ValueError:
                errors.append(f"Field '{field_name}' must be ISO date YYYY-MM-DD")
    return errors
