# SPDX-License-Identifier: Apache-2.0
"""Check compact pin streams and parser sensitivity without invoking HDL tools."""
from contextlib import redirect_stdout
from functools import cache
from hashlib import sha256
from io import StringIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.arrival import run as arrival, stimulus
from experiments.eight_pins import run as eight
from experiments.interleaved import run as interleaved
from experiments.single_tick import campaign, run as pulse


# The text stream binds all ordered inputs, padding, cutoffs and loader
# outputs. Names are not serialized, so bind their order independently.
FIXTURES = {
    (33, "short"): ("first deadline no-pulse late straddle adjacent early-stop last-first "
                    "first-next all-carries all-ones blind held readback disconnected",
                    "e84f5af8a6b0ff5e3cb3631b115822de07389b4e440ec4f4f56eb027be41437a"),
    (33, "long"): ("final absent actual-carry actual-miss straight-final",
                   "76a1fe5e3964af8f94ba81f9d5b8d51099b3bd824e08a0745a6bf19015b38350"),
    (34, "short"): ("zero skew alias before-wrap wrap miss",
                    "ea585273632ca287025395127659169e956dca16df09a0e6eae379c4e6fff8c9"),
    (34, "long"): ("final", "5586c66758d45d7c41f8fa27093170e79f86b102188c32c84942f6c6252a0975"),
    (35, "short"): ("zero skew prior one-miss scan update old-count medium-miss "
                    "medium-capture next-count wrap after",
                    "793661cb46e0eb935260a4efb826b9b63fed618892330d97fa8b89e950b3d69f"),
    (35, "long"): ("actual-scan actual-set slow-carry final",
                   "f07f889bc3bb6cc84a25756cffe6704d2ab6f80ecb810267e70ef7e6fdab19cf"),
    (37, "short"): ("first skew one two repeat late-only last-gap held wrap",
                    "ac57666634347900d38671c571350473dcc5e2f2b3bda8e1f333946d82deca4c"),
    (37, "long"): ("last medium-gap slow-gap absent",
                   "409a08f446fb0479b6e5c405464cf8ca6d0d197f313c1411dd8081a3c9c7c343"),
    (38, "short"): ("first-gap first-held skew one three four repeat late-only carry last-gap "
                    "wrap wrap-zero wrap-first",
                    "c749827c7e7551f0b87453c6d0ed59c4f93e5a3b5eaaf7ba5719ae93da4351a2"),
    (38, "long"): ("last first-gap medium-gap slow-gap slow-miss-eight slow-hit-nine absent",
                   "cd91cf4bbddf575e7772db5e0ee8f88bb58fb53ef6c5cb5010fe01b8302f0248"),
}


class File:
    """The command stub reads the same bytes as the production digest check."""

    def write_bytes(self, data):
        self.data = data

    def read_bytes(self):
        return self.data

    def read_text(self, encoding):
        return self.data.decode(encoding)


class Directory(dict):
    def __truediv__(self, name):
        return self.setdefault(name, File())


@cache
def inputs(goal):
    if goal in (33, 34):
        images = stimulus.programs("window" if goal == 33 else "exact")
        tables = {k: stimulus.layout(p) for k, p in images.items()}
        cases = (stimulus.window_cases if goal == 33 else stimulus.exact_cases)(tables)
        interpret = stimulus.interpret
    elif goal == 35:
        fw = interleaved.firmware
        images = dict(second=fw.second(), short=fw.short(), **fw.programs())
        tables = {k: interleaved.decode.layout(p) for k, p in images.items()}
        cases, interpret = interleaved.cases(tables), interleaved.interpret
    else:
        runner = {37: pulse, 38: eight}[goal]
        images = runner.decode.programs()
        cases, tables, interpret = runner.CASES, runner.decode, campaign.interpret
    return images, stimulus.boot_rows(images), cases, tables, interpret


def observed(trial, name, table):
    """Resolve actual pulse intervals without Trial.predictions or decode.expected."""
    onset = trial.onset+(trial.skew if name == "phase63" else 0)
    intervals = [(onset, onset+trial.width)]
    if trial.second >= 0:
        intervals.append((trial.second, trial.second+1))
    for start, stop in intervals:
        sample = table.sample(start)
        if sample is not None and sample < stop:
            # The first successful raw sample enters HALT three edges later.
            pc, count = table.lookup(sample)
            return sample+3, pc, count << 2
    if table.wrap:
        return -1, -1, 0
    # On the two different finite tails count the last comparator or
    # the six final comparisons before the overflow HALT.
    halt = table.period+(3 if table.overflow[0] == 127 else 8)
    if halt > trial.last:
        return -1, -1, 0
    pc, count = table.overflow
    return halt, pc, count << 2


