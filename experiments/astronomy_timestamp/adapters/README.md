# R2 Pluggable Observation-Record Adapter Contract

This directory implements the `R2` extensibility boundary for `G8` (`astro-ts-v1`).

## Contract

1. Every external camera/reference log format implements `ObservationAdapter` in `adapters/__init__.py` (`parse_text(text) -> dict` returning a canonical `astro-ts-v1` object) and registers its `format_id` and file `extensions` via `register_adapter(...)`.
2. Core verification logic (`ref_verifier.py` and `independent_reader.mjs`) operates **solely** on canonical `astro-ts-v1` dictionaries/JSON and NEVER branches on external file formats.
3. Adapters MUST fail closed with `AdapterError` on inputs over 1,048,576 UTF-8 bytes, missing metadata, non-finite numbers (`NaN`/`Inf`), malformed rows, or unknown record types.

## Registered Formats

| Adapter | `format_id` | Extension | Description |
|---|---|---|---|
| `AstroTsJsonAdapter` | `astro-ts-v1-json` | `.json` | Strict RFC 8259 JSON loader rejecting `NaN`/`Infinity` |
| `ShocCsvLogAdapter` | `shoc-csv-v1` | `.csv` | SHOC/SEXTA-inspired `# key: value` + tabular `REF`/`CAM` CSV log |

## Adding a Third Format (e.g., FITS Header Table Export)

Subclass `ObservationAdapter`, emit a canonical `astro-ts-v1` dictionary, call `register_adapter(MyAdapter())`, and pass the output directly into `verify_record(...)` or pipe JSON into `independent_reader.mjs --stdin` with zero modifications to core comparison code.
