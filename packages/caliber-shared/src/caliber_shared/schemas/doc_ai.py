"""Convert Pydantic v2 models into Sarvam Document AI ``extract`` JSON Schemas.

Sarvam Document AI ``extract`` supports a strict subset of JSON Schema:
- Allowed schema keywords: ``type``, ``properties``, ``items``, ``description``, ``enum``
- Maximum nesting depth: 12
- No ``$ref`` / ``$defs``, no ``anyOf`` / ``oneOf``, no ``title``, no ``required``,
  no ``default``, no ``additionalProperties``.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

_MAX_DOC_AI_DEPTH = 12


def pydantic_to_doc_ai_schema(
    model_cls: type[BaseModel],
    *,
    max_depth: int = _MAX_DOC_AI_DEPTH,
) -> dict[str, Any]:
    """Build an inline Sarvam Document AI compatible JSON Schema from a Pydantic model."""
    raw = model_cls.model_json_schema()
    defs: dict[str, Any] = raw.get("$defs", {})
    return _transform_node(raw, defs=defs, depth=0, max_depth=max_depth, active_refs=frozenset())


def _resolve_ref(
    ref: str,
    *,
    defs: dict[str, Any],
    active_refs: frozenset[str],
) -> tuple[dict[str, Any], frozenset[str]]:
    if ref in active_refs:
        raise ValueError(f"Circular $ref is not supported by Sarvam Document AI: {ref}")
    prefix = "#/$defs/"
    if not ref.startswith(prefix):
        raise ValueError(f"Unsupported $ref target: {ref}")
    def_name = ref[len(prefix) :]
    if def_name not in defs:
        raise ValueError(f"Unresolved $ref target: {ref}")
    return defs[def_name], active_refs | {ref}


def _unwrap_nullable_union(node: dict[str, Any]) -> dict[str, Any] | None:
    """Extract the non-null branch of a Pydantic nullable ``anyOf`` / ``oneOf`` node."""
    for union_key in ("anyOf", "oneOf"):
        branches = node.get(union_key)
        if not isinstance(branches, list):
            continue
        non_null = [
            branch
            for branch in branches
            if not (isinstance(branch, dict) and branch.get("type") == "null")
        ]
        if len(non_null) == 1 and isinstance(non_null[0], dict):
            merged = dict(non_null[0])
            # Preserve sibling metadata (such as field description) declared on the union wrapper.
            if "description" in node and isinstance(node["description"], str):
                merged["description"] = node["description"]
            return merged
        raise ValueError(
            f"Unsupported non-nullable {union_key} union for Sarvam Document AI schema"
        )
    return None


def _normalize_type(raw_type: Any) -> str | None:
    if isinstance(raw_type, str):
        return raw_type
    if isinstance(raw_type, list):
        non_null = [item for item in raw_type if item != "null"]
        if len(non_null) == 1 and isinstance(non_null[0], str):
            return non_null[0]
    return None


def _transform_node(
    node: dict[str, Any],
    *,
    defs: dict[str, Any],
    depth: int,
    max_depth: int,
    active_refs: frozenset[str],
) -> dict[str, Any]:
    if depth > max_depth:
        raise ValueError(f"Schema nesting depth exceeds Sarvam Document AI limit of {max_depth}")

    # 1. Resolve $ref while preserving sibling keywords like `description`.
    if "$ref" in node:
        target, next_refs = _resolve_ref(node["$ref"], defs=defs, active_refs=active_refs)
        merged = dict(target)
        for sibling_key, sibling_val in node.items():
            if sibling_key != "$ref":
                merged[sibling_key] = sibling_val
        return _transform_node(
            merged,
            defs=defs,
            depth=depth,
            max_depth=max_depth,
            active_refs=next_refs,
        )

    # 2. Unwrap nullable anyOf/oneOf unions (e.g. str | None).
    unwrapped = _unwrap_nullable_union(node)
    if unwrapped is not None:
        return _transform_node(
            unwrapped,
            defs=defs,
            depth=depth,
            max_depth=max_depth,
            active_refs=active_refs,
        )

    # 3. Emit only Sarvam-supported schema keywords.
    # Note: JSON Schema metadata `title` is intentionally omitted here, while object
    # properties literally named "title" live inside `properties` and are preserved.
    result: dict[str, Any] = {}

    schema_type = _normalize_type(node.get("type"))
    if schema_type is not None:
        result["type"] = schema_type

    description = node.get("description")
    if isinstance(description, str) and description.strip():
        result["description"] = description.strip()

    if "enum" in node and isinstance(node["enum"], list):
        result["enum"] = list(node["enum"])

    if schema_type == "object" or "properties" in node:
        result.setdefault("type", "object")
        raw_props = node.get("properties")
        if isinstance(raw_props, dict):
            result["properties"] = {
                prop_name: _transform_node(
                    prop_schema,
                    defs=defs,
                    depth=depth + 1,
                    max_depth=max_depth,
                    active_refs=active_refs,
                )
                for prop_name, prop_schema in raw_props.items()
            }

    if schema_type == "array" or "items" in node:
        result.setdefault("type", "array")
        raw_items = node.get("items")
        if isinstance(raw_items, dict):
            result["items"] = _transform_node(
                raw_items,
                defs=defs,
                depth=depth + 1,
                max_depth=max_depth,
                active_refs=active_refs,
            )

    return result
