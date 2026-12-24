# SPDX-License-Identifier: Apache-2.0
"""Exercise the G36 proof receipts and paired comparison without a route or solver."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.trimmed import price, projection, route
from tools.assembler import json_bytes
from tools.production_sram import verify

PROOF = Path("proof-fixture")
PASS = "PASS_MEASURED_CHECKS"


def waveform(step, signals):
    # Change on the sampled edge, then clear. The final values alone are insufficient.
    lines = ["$scope module pair $end"]
    for i, name in enumerate(signals):
        width = 8 if name.startswith("prefetch") or name.endswith(".pc") else 2 if name.endswith(".state") else 1
        lines.append(f"$var wire {width} n{i} {name} $end")
    lines += ["$upscope $end", "$enddefinitions $end"]
    for tick in range(step+1):
        lines.append(f"#{tick*10}")
        if tick in (0, step-1, step):
            for i, value in enumerate(signals.values()):
                lines.append(f"b{value if tick == step-1 else 0:b} n{i}")
        lines.append(f"#{tick*10+5}")
    lines.append(f"#{(step+1)*10}")
    return ("\n".join(lines)+"\n").encode()


def proof_fixture():
    """Drive the actual script generator in memory, supplying independent SBY transcripts."""
    files = {}

    def run(job, spec, mode, solver, depth, **unused):
        key = job.name.split("-")[0]
        run = job / "check"
        for src in ("candidate.v", "reference.v"):
            files[run / "src" / src] = files[job / src]
        files[run / "src/pair.sv"] = projection.PAIR.read_bytes()
        spec = spec.replace(str(projection.PAIR), "/mounted/experiments/trimmed/pair.sv")
        files[job / "check.sby"] = files[run / "config.sby"] = spec.encode()
        files[run / "model/design.ys"] = (spec.split("[script]")[1].split("[files]")[0] +
            "hierarchy -smtcheck\nrename -witness\nwrite_jny -no-connections ../model/design.json\n"
            "write_rtlil ../model/design.il\n").encode()
        neg = mode == "bmc"
        status, rc = ("FAIL", 2) if neg else ("PASS", 0)
        files[run / "status"] = f"{status} {rc} 1\n".encode()
        report = dict(mode=mode, status=status, depth=depth, engine=solver)
        if mode == "prove":
            lines = ["engine_0 (smtbmc bitwuzla) returned pass for basecase",
                     "engine_0 (smtbmc bitwuzla) returned pass for induction",
                     "engine_0 did not produce any traces", "successful proof by k-induction."]
        elif neg:
            step, left, right = (3, 2, 0) if key == "four" else (5, 3, 2)
            report.update(counterexample_step=step)
            lines = ["engine_0 (btor btormc) returned FAIL", "counterexample trace: check/engine_0/trace.vcd",
                     f"  failed assertion pair.assertion at pair.sv:73.13-73.48 step {step}"]
            files[run / "engine_0/trace.vcd"] = waveform(step, {"started": 1, "prefetch[0]": left,
                                                              "prefetch[1]": right})
        else:
            steps = [3, 4, 9] if key == "four" else [3, 5, 17]
            report.update(reached_steps=steps)
            lines = ["engine_0 (btor btormc) returned pass"]
            signals = [{"side[0].examples.invalid_fetch": 1, "side[0].state": 3},
                       {"side[0].examples.paused": 1, "side[0].state": 1, "ena": 1, "reset_n": 1,
                        "prefetch[0]": 2, "side[0].pc": 1}, {"reset_n": 1, "side[0].write": 1}]
            for i, step in enumerate(steps):
                lines += [f"cover trace: check/engine_0/trace{i}.vcd",
                          f"  reached cover statement pair.test at pair.sv:{61+i}.17-{61+i}.52 step {step}"]
                files[run / f"engine_0/trace{i}.vcd"] = waveform(step, signals[i])
        log = "".join(f"SBY 01:02:03 [check] summary: {s}\n" for s in lines)
        log += f"SBY 01:02:03 [check] DONE ({status}, rc={rc})\n"
        files[job / "run.log"] = files[run / "logfile.txt"] = log.encode()
        return report

    def write(path, payload):
        files[path] = payload

    with patch.object(projection, "fresh_output", return_value=PROOF), patch.object(Path, "mkdir"), \
            patch.object(Path, "write_bytes", write), patch.object(projection, "run_sby", run):
        record = projection.run(PROOF)
    return record, files


def read_logs(record, files):
    original = Path.read_bytes
    with patch.object(Path, "read_bytes", lambda p: files[p] if p.is_relative_to(PROOF) else original(p)):
        return price.projection_logs(PROOF, record)


def row(key, trimmed=False):
    ff = (309 if trimmed else 334) if key == "four" else (312 if trimmed else 321)
    return dict(ff=ff, die_um2=40000, macro_um2=3000, cells_um2=900 if trimmed else 1000,
                wire_um=3030 if trimmed else 3000,
                quality=dict(status=PASS, corners={"slow": dict(setup_ns=1.2 if trimmed else 1.4,
                                                                hold_ns=0.12 if trimmed else 0.11)}),
                logic=dict(direct=dict(state_bits=dict(gate=ff)), backends={key+"-gates": {"a": 42}}))


class TrimmedPrice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.production = verify()
        cls.proof, cls.files = proof_fixture()
        cls.logs = read_logs(cls.proof, cls.files)

    def test_projection_links_both_engines_and_controls(self):
        self.assertEqual(self.proof, price.validate_projection(self.proof, self.production))
        for key in ("four", "split5"):
            design = self.proof["designs"][key]
            self.assertEqual(len({design[f+"_sha256"] for f in ("reference", "engine", "control")}), 3)
            for field in design:
                bad = deepcopy(self.proof)
                del bad["designs"][key][field]
                with self.subTest(key=key, field=field), self.assertRaisesRegex(ValueError, "projection"):
                    price.validate_projection(bad, self.production)
        with self.assertRaises(ValueError):
            price.validate_projection(self.proof, {"profile_sha256": "old"})

    def test_solver_must_have_consumed_the_recorded_inputs(self):
        for key in ("four", "split5"):
            for mode in ("prove", "cover", "bmc"):
                for name in ("candidate.v", "reference.v", "check/src/candidate.v", "check/src/reference.v",
                             "check/src/pair.sv", "check/status", "run.log", "check/logfile.txt"):
                    target = PROOF / f"{key}-{mode}" / name
                    with self.subTest(target=target), self.assertRaises(ValueError):
                        read_logs(self.proof, {**self.files, target: b"bad"})
        for path, old, new in (("four-prove/check.sby", b"depth 4", b"depth 1"),
                               ("four-bmc/check/config.sby", b"-DCONTROL", b""),
                               ("split5-cover/check/model/design.ys", b"-DSPLIT", b""),
                               ("four-prove/check/model/design.ys", b"prep -top pair", b"delete *\nprep -top pair")):
            target = PROOF / path
            with self.subTest(path=path), self.assertRaises(ValueError):
                read_logs(self.proof, {**self.files, target: self.files[target].replace(old, new)})

    def test_agreeing_but_false_solver_logs_and_witnesses(self):
        for label, old, new in (("four-bmc", b"pair.sv:73", b"pair.sv:75"),
                                ("four-prove", b"induction", b"basecase"),
                                ("split5-cover", b"step 17", b"step 16"),
                                ("split5-bmc", b"rc=2", b"rc=0")):
            job = PROOF / label
            changed = self.files[job / "run.log"].replace(old, new)
            with self.subTest(label=label), self.assertRaises(ValueError):
                read_logs(self.proof, {**self.files, job / "run.log": changed, job / "check/logfile.txt": changed})
        for path, content in (("split5-cover/check/engine_0/trace2.vcd", b""),
                              ("four-cover/check/engine_0/trace0.vcd",
                               waveform(3, {"side[0].examples.invalid_fetch": 1, "side[0].state": 2})),
                              ("four-bmc/check/engine_0/trace.vcd",
                               waveform(3, {"started": 1, "prefetch[0]": 2, "prefetch[1]": 2}))):
            with self.subTest(path=path), self.assertRaises(ValueError):
                read_logs(self.proof, {**self.files, PROOF / path: content})

    def test_proof_checked_before_creating_capture(self):
        attempts = [(key, name, "fake") for key, name in price.reference.PLAIN | set(route.REPAIRS)]
        target = PROOF / "split5-prove/check/src/candidate.v"
        files = {**self.files, target: b"stale"}
        original = Path.read_bytes
        with patch.object(price, "provenance", return_value=({}, {})), patch.object(price, "fresh_output") as output, \
                patch.object(price, "load", return_value=self.proof), \
                patch.object(Path, "read_bytes", lambda p: files[p] if p.is_relative_to(PROOF) else original(p)):
            with self.assertRaisesRegex(ValueError, "projection source"):
                price.collect(Path("unused"), attempts, Path("verification"), PROOF)
            output.assert_not_called()

    def test_need_full_and_byte_identical_reference(self):
        record = dict(inputs={"earlier": "digest"}, status="PASS_MINIMUM_ROUTES")
        expected = json_bytes(record)
        original = Path.read_bytes
        path = price.reference.E98 / "result.json"
        with patch.object(price.reference, "replay_audit", return_value=record), \
                patch.object(Path, "read_bytes", lambda p: expected if p == path else original(p)):
            inputs, _ = price.provenance()
            self.assertEqual(inputs["earlier"], "digest")
            self.assertEqual(inputs[path.relative_to(ROOT).as_posix()], price.sha(expected))
            self.assertEqual(inputs["experiments/trimmed/pair.sv"], self.proof["monitor_sha256"])
            expected += b" "
            with self.assertRaisesRegex(ValueError, "G25"):
                price.provenance()
            record["status"] = "PASS_BASE_MINIMUM_ROUTES"
            expected = json_bytes(record)
            with self.assertRaisesRegex(ValueError, "G25"):
                price.provenance()

    def test_comparison_keeps_costs_and_corner_signs(self):
        old, new = row("four"), row("four", True)
        comparison = price.paired(old, new)
        self.assertEqual(comparison["change"], dict(ff=-25, die_um2=0, macro_um2=0, cells_um2=-100, wire_um=30))
        self.assertEqual(comparison["percent"], dict(ff=-7.48503, cells_um2=-10, wire_um=1, cells_plus_macro=-2.5))
        self.assertEqual(comparison["slack_change_ns"], {"slow": dict(setup_ns=-0.2, hold_ns=0.01)})
        for field, value in (("die_um2", 39000), ("macro_um2", 2999), ("ff", 310),
                             ("quality", dict(status=PASS, corners={})),
                             ("logic", dict(new["logic"], backends={})), ("quality", dict(status="FAIL"))):
            with self.subTest(field=field), self.assertRaises(ValueError):
                price.paired(old, dict(new, **{field: value}))

    def audit(self, records):
        directory = Mock()
        directory.glob.return_value = [Path(k+".json.gz") for k in records]
        baseline = dict(librelane="flow", pdk="version", selected={k: k for k in route.KEYS},
                        routes={k: row(k) for k in route.KEYS})

        def physical(data, *, variant):
            self.assertIs(variant, route)
            result = row(data["variant"], True)
            del result["logic"]
            result["quality"]["status"] = data["status"]
            return result

        def logic(data, production, *, trimmed):
            self.assertTrue(trimmed)
            self.assertEqual(production, self.production)
            return row(data["variant"], True)["logic"]

        with patch.dict(route.REPAIRS, {("four", "address"): price.reference.route.REPAIRS["four", "address"]},
                        clear=True), patch.object(price, "provenance", return_value=({}, baseline)), \
                patch.object(price, "unpack", side_effect=lambda p: records[p.name[:-8]]), \
                patch.object(price.reference, "physical", physical), patch.object(price.reference, "complete_logic", logic), \
                patch.object(price, "verify", return_value=self.production):
            return price.replay_audit(directory)

    def test_retain_failures_and_accept_one_matched_pair_only(self):
        records = {"four-plain": dict(variant="four", plan="plain", native="A", status="FAIL"),
                   "four-address": dict(variant="four", plan="address", native="A", status=PASS,
                                        projection=self.proof, projection_logs=self.logs),
                   "split5-plain": dict(variant="split5", plan="plain", native="B", status=PASS)}
        result = self.audit(records)
        self.assertEqual(result["selected"], dict(four="four-address", split5="split5-plain"))
        self.assertEqual(set(result["routes"]), set(records))
        self.assertEqual(result["comparison"]["split5"]["change"]["ff"], -9)
        for label, field, value in (("four-plain", "native", "B"), ("four-plain", "status", PASS),
                                    ("split5-plain", "status", "FAIL"), ("four-plain", "projection", self.proof),
                                    ("four-address", "projection_logs", {}), ("four-address", "projection", {}),
                                    *(("four-plain", k, {}) for k in ("replay", "equivalence", "lockstep"))):
            changed = deepcopy(records)
            changed[label][field] = value
            with self.subTest(label=label, field=field), self.assertRaises(ValueError):
                self.audit(changed)
        for label in records:
            changed = dict(records)
            data = changed.pop(label)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                self.audit(changed)
            with self.assertRaisesRegex(ValueError, "mislabeled"):
                self.audit(dict(changed, renamed=data))
        for label, field in (("four-prove", "summary"), ("four-bmc", "witnesses"), ("split5-cover", "witnesses")):
            changed = deepcopy(records)
            changed["four-address"]["projection_logs"][label][field].clear()
            with self.subTest(label=label), self.assertRaises(ValueError):
                self.audit(changed)


if __name__ == "__main__":
    unittest.main()
