# SPDX-License-Identifier: Apache-2.0
"""R2 adapter for native astro-ts-v1 JSON observation records (strict RFC 8259)."""
from __future__ import annotations

import json
from typing import Any

from . import AdapterError, ObservationAdapter, require_bounded_text


def _reject_nonstandard_json_constant(token: str) -> Any:
    raise AdapterError(f"Non-standard JSON numeric constant rejected: {token!r}")


class AstroTsJsonAdapter(ObservationAdapter):
    format_id = "astro-ts-v1-json"
    extensions = (".json",)

    def parse_text(self, text: str, *, source_name: str = "<memory>") -> dict[str, Any]:
        require_bounded_text(text, source_name=source_name)
        try:
            data = json.loads(text, parse_constant=_reject_nonstandard_json_constant)
        except AdapterError:
            raise
        except json.JSONDecodeError as exc:
            raise AdapterError(f"{source_name}: invalid JSON ({exc})") from exc
        if not isinstance(data, dict):
            raise AdapterError(f"{source_name}: top-level JSON value must be an object")
        return data
