"""Shared Pydantic base model and sanitization validators.

Sarvam Document AI and LLM JSON outputs frequently return ``null`` for missing
lists or optional scalar fields, and scraped web/PDF text can contain NUL bytes
or lone UTF-16 surrogates that PostgreSQL rejects. Centralizing sanitization
here guarantees consistent behavior across resume, JD, and planner schemas.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict

# Strip NUL bytes (\x00) and lone UTF-16 surrogates (\ud800-\udfff) that
# PostgreSQL TEXT/JSONB rejects.
_UNSAFE_TEXT_RE = re.compile(r"[\x00\ud800-\udfff]")


def strip_unsafe_text(value: str) -> str:
    """Remove NUL bytes and lone UTF-16 surrogates from a string."""
    return _UNSAFE_TEXT_RE.sub("", value)


def _clean_text(value: Any) -> Any:
    if isinstance(value, str):
        return strip_unsafe_text(value).strip()
    return value


def _clean_optional_text(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = strip_unsafe_text(value).strip()
        return cleaned or None
    return value


def none_to_empty_list(value: Any) -> Any:
    """Coerce ``None`` to ``[]`` and drop stray ``None`` elements from lists."""
    if value is None:
        return []
    if isinstance(value, list):
        return [item for item in value if item is not None]
    return value


def none_to_empty_dict(value: Any) -> Any:
    """Coerce ``None`` to ``{}`` for nested models with all-optional fields."""
    if value is None:
        return {}
    return value


def _clean_string_list(value: Any) -> Any:
    if value is None:
        return []
    if isinstance(value, list):
        cleaned_items: list[Any] = []
        for item in value:
            if item is None:
                continue
            if isinstance(item, str):
                cleaned = strip_unsafe_text(item).strip()
                if cleaned:
                    cleaned_items.append(cleaned)
            else:
                cleaned_items.append(item)
        return cleaned_items
    return value


CleanText = Annotated[str, BeforeValidator(_clean_text)]
OptionalText = Annotated[str | None, BeforeValidator(_clean_optional_text)]
CleanStringList = Annotated[list[str], BeforeValidator(_clean_string_list)]


class SanitizedModel(BaseModel):
    """Base model that hides raw input payloads in validation errors (PII safety)."""

    model_config = ConfigDict(hide_input_in_errors=True)