def fixture(goal, part):
    """Render the expected records for parser tests. No simulator is run here."""
    _, loads, groups, tables, interpret = inputs(goal)
    group = groups[part]
    stream, lines = File(), []
    if goal <= 35:
        job = stimulus.pack(stream, group, tables, loads, interpret)
        for i, trial in enumerate(group):
            for lane, d in enumerate(trial.lanes):
                # In G35 the still-running medium counter has reached 1 at
                # the end of this short prefix. G34 has wrapped to 0.
                gpio = d.count << 2 if d.pc >= 0 else (4 if goal == 35 else 0)
                lines.append(f"READ {i} {lane} {d.pc} {gpio} {d.mask}")
        lines.append(f"CHECKED {job['lanes']} {len(group)} {job['clocks']}")
    else:
        job = campaign.encode(stream, group, loads, tables)
        predictions = {}
        for i, trial in enumerate(group):
            rows = []
            for lane, name in enumerate(("phase63", "medium", "slow")):
                mask = (0, 28 if goal == 37 else 12, 252)[lane]
                tick, pc, gpio = observed(trial, name, tables.tables()[name])
                rows.append((tick, pc, gpio, mask))
                lines.append(f"READ {i} {lane} {tick} {pc} {gpio} {mask}")
            predictions[trial.name] = interpret(trial, rows, tables)
        if part == "short":
            job["observations"] = predictions
        lines.append(f"CHECKED {len(group)} {job['clocks']}")
    return stream.data, job, lines


def replay(goal, part, stream, job, lines, *, alter=None):
    """Exercise the real parsers, stubbing only the external simulation."""
    _, _, groups, tables, interpret = inputs(goal)
    if goal <= 35:
        return arrival.parse(lines, groups[part], tables, job, interpret)
    folder = Directory()
    path = folder / (part+".txt")
    path.write_bytes(stream)

    def supply_log(cmd, out, label, timeout):
        if alter == "during":
            path.write_bytes(stream+b"\n")
        (out / (label+".log")).write_bytes("\n".join(lines).encode("ascii"))

    with patch.object(campaign, "run_cmd", side_effect=supply_log), redirect_stdout(StringIO()):
        return campaign.replay(folder, part, "verilated", job, groups, tables)


def change(lines, index, position, delta=1):
    result = list(lines)
    fields = result[index].split()
    fields[position] = str(int(fields[position])+delta)
    result[index] = " ".join(fields)
    return result


