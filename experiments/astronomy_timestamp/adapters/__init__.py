# SPDX-License-Identifier: Apache-2.0
"""R2 pluggable observation-record adapter registry for astro-ts-v1.

New camera/reference log formats plug in by implementing ObservationAdapter
and registering an extension/format key, emitting a canonical astro-ts-v1 dict
without modifying core verifier logic (ref_verifier.py or independent_reader.mjs).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

MAX_RECORD_BYTES = 1_048_576


class AdapterError(ValueError):
    """Raised when an adapter fails to parse an external log into astro-ts-v1."""


def require_bounded_text(text: str, *, source_name: str) -> None:
    """Reject adapter input that exceeds the canonical transport boundary."""
    if not isinstance(text, str):
        raise AdapterError(f"{source_name}: observation input must be text")
    if len(text) > MAX_RECORD_BYTES or len(text.encode("utf-8")) > MAX_RECORD_BYTES:
        raise AdapterError(f"{source_name}: input exceeds {MAX_RECORD_BYTES} UTF-8 bytes")


class ObservationAdapter(ABC):
    """Abstract R2 contract for converting an external log into canonical astro-ts-v1."""

    format_id: str
    extensions: tuple[str, ...]

    @abstractmethod
    def parse_text(self, text: str, *, source_name: str = "<memory>") -> dict[str, Any]:
        """Parse raw text into a canonical astro-ts-v1 observation dictionary."""

    def load_file(self, path: Path, *, source_name: str | None = None) -> dict[str, Any]:
        label = source_name if source_name is not None else path.name
        try:
            with path.open("rb") as stream:
                raw_bytes = stream.read(MAX_RECORD_BYTES + 1)
        except OSError as exc:
            raise AdapterError(f"Cannot read {label}: {exc}") from exc
        if len(raw_bytes) > MAX_RECORD_BYTES:
            raise AdapterError(f"{label}: input exceeds {MAX_RECORD_BYTES} UTF-8 bytes")
        try:
            raw = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AdapterError(f"{label}: input is not valid UTF-8 ({exc})") from exc
        return self.parse_text(raw, source_name=label)


_REGISTRY: dict[str, ObservationAdapter] = {}


def register_adapter(adapter: ObservationAdapter) -> None:
    _REGISTRY[adapter.format_id.lower()] = adapter
    for ext in adapter.extensions:
        _REGISTRY[ext.lower()] = adapter


def get_adapter(format_or_ext: str) -> ObservationAdapter:
    key = format_or_ext.lower()
    if key not in _REGISTRY:
        known = sorted(set(a.format_id for a in _REGISTRY.values()))
        raise AdapterError(f"No observation adapter registered for {format_or_ext!r}; known formats: {known}")
    return _REGISTRY[key]


def list_adapters() -> list[dict[str, Any]]:
    seen: dict[str, ObservationAdapter] = {}
    for adapter in _REGISTRY.values():
        seen[adapter.format_id] = adapter
    return [
        {"format_id": a.format_id, "extensions": list(a.extensions), "class": type(a).__name__}
        for _, a in sorted(seen.items())
    ]


def load_observation_record(
    path: Path, *, format_id: str | None = None, source_name: str | None = None
) -> dict[str, Any]:
    """Load an observation file via the appropriate R2 adapter."""
    key = format_id if format_id is not None else path.suffix.lower()
    adapter = get_adapter(key)
    return adapter.load_file(path, source_name=source_name)


# Register built-in R2 adapters (JSON native + SHOC-inspired CSV camera log)
from .json_adapter import AstroTsJsonAdapter  # noqa: E402
from .csv_adapter import ShocCsvLogAdapter  # noqa: E402

register_adapter(AstroTsJsonAdapter())
register_adapter(ShocCsvLogAdapter())

__all__ = [
    "AdapterError",
    "MAX_RECORD_BYTES",
    "ObservationAdapter",
    "AstroTsJsonAdapter",
    "ShocCsvLogAdapter",
    "register_adapter",
    "get_adapter",
    "list_adapters",
    "load_observation_record",
    "require_bounded_text",
]
