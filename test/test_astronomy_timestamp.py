# SPDX-License-Identifier: Apache-2.0
"""G8 verification & mandatory negative-control test suite."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.astronomy_timestamp import track2_verify
from experiments.astronomy_timestamp.adapters.csv_adapter import ShocCsvLogAdapter
from experiments.astronomy_timestamp.adapters import (
    AdapterError,
    MAX_RECORD_BYTES as ADAPTER_MAX_RECORD_BYTES,
    ObservationAdapter,
    get_adapter,
    list_adapters,
    load_observation_record,
    register_adapter,
)
from experiments.astronomy_timestamp.conventional_baseline import evaluate_conventional_baseline
from experiments.astronomy_timestamp.r3_compare import (
    NODE_READER_TIMEOUT_SECONDS,
    compare_reports,
    run_node_reader_on_json_text,
    run_node_reader_on_record,
    verify_dual_reader_json_text,
    verify_dual_reader_record,
)
from experiments.astronomy_timestamp.ref_verifier import (
    MAX_COLLECTION_ITEMS,
    MAX_MISSING_FRAME_SEQS,
    MAX_RECORD_BYTES,
    MAX_SAFE_INTEGER,
    verify_json_text,
    verify_record,
)
from experiments.astronomy_timestamp.run_demo import PRIMARY_FIXTURES, run_all
from experiments.astronomy_timestamp.track2_verify import ASM_PATH, run_track2_verification
from tools.assembler import CAPACITY, assemble

FIXTURES_DIR = ROOT / "experiments" / "astronomy_timestamp" / "fixtures"
NEG_DIR = FIXTURES_DIR / "negative_controls"


@pytest.mark.parametrize("fname,expected_verdict,_note", PRIMARY_FIXTURES)
def test_track1_all_six_verdicts_dual_reader_exact_match(fname: str, expected_verdict: str, _note: str) -> None:
    raw = (FIXTURES_DIR / fname).read_text(encoding="utf-8")
    cmp = verify_dual_reader_json_text(raw)
    assert cmp["agree"] is True, f"R3 disagreement on {fname}: {cmp['disagreements']}"
    assert cmp["verdict_python"] == expected_verdict
    assert cmp["verdict_node"] == expected_verdict
    assert cmp["max_numeric_delta"] == 0.0
    assert cmp["python_report"]["provenance"] == "OFFLINE_SYNTHETIC_FIXTURE"


def test_track1_covers_all_six_required_verdicts() -> None:
    expected_set = {
        "CONSISTENT",
        "FIXED_OFFSET",
        "DRIFT_DETECTED",
        "MISSING_FRAME",
        "UNRELIABLE_REFERENCE",
        "INSUFFICIENT_DATA",
    }
    observed = set()
    for fname, _, _ in PRIMARY_FIXTURES:
        rep = verify_json_text((FIXTURES_DIR / fname).read_text(encoding="utf-8"))
        observed.add(rep["verdict"])
    assert expected_set == observed


@pytest.mark.parametrize(
    "csv_name,json_name,expected_verdict",
    [
        ("consistent_shoc_log.csv", "consistent.json", "CONSISTENT"),
        ("fixed_offset_shoc_log.csv", "fixed_offset.json", "FIXED_OFFSET"),
    ],
)
def test_r2_csv_and_json_adapter_parity(csv_name: str, json_name: str, expected_verdict: str) -> None:
    csv_rec = load_observation_record(FIXTURES_DIR / csv_name)
    json_rec = load_observation_record(FIXTURES_DIR / json_name)
    cmp_csv = verify_dual_reader_record(csv_rec)
    cmp_json = verify_dual_reader_record(json_rec)

    assert cmp_csv["agree"] is True
    assert cmp_csv["verdict_python"] == expected_verdict
    assert compare_reports(cmp_csv["python_report"], cmp_json["python_report"])["agree"] is True
    assert compare_reports(cmp_csv["node_report"], cmp_json["node_report"])["agree"] is True


def test_r2_pluggable_third_adapter_without_core_edits() -> None:
    """Confirm a new custom adapter plugs into the R2 registry without touching ref_verifier."""
    from experiments.astronomy_timestamp import adapters as adapters_mod

    class MemoryDictWrapAdapter(ObservationAdapter):
        format_id = "test-inline-wrap-v1"
        extensions = (".wraptest",)

        def parse_text(self, text: str, *, source_name: str = "<memory>") -> dict:
            wrapper = json.loads(text)
            return wrapper["payload"]

    saved_registry = dict(adapters_mod._REGISTRY)
    try:
        register_adapter(MemoryDictWrapAdapter())
        registered_ids = {item["format_id"] for item in list_adapters()}
        assert "test-inline-wrap-v1" in registered_ids
        raw_consistent = json.loads((FIXTURES_DIR / "consistent.json").read_text(encoding="utf-8"))
        adapter = adapters_mod.get_adapter(".wraptest")
        parsed = adapter.parse_text(json.dumps({"payload": raw_consistent}))
        rep = verify_record(parsed)
        assert rep["verdict"] == "CONSISTENT"
    finally:
        adapters_mod._REGISTRY.clear()
        adapters_mod._REGISTRY.update(saved_registry)


def test_conventional_baseline_blind_spots_recorded() -> None:
    """Verify plain threshold baseline fails on unreliable ref, missing frame, zero-mean drift, and conflates drift."""
    unrel = load_observation_record(FIXTURES_DIR / "unreliable_reference.json")
    assert verify_record(unrel)["verdict"] == "UNRELIABLE_REFERENCE"
    assert evaluate_conventional_baseline(unrel)["verdict"] == "OK"

    drift_one_sided = load_observation_record(FIXTURES_DIR / "drift_detected.json")
    assert verify_record(drift_one_sided)["verdict"] == "DRIFT_DETECTED"
    assert evaluate_conventional_baseline(drift_one_sided)["verdict"] == "OFFSET_EXCEEDED"

    drift_zero = load_observation_record(FIXTURES_DIR / "drift_zero_mean.json")
    assert verify_record(drift_zero)["verdict"] == "DRIFT_DETECTED"
    assert evaluate_conventional_baseline(drift_zero)["verdict"] == "OK"

    missing = load_observation_record(FIXTURES_DIR / "missing_frame.json")
    assert verify_record(missing)["verdict"] == "MISSING_FRAME"
    assert evaluate_conventional_baseline(missing)["verdict"] == "OK"

    insuff = load_observation_record(FIXTURES_DIR / "insufficient_data.json")
    assert verify_record(insuff)["verdict"] == "INSUFFICIENT_DATA"
    assert evaluate_conventional_baseline(insuff)["verdict"] == "OK"


def test_negative_control_injected_r3_reader_disagreement_fails_closed() -> None:
    """Mandatory G8 negative control: perturbing one reader must fail closed with verbatim diff."""
    raw = (FIXTURES_DIR / "consistent.json").read_text(encoding="utf-8")
    clean = verify_dual_reader_json_text(raw)
    assert clean["agree"] is True

    # Perturb verdict AND numeric metric in Node output
    perturbed_node = copy.deepcopy(clean["node_report"])
    perturbed_node["verdict"] = "FIXED_OFFSET"
    perturbed_node["metrics"]["mean_offset_ms"] = 12.345678

    diff = compare_reports(clean["python_report"], perturbed_node)
    assert diff["agree"] is False
    by_field = {d["field"]: d for d in diff["disagreements"]}
    assert "verdict" in by_field
    assert by_field["verdict"]["python"] == "CONSISTENT"
    assert by_field["verdict"]["node"] == "FIXED_OFFSET"
    assert "metrics.mean_offset_ms" in by_field
    assert by_field["metrics.mean_offset_ms"]["node"] == 12.345678

    # Subtle numeric-only perturbation above 1e-6 tolerance must also fail closed verbatim
    subtle_node = copy.deepcopy(clean["node_report"])
    subtle_node["metrics"]["drift_rate_ppm"] = round(subtle_node["metrics"]["drift_rate_ppm"] + 0.01, 6)
    subtle_diff = compare_reports(clean["python_report"], subtle_node)
    assert subtle_diff["agree"] is False
    assert any(d["field"] == "metrics.drift_rate_ppm" for d in subtle_diff["disagreements"])


@pytest.mark.parametrize(
    "neg_file,expected_verdict",
    [
        ("nan_timestamp.json", "SCHEMA_ERROR"),
        ("negative_timestamp.json", "SCHEMA_ERROR"),
        ("out_of_order_camera.json", "SCHEMA_ERROR"),
        ("corrupt_ref_flag.json", "UNRELIABLE_REFERENCE"),
        ("empty_references.json", "INSUFFICIENT_DATA"),
    ],
)
def test_negative_control_malformed_and_corrupt_inputs_fail_closed(neg_file: str, expected_verdict: str) -> None:
    """Mandatory G8 negative control: NaN/negative/out-of-order/corrupt/empty inputs NEVER return CONSISTENT."""
    raw = (NEG_DIR / neg_file).read_text(encoding="utf-8")
    cmp = verify_dual_reader_json_text(raw)
    assert cmp["agree"] is True
    assert cmp["verdict_python"] == expected_verdict
    assert cmp["verdict_python"] != "CONSISTENT"
    assert cmp["verdict_node"] != "CONSISTENT"


def test_negative_control_malformed_csv_and_json_nan_rejected_by_adapters() -> None:
    with pytest.raises(AdapterError):
        load_observation_record(NEG_DIR / "malformed_csv_missing_header.csv")
    with pytest.raises(AdapterError):
        load_observation_record(NEG_DIR / "nan_timestamp.json")


def _extreme_record(change) -> dict:
    rec = load_observation_record(FIXTURES_DIR / "consistent.json")
    for index, (ref, cam) in enumerate(zip(rec["reference_events"], rec["camera_frames"], strict=True)):
        change(index, ref, cam)
    return rec


@pytest.mark.parametrize("change", [
    lambda i, ref, cam: cam.update(cam_time_ms=(i + 1) * 1e200),
    lambda i, ref, cam: (ref.update(ref_time_ms=(i + 1) * 1e200), cam.update(cam_time_ms=(i + 1) * 1e200)),
    lambda i, ref, cam: (ref.update(ref_time_ms=i * 1e-200), cam.update(cam_time_ms=i * 1e-200)),
    lambda i, ref, cam: cam.update(cam_unc_ms=1e200),
])
def test_metrics_outside_double_precision_fail_closed_in_both_readers(change) -> None:
    cmp = verify_dual_reader_record(_extreme_record(change))
    assert cmp["agree"] is True
    for report in (cmp["python_report"], cmp["node_report"]):
        assert report["verdict"] == "SCHEMA_ERROR"
        assert "exceed double-precision" in report["schema_errors"][0]


@pytest.mark.parametrize(("old", "new"), [
    ("REF,1,", "REF,\u00b2,"), ("REF,1,", "REF,\u0661,"), ("REF,1,", "REF,1_0,"), ("REF,1,", "REF," + "1" * 5000 + ","),
    ("# min_valid_matches: 4", "# min_valid_matches: \u00b2"), ("nominal_cadence_ms: 1000", "nominal_cadence_ms: 1_000"),
])
def test_csv_adapter_rejects_numbers_python_would_accept_or_crash_on(old: str, new: str) -> None:
    text = (FIXTURES_DIR / "consistent_shoc_log.csv").read_text(encoding="utf-8")
    assert old in text
    with pytest.raises(AdapterError):
        ShocCsvLogAdapter().parse_text(text.replace(old, new, 1))


def test_track2_rejects_a_short_node_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    real = track2_verify.subprocess.run

    def short(*args, **kwargs):
        proc = real(*args, **kwargs)
        payload = json.loads(proc.stdout)
        payload["results"].pop()
        proc.stdout = json.dumps(payload)
        return proc

    monkeypatch.setattr(track2_verify.subprocess, "run", short)
    with pytest.raises(ValueError, match="Node returned"):
        run_track2_verification()


def test_negative_control_boolean_masquerading_as_int_or_float_rejected() -> None:
    rec = load_observation_record(FIXTURES_DIR / "consistent.json")
    rec["camera_frames"][0]["cam_time_ms"] = True  # bool is subclass of int in Python
    rep = verify_record(rec)
    assert rep["verdict"] == "SCHEMA_ERROR"
    assert rep["valid_schema"] is False


def test_frame_sequence_resource_limits_fail_closed_before_expansion() -> None:
    rec = load_observation_record(FIXTURES_DIR / "consistent.json")

    unsafe_integer = copy.deepcopy(rec)
    unsafe_integer["camera_frames"][-1]["frame_seq"] = MAX_SAFE_INTEGER + 1
    unsafe_cmp = verify_dual_reader_record(unsafe_integer)
    assert unsafe_cmp["agree"] is True
    assert unsafe_cmp["verdict_python"] == "SCHEMA_ERROR"
    assert all(
        any("safe integer" in err for err in report["schema_errors"])
        for report in (unsafe_cmp["python_report"], unsafe_cmp["node_report"])
    )

    oversized_gap = copy.deepcopy(rec)
    for index, frame in enumerate(oversized_gap["camera_frames"]):
        frame["frame_seq"] = index * (MAX_MISSING_FRAME_SEQS + 2)
    gap_cmp = verify_dual_reader_record(oversized_gap)
    assert gap_cmp["agree"] is True
    assert gap_cmp["verdict_python"] == "SCHEMA_ERROR"
    assert all(
        any("missing frame sequence count exceeds" in err for err in report["schema_errors"])
        for report in (gap_cmp["python_report"], gap_cmp["node_report"])
    )


def test_bounded_missing_frame_diagnostic_remains_exact() -> None:
    rec = load_observation_record(FIXTURES_DIR / "missing_frame.json")
    cmp = verify_dual_reader_record(rec)
    assert cmp["agree"] is True
    assert cmp["verdict_python"] == "MISSING_FRAME"
    assert cmp["python_report"]["missing_frame_seqs"] == [4]
    assert cmp["node_report"]["missing_frame_seqs"] == [4]


def test_record_size_and_collection_limits_fail_closed() -> None:
    assert ADAPTER_MAX_RECORD_BYTES == MAX_RECORD_BYTES
    oversized_text = " " * (MAX_RECORD_BYTES + 1)
    with pytest.raises(AdapterError, match="input exceeds"):
        get_adapter(".json").parse_text(oversized_text)
    assert verify_json_text(oversized_text)["verdict"] == "SCHEMA_ERROR"
    with pytest.raises(ValueError, match="Input exceeds"):
        verify_dual_reader_json_text(oversized_text)

    rec = load_observation_record(FIXTURES_DIR / "consistent.json")
    rec["camera_frames"] = [rec["camera_frames"][0]] * (MAX_COLLECTION_ITEMS + 1)
    report = verify_record(rec)
    assert report["verdict"] == "SCHEMA_ERROR"
    assert any("camera_frames must contain at most" in err for err in report["schema_errors"])
    with pytest.raises(ValueError, match="Record collection contains more than"):
        verify_dual_reader_record(rec)


@pytest.mark.parametrize(
    "field_path,limit",
    [
        (("dataset_id",), 256),
        (("epoch_origin_utc",), 128),
        (("description",), 4096),
        (("instrument_profile", "camera_name"), 256),
        (("instrument_profile", "reference_source"), 256),
        (("reference_events", 0, "flags"), 128),
        (("camera_frames", 0, "flags"), 128),
    ],
)
@pytest.mark.parametrize("extra,expected_verdict", [(0, "CONSISTENT"), (1, "SCHEMA_ERROR")])
def test_supplementary_unicode_character_limits_match_across_readers(
    field_path: tuple, limit: int, extra: int, expected_verdict: str,
) -> None:
    rec = load_observation_record(FIXTURES_DIR / "consistent.json")
    parent = rec
    for key in field_path[:-1]:
        parent = parent[key]
    value = "\U0001f31f" * (limit + extra)
    parent[field_path[-1]] = [value] if field_path[-1] == "flags" else value

    cmp = verify_dual_reader_json_text(json.dumps(rec, ensure_ascii=False))
    assert cmp["agree"] is True, cmp["disagreements"]
    assert cmp["verdict_python"] == expected_verdict
    assert cmp["verdict_node"] == expected_verdict


def _large_consistent_record(pair_count: int, flag: str) -> dict:
    rec = load_observation_record(FIXTURES_DIR / "consistent.json")
    reference = rec["reference_events"][0]
    camera = rec["camera_frames"][0]
    rec["reference_events"] = [
        {**reference, "event_id": i, "ref_time_ms": float(i * 1000), "flags": [flag]}
        for i in range(pair_count)
    ]
    rec["camera_frames"] = [
        {**camera, "frame_seq": i, "cam_time_ms": float(i * 1000), "matched_event_id": i}
        for i in range(pair_count)
    ]
    return rec


@pytest.mark.parametrize("flag", ["a" * 95, "\U0001f31f" * 24], ids=["compact-separators", "utf8-text"])
def test_adapter_record_with_in_limit_compact_encoding_preserves_parity(flag: str, tmp_path: Path) -> None:
    rec = _large_consistent_record(3500, flag)
    compact = json.dumps(rec, ensure_ascii=False, separators=(",", ":"))
    assert len(compact.encode("utf-8")) <= MAX_RECORD_BYTES
    assert len(json.dumps(rec).encode("utf-8")) > MAX_RECORD_BYTES
    path = tmp_path / "large.json"
    path.write_text(compact, encoding="utf-8")

    direct = verify_dual_reader_json_text(compact)
    adapted = verify_dual_reader_record(load_observation_record(path))
    for cmp in (direct, adapted):
        assert cmp["agree"] is True, cmp["disagreements"]
        assert cmp["verdict_python"] == "CONSISTENT"
        assert cmp["verdict_node"] == "CONSISTENT"
        assert cmp["python_report"]["matched_count"] == 3500
    for reader in ("python_report", "node_report"):
        assert compare_reports(direct[reader], adapted[reader])["agree"] is True


def test_compact_record_transport_still_rejects_oversized_input() -> None:
    rec = _large_consistent_record(MAX_COLLECTION_ITEMS, "a" * 95)
    compact = json.dumps(rec, ensure_ascii=False, separators=(",", ":"))
    assert len(compact.encode("utf-8")) > MAX_RECORD_BYTES
    with pytest.raises(ValueError, match="Input exceeds"):
        verify_dual_reader_record(rec)


@pytest.mark.parametrize("surrogate", ["\ud800", "\udfff"], ids=["high", "low"])
def test_escaped_lone_surrogates_preserve_adapter_and_text_reader_parity(surrogate: str) -> None:
    rec = load_observation_record(FIXTURES_DIR / "consistent.json")
    value = "prefix" + surrogate + "\U0001f31f" + r"\ud800" + "suffix"
    rec["dataset_id"] = value
    rec["description"] = value
    rec["reference_events"][0]["flags"] = [value]
    rec["camera_frames"][0]["flags"] = [value]
    raw = json.dumps(rec, separators=(",", ":"))
    parsed = get_adapter(".json").parse_text(raw)

    direct = verify_dual_reader_json_text(raw)
    assert direct["agree"] is True
    assert direct["verdict_python"] == "CONSISTENT"
    adapted = verify_dual_reader_record(parsed)
    assert adapted["agree"] is True, adapted["disagreements"]
    for reader in ("python_report", "node_report"):
        assert adapted[reader]["dataset_id"] == value
        assert compare_reports(direct[reader], adapted[reader])["agree"] is True
    node = run_node_reader_on_record(parsed)
    assert compare_reports(direct["node_report"], node)["agree"] is True


def test_surrogate_escapes_count_toward_string_byte_budget() -> None:
    rec = load_observation_record(FIXTURES_DIR / "consistent.json")
    rec["description"] = "\ud800" * (MAX_RECORD_BYTES // 6 + 1)
    with pytest.raises(ValueError, match="Record strings exceed"):
        verify_dual_reader_record(rec)


def test_surrogate_escapes_count_toward_final_transport_byte_budget() -> None:
    rec = _large_consistent_record(MAX_COLLECTION_ITEMS, "\ud800" * 16)
    raw = json.dumps(rec, separators=(",", ":"))
    assert len(raw.encode("utf-8")) > MAX_RECORD_BYTES
    with pytest.raises(ValueError, match="Input exceeds"):
        run_node_reader_on_record(rec)


def test_node_reader_timeout_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    def expire(*args, **kwargs):
        assert kwargs["timeout"] == NODE_READER_TIMEOUT_SECONDS
        raise subprocess.TimeoutExpired(args[0], timeout=kwargs["timeout"])

    monkeypatch.setattr("experiments.astronomy_timestamp.r3_compare.subprocess.run", expire)
    with pytest.raises(RuntimeError, match="Node reader exceeded"):
        run_node_reader_on_json_text("{}")


def test_track2_optical_witness_trigger_word_budget_and_dual_sim_parity() -> None:
    image = assemble(ASM_PATH.read_text(encoding="utf-8"))
    assert 1 <= len(image["words"]) <= CAPACITY
    assert image["warnings"] == []

    summary = run_track2_verification()
    assert summary["provenance"] == "MODEL_SIMULATION"
    assert summary["rtl_files_modified"] == 0
    assert summary["all_scenarios_passed"] is True
    assert len(summary["scenarios"]) == 4

    by_name = {sc["name"]: sc for sc in summary["scenarios"]}
    for name in (
        "trigger_matched_default_tx0",
        "pps_timeout_no_trigger",
        "shutter_timeout_after_pps",
        "reprogrammed_witness_tag_0x5c",
    ):
        sc = by_name[name]
        assert sc["ok"] is True
        assert sc["assembler_words_exact_match"] is True
        assert sc["sim_trace_bit_exact_match"] is True
        assert sc["trace_sha256_python"] == sc["trace_sha256_node"]

    assert by_name["trigger_matched_default_tx0"]["analysis"]["decoded_tag_hex"] == "0xa5"
    assert by_name["reprogrammed_witness_tag_0x5c"]["analysis"]["decoded_tag_hex"] == "0x5c"
    assert by_name["pps_timeout_no_trigger"]["analysis"]["led_runs"] == []
    assert by_name["shutter_timeout_after_pps"]["analysis"]["led_runs"] == []


def test_end_to_end_demo_status_and_provenance_separation() -> None:
    res = run_all(write_evidence=False)
    assert res["status"] == "PASS_G8_ASTRONOMY_TIMESTAMP_DEMO"
    assert res["provenance_tiers"]["track1_offline_verifier"] == "OFFLINE_SYNTHETIC_FIXTURE"
    assert res["provenance_tiers"]["track2_v1_trigger_boundary"] == "MODEL_SIMULATION"
    assert res["provenance_tiers"]["fabricated_silicon_or_live_telescope"] == "NOT_EVALUATED"
    assert res["production_lock"]["status"] == "PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM"
