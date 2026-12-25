# SPDX-License-Identifier: Apache-2.0
"""The committed Studio data must match tracked evidence, and a partial export must fail."""
import json

import pytest

from tools import export_studio_data as studio

RAW = studio.PUBLIC_PATH.read_text(encoding="utf-8")


def test_committed_studio_data_matches_tracked_evidence():
    assert studio.check_studio_data() == []


@pytest.mark.parametrize(("change", "message"), [
    (lambda d: d["dv_verification"]["verilator_coverage"]["aggregate"].clear(), "dv_verification differs"),
    (lambda d: d["presets"][0].update(asm="HALT"), "presets differs"),
    (lambda d: d["presets"].pop(), "Z3 presets are incomplete"),
    (lambda d: d["presets"][-1].pop("asm"), "Z3 presets are incomplete"),
    (lambda d: d["presets"][-1].update(asm=""), "Z3 presets are incomplete"),
    (lambda d: d["dies"]["v0.1.0-submitted"].pop("cells"), "dies.v0.1.0-submitted.cells is missing"),
    (lambda d: d["dies"].pop("council_non_abort_waitpin"), "dies.council_non_abort_waitpin.metal_wires is missing"),
    (lambda d: d["dies"]["v0.1.0-submitted"].pop("cts_tree"), "dies.v0.1.0-submitted.cts_tree is missing"),
    (lambda d: d.pop("pdn_signoff"), "pdn_signoff"),
])
def test_stale_or_partial_studio_data_is_reported(change, message):
    data = json.loads(RAW)
    change(data)
    changed = json.dumps(data)
    assert any(message in error for error in studio.check_studio_data(changed, changed))
    assert "site/studio/studio_data.json differs" in studio.check_studio_data(changed, RAW)[0]


def test_export_stops_when_a_build_output_is_absent(tmp_path, monkeypatch):
    load = studio.load_text
    monkeypatch.setattr(studio, "PUBLIC_PATH", tmp_path / "studio_data.json")
    monkeypatch.setattr(studio, "load_text", lambda rel: load("no-such-folder/" + rel if rel.startswith("build/") else rel))
    with pytest.raises(FileNotFoundError):
        studio.export_studio_data()
    assert not studio.PUBLIC_PATH.exists()