class ArrivalPublicTests(unittest.TestCase):
    def test_registered_sources(self):
        common = {"tools/assembler.py", "tools/od128_sim.py", "experiments/arrival/arrival.sv",
                  "experiments/arrival/rules.sv", "experiments/arrival/stimulus.py"}
        for runner, spec in ((arrival, "arrival"), (interleaved, "interleaved"),
                             (pulse, "single-tick"), (eight, "eight-pins")):
            bound = runner.sources()
            self.assertTrue(common <= bound.keys())
            self.assertIn("docs/specs/"+spec+".md", bound)
            folder = Path(runner.__file__).parent.relative_to(ROOT)
            for filename in ("run.py", "decode.py", "certificate.py"):
                self.assertIn((folder/filename).as_posix(), bound)
            compiler = Path(interleaved.__file__).parent.relative_to(ROOT) if runner is pulse else folder
            self.assertIn((compiler/"firmware.py").as_posix(), bound)
            if runner in (pulse, eight):
                for filename in ("campaign.py", "bank.sv", "successors.sv"):
                    self.assertIn("experiments/single_tick/"+filename, bound)
            for name, fingerprint in bound.items():
                self.assertEqual(fingerprint, sha256((ROOT/name).read_bytes()).hexdigest(), name)

    def test_loader_byte_order_and_ownership(self):
        for goal in (33, 34, 35, 37, 38):
            images, loads, *_ = inputs(goal)
            for key, program in images.items():
                binary = b"".join(int(w, 16).to_bytes(4, "little") for w in program.image["words"])
                rows = [bytes.fromhex(word) for word in loads[key]]
                self.assertEqual(rows[0], bytes(6))
                self.assertEqual(rows[1].hex(), "026700220000")
                self.assertEqual([r.hex() for r in rows[-2:]], ["020000200000"]*2)
                self.assertEqual(len(rows), 10+2*(len(binary)+(len(binary)+31)//32))
                writes, reads = bytearray(), bytearray()
                for flags, ui, pads, status, value, oe in rows:
                    if 0xc0 <= ui < 0xe0:
                        self.assertEqual((flags, ui, oe), (3, 0xc0+len(writes) % 32, 0))
                        writes.append(pads)
                    if 0x80 <= ui < 0xa0:
                        self.assertEqual((flags, ui, oe), (2, 0x80+len(reads) % 32, 255))
                        reads.append(value)
                self.assertEqual(writes, binary)
                self.assertEqual(reads, binary)

    def test_fixtures_and_alignment(self):
        for (goal, part), (names, signature) in FIXTURES.items():
            with self.subTest(goal=goal, part=part):
                _, loads, groups, tables, _ = inputs(goal)
                stream, job, lines = fixture(goal, part)
                labels = [trial.name for trial in groups[part]]
                self.assertEqual(labels, names.split())
                self.assertEqual(len(set(labels)), len(labels))
                self.assertEqual(sha256(stream).hexdigest(), signature)
                self.assertEqual(job["input_sha256"], signature)
                cursor = iter(stream.decode("ascii").splitlines())
                clocks = 0
                for trial in groups[part]:
                    header = [int(v) for v in next(cursor).split()]
                    size = header[0]
                    if goal <= 35:
                        copies = [lane.program for lane in trial.lanes]
                        self.assertEqual(header[1:], [trial.idle, trial.last])
                        for lane in trial.lanes:
                            self.assertEqual(tuple(map(int, next(cursor).split())), lane[1:])
                        clocks += size+trial.idle+trial.last+10
                    else:
                        copies = list(tables.THREE)
                        self.assertEqual(header[1:], [trial.onset, trial.width, trial.skew,
                                                      trial.second, trial.last])
                        self.assertEqual(trial.full, part == "long")
                        if trial.full:
                            self.assertEqual(trial.last, 50_000_003 if goal == 37 else 50_000_008)
                        clocks += size+trial.last+16
                    self.assertEqual(size, max(len(loads[n]) for n in copies))
                    words = [next(cursor) for _ in range(size*len(copies))]
                    for lane, name in enumerate(copies):
                        pad = ["000000000000"]*(size-len(loads[name]))
                        self.assertEqual(words[lane::len(copies)], pad+loads[name])
                self.assertIsNone(next(cursor, None))
                self.assertEqual(clocks, job["clocks"])
                result = replay(goal, part, stream, job, lines)
                self.assertEqual(result["engine_edges"], len(copies)*clocks)

    def test_transcript_controls(self):
        for goal in (33, 34, 35, 37, 38):
            stream, job, lines = fixture(goal, "short")
            # Reject truncation, duplication, swapped IDs, changed PC,
            # value, direction, clock count, and an extra completion line.
            bad = [lines[1:], lines+[lines[-1]], lines[:-1], lines[:1]+lines,
                   [lines[1], lines[0], *lines[2:]], change(lines, 0, 1),
                   change(lines, 0, -3), change(lines, 0, -2, 4),
                   change(lines, 0, -1, 4), change(lines, -1, -1)]
            if goal >= 37:
                missing = next(i for i, row in enumerate(lines) if " -1 -1 " in row)
                bad.extend([change(lines, 0, 3), change(lines, missing, -2, 4)])
            for mutation, altered in enumerate(bad):
                with self.subTest(goal=goal, mutation=mutation), self.assertRaises(ValueError):
                    replay(goal, "short", stream, job, altered)

    def test_changed_stimulus_before_and_during_replay(self):
        for goal in (37, 38):
            stream, job, lines = fixture(goal, "long")
            with self.assertRaisesRegex(ValueError, "stimulus changed"):
                replay(goal, "long", stream+b"\n", job, lines)
            with self.assertRaisesRegex(ValueError, "incomplete bank"):
                replay(goal, "long", stream, job, lines, alter="during")

    def test_earlier_banks_check_stimulus_twice(self):
        # Exercise only the host's digest guards. Replace every external
        # command and stop at the first short trial on each altered input.
        for goal in (33, 34, 35):
            _, _, groups, tables, interpret = inputs(goal)
            stream, job, lines = fixture(goal, "short")
            folder = Directory()
            path = folder / "short.txt"

            def change_during_replay(cmd, out, label, timeout):
                (out / (label+".log")).write_bytes("\n".join(lines).encode("ascii"))
                path.write_bytes(stream+b"\n")

            with patch.object(arrival.proof, "run"), patch.object(arrival, "compile_system"), \
                    patch.object(arrival, "run_cmd", side_effect=change_during_replay) as launch:
                args = (folder, None, None, None, {"short": job}, groups, tables, interpret)
                path.write_bytes(stream+b"\n")
                with self.assertRaisesRegex(ValueError, "stimulus changed"):
                    arrival.hardware(*args)
                launch.assert_not_called()
                path.write_bytes(stream)
                with self.assertRaisesRegex(ValueError, "changed during replay"):
                    arrival.hardware(*args)
                launch.assert_called_once()

    def test_prefix_cannot_stand_in_for_deadline(self):
        for goal in (37, 38):
            for part in ("short", "long"):
                stream, job, lines = fixture(goal, part)
                reports = replay(goal, part, stream, job, lines)["observations"]
                if part == "short":
                    self.assertEqual(reports["repeat"]["codes"], reports["late-only"]["codes"])
                    self.assertNotEqual(reports["repeat"]["halt_edges"], reports["late-only"]["halt_edges"])
                    self.assertIsNone(reports["one"]["codes"]["medium"])
                    self.assertNotIn("latched_tick", reports["one"])
                    self.assertFalse(any("deadline_tick" in item for item in reports.values()))
                else:
                    self.assertEqual(reports["last"]["deadline_tick"], 49_999_999)
                    self.assertIsNone(reports["absent"]["deadline_tick"])
                    self.assertIsNotNone(reports["slow-gap"]["deadline_tick"])


if __name__ == "__main__":
    unittest.main()
