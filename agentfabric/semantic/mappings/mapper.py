"""Configurable JSON-driven Semantic Mapper (zero vendor field names in core logic)."""

import json
from pathlib import Path
from typing import Any
from agentfabric.semantic.ontology.entities import CANONICAL_ONTOLOGY

MAPPINGS_DIR = Path(__file__).resolve().parent


class SemanticMapper:
    def __init__(self, mapping_configs: dict[str, dict[str, Any]] | None = None) -> None:
        self._configs: dict[str, dict[str, Any]] = {}
        if mapping_configs:
            self._configs.update(mapping_configs)
        else:
            for file in MAPPINGS_DIR.glob("*.json"):
                cfg = json.loads(file.read_text(encoding="utf-8"))
                self._configs[cfg["connector_id"]] = cfg

    def register_mapping(self, connector_id: str, config: dict[str, Any]) -> None:
        self._configs[connector_id] = config

    def map_to_canonical(
        self, connector_id: str, entity: str, raw: dict[str, Any]
    ) -> dict[str, Any]:
        cfg = self._configs.get(connector_id, {}).get("entities", {}).get(entity, {})
        result: dict[str, Any] = {"entity": entity}
        for canonical_field, source_candidates in cfg.items():
            for src in source_candidates:
                if src in raw and raw[src] is not None:
                    result[canonical_field] = raw[src]
                    break
        return result

    def redact_sensitive(
        self, entity: str, canonical_data: dict[str, Any], *, allowed_roles: frozenset[str] = frozenset()
    ) -> tuple[dict[str, Any], frozenset[str]]:
        ont = CANONICAL_ONTOLOGY.get(entity)
        if not ont or "admin" in allowed_roles:
            return dict(canonical_data), frozenset()
        redacted: set[str] = set()
        out: dict[str, Any] = {}
        for k, v in canonical_data.items():
            if k in ont.sensitive_fields:
                redacted.add(k)
            else:
                out[k] = v
        return out, frozenset(redacted)
