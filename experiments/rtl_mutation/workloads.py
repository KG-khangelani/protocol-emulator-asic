# SPDX-License-Identifier: Apache-2.0
"""Golden vector generator for Layer 1 (directed) and Layer 2 (40-seed fuzzer).

Uses tools/od128_sim.py as the single-source cycle-exact reference model to emit
64-bit hex vectors consumed by tb_vector_replay.v under Icarus Verilog (vvp).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import random
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.assembler import assemble, load_plan
from tools.od128_sim import FAULTED, HALTED, Od128Chip

COMB_REG_PROBES: tuple[int, ...] = (0x61, 0x62, 0x63, 0x64, 0x65, 0x66, 0x67)


def pack_vector(
    *,
    case_id: int,
    op_comb: int,
    rst_n: int,
    ena: int,
    check_en: int,
    ui_in: int,
    uio_in: int,
    exp_uo: int,
    exp_uio: int,
    exp_oe: int,
    case_edge: int,
) -> str:
    word = (
        ((case_id & 0xFF) << 56)
        | ((op_comb & 1) << 55)
        | ((rst_n & 1) << 54)
        | ((ena & 1) << 53)
        | ((check_en & 1) << 52)
        | ((ui_in & 0xFF) << 44)
        | ((uio_in & 0xFF) << 36)
        | ((exp_uo & 0xFF) << 28)
        | ((exp_uio & 0xFF) << 20)
        | ((exp_oe & 0xFF) << 12)
        | (case_edge & 0xFFF)
    )
    return f"{word:016x}"


class VectorStream:
    """Records clocked edges and combinational probes from a persistent Od128Chip."""

    def __init__(self) -> None:
        self.chip = Od128Chip()
        self.vectors: list[str] = []
        self.cases: list[dict[str, Any]] = []
        self._cur_case_id: int = -1
        self._cur_case: dict[str, Any] | None = None
        self._case_edge: int = 0

    def begin_case(self, name: str) -> int:
        if self._cur_case is not None:
            self._cur_case["end_vec"] = len(self.vectors)
        self._cur_case_id += 1
        if self._cur_case_id > 255:
            raise ValueError("VectorStream supports at most 256 cases")
        self._case_edge = 0
        self._cur_case = {
            "case_id": self._cur_case_id,
            "name": name,
            "start_vec": len(self.vectors),
            "end_vec": len(self.vectors),
            "clock_edges": 0,
            "comb_probes": 0,
        }
        self.cases.append(self._cur_case)
        return self._cur_case_id

    def finish(self) -> None:
        if self._cur_case is not None:
            self._cur_case["end_vec"] = len(self.vectors)

    def tick(
        self,
        *,
        rst_n: int = 1,
        ena: int = 1,
        ui_in: int = 0,
        uio_in: int = 0,
        check_en: int = 1,
    ) -> dict[str, int]:
        assert self._cur_case is not None
        out = self.chip.tick(rst_n=rst_n, ena=ena, ui_in=ui_in, uio_in=uio_in)
        self.vectors.append(
            pack_vector(
                case_id=self._cur_case_id,
                op_comb=0,
                rst_n=rst_n,
                ena=ena,
                check_en=check_en,
                ui_in=ui_in,
                uio_in=uio_in,
                exp_uo=out["uo_out"],
                exp_uio=out["uio_out"],
                exp_oe=out["uio_oe"],
                case_edge=self._case_edge,
            )
        )
        self._case_edge += 1
        self._cur_case["clock_edges"] += 1
        return out

    def probe_comb(self, ui_in: int) -> dict[str, int]:
        assert self._cur_case is not None
        out = self.chip.outputs(ui_in)
        self.vectors.append(
            pack_vector(
                case_id=self._cur_case_id,
                op_comb=1,
                rst_n=1,
                ena=1,
                check_en=1,
                ui_in=ui_in,
                uio_in=0,
                exp_uo=out["uo_out"],
                exp_uio=out["uio_out"],
                exp_oe=out["uio_oe"],
                case_edge=self._case_edge,
            )
        )
        self._cur_case["comb_probes"] += 1
        return out

    def probe_runtime_regs(self, restore_ui_in: int = 0x00) -> None:
        for reg_sel in COMB_REG_PROBES:
            self.probe_comb(reg_sel)
        self.probe_comb(restore_ui_in)

    def load_image(
        self,
        image: dict[str, Any],
        *,
        payloads: dict[str, int] | None = None,
        idle_inputs: int | None = None,
    ) -> None:
        plan = load_plan(image, payloads=payloads, idle_inputs=idle_inputs)
        for st in plan["steps"]:
            out = self.tick(
                rst_n=st["rst_n"],
                ena=st["ena"],
                ui_in=st["ui_in"],
                uio_in=st["uio_in"],
            )
            actual = {k: out[k] for k in st["expected"]}
            if actual != st["expected"]:
                raise RuntimeError(f"load_image mismatch: expected {st['expected']} got {actual}")

    def load_raw_words(
        self,
        words: list[int],
        *,
        tx0: int = 0,
        tx1: int = 0,
        idle_inputs: int = 0,
        commit_len: int | None = None,
        sample_readback: bool = True,
    ) -> None:
        self.tick(rst_n=0, ena=0, ui_in=0x00, uio_in=0x00)
        binary = b"".join((w & 0xFFFFFFFF).to_bytes(4, "little") for w in words)
        for offset, byte in enumerate(binary):
            if offset % 32 == 0:
                self.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32)
            self.tick(rst_n=1, ena=1, ui_in=0xC0 | (offset % 32), uio_in=byte)
        if sample_readback and binary:
            step = max(1, len(binary) // 16)
            for offset in range(0, len(binary), step):
                self.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32)
                self.tick(rst_n=1, ena=0, ui_in=0x80 | (offset % 32), uio_in=0x00)
        length = len(words) if commit_len is None else commit_len
        self.tick(rst_n=1, ena=1, ui_in=0xE0, uio_in=length & 0xFF)
        self.tick(rst_n=1, ena=1, ui_in=0xE1, uio_in=tx0 & 0xFF)
        self.tick(rst_n=1, ena=1, ui_in=0xE4, uio_in=tx1 & 0xFF)
        self.tick(rst_n=1, ena=0, ui_in=0x00, uio_in=idle_inputs & 0xFF)
        self.tick(rst_n=1, ena=0, ui_in=0x00, uio_in=idle_inputs & 0xFF)

    def write_hex(self, path: Path) -> dict[str, Any]:
        self.finish()
        path.parent.mkdir(parents=True, exist_ok=True)
        body = ("\n".join(self.vectors) + "\n").encode("utf-8")
        path.write_bytes(body)
        return {
            "vector_file": path.name,
            "vector_count": len(self.vectors),
            "clock_edges": sum(c["clock_edges"] for c in self.cases),
            "comb_probes": sum(c["comb_probes"] for c in self.cases),
            "sha256": hashlib.sha256(body).hexdigest(),
            "case_count": len(self.cases),
            "cases": self.cases,
        }


def _add_layer1_loader_case(stream: VectorStream) -> None:
    stream.begin_case("loader_bank_wordzero_id_reset")
    # Reset + interface ID checks via both runtime readout (0x67) and load readout (0xA7)
    stream.tick(rst_n=0, ena=0, ui_in=0x00, uio_in=0x00)
    assert stream.probe_comb(0x67)["uo_out"] == 0x22
    assert stream.probe_comb(0xA7)["uio_out"] == 0x22
    stream.probe_comb(0x00)

    # Multi-bank write + readback across banks 0, 1, 2, 15 (checks bank bits & byte lanes)
    bank_words = {
        0: (0, 0x00FF_FFA5),  # SET mask=0xFF oe=0xFF value=0xA5
        1: (0, 0x1122_3344),
        2: (1, 0x5566_7788),
        15: (7, 0xAABB_CCDD),
    }
    for bank, (word_off, word_val) in bank_words.items():
        stream.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=bank)
        raw = word_val.to_bytes(4, "little")
        for lane, b in enumerate(raw):
            stream.tick(rst_n=1, ena=1, ui_in=0xC0 | (word_off * 4 + lane), uio_in=b)
    # Write HALT at bank 0 word 1
    stream.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=0)
    for lane, b in enumerate((0x8000_0000).to_bytes(4, "little")):
        stream.tick(rst_n=1, ena=1, ui_in=0xC0 | (4 + lane), uio_in=b)

    # Read back all 4 lanes of every written word across banks 0, 1, 2, 15
    for bank, (word_off, word_val) in bank_words.items():
        stream.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=bank)
        expected_bytes = word_val.to_bytes(4, "little")
        for lane, exp_b in enumerate(expected_bytes):
            out = stream.tick(rst_n=1, ena=0, ui_in=0x80 | (word_off * 4 + lane), uio_in=0x00)
            assert out["uio_out"] == exp_b, f"bank {bank} lane {lane}: {out['uio_out']:#x} != {exp_b:#x}"

    # Invalid length commits: 0 and 129 must leave program_ready=0
    stream.tick(rst_n=1, ena=1, ui_in=0xE0, uio_in=0)
    assert stream.chip.program_ready == 0
    stream.tick(rst_n=1, ena=1, ui_in=0xE0, uio_in=129)
    assert stream.chip.program_ready == 0

    # Valid commit length=2, write TX0 & TX1, verify TX0/TX1 readback
    stream.tick(rst_n=1, ena=1, ui_in=0xE0, uio_in=2)
    assert stream.chip.program_ready == 1
    stream.tick(rst_n=1, ena=1, ui_in=0xE1, uio_in=0x3C)
    stream.tick(rst_n=1, ena=1, ui_in=0xE4, uio_in=0xC3)
    out_tx0 = stream.tick(rst_n=1, ena=1, ui_in=0xA1, uio_in=0x00)
    out_tx1 = stream.tick(rst_n=1, ena=1, ui_in=0xA4, uio_in=0x00)
    assert out_tx0["uio_out"] == 0x3C and out_tx1["uio_out"] == 0xC3

    # Read bank 15 byte 31 while load_mode=1 (leaves read_address=127 != 0, also verifies engine_rst_n=0!)
    stream.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=15)
    stream.tick(rst_n=1, ena=1, ui_in=0xE0, uio_in=2)  # re-commit after bank select
    stream.tick(rst_n=1, ena=1, ui_in=0x9F, uio_in=0x00)  # clocked read addr=7 (bank 0 byte 31)
    stream.tick(rst_n=1, ena=1, ui_in=0x9F, uio_in=0x00)  # stay in load_mode=1 with ena=1
    assert stream.chip.pc == 0 and stream.chip.gpio_value == 0

    # Enter runtime: word_zero must immediately execute SET 0xA5, then prefetch word 1 (HALT)
    stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
    assert stream.chip.gpio_value == 0xA5 and stream.chip.pc == 1
    stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
    assert stream.chip.state == HALTED
    stream.probe_runtime_regs(0x00)

    # Assert rst_n=0 and verify stale SRAM bytes in bank 0 word 1 read back as 0x00 (word_valid cleared!)
    stream.tick(rst_n=0, ena=0, ui_in=0x00, uio_in=0xFF)
    for lane in range(4):
        out = stream.tick(rst_n=1, ena=0, ui_in=0x80 | (4 + lane), uio_in=0x00)
        assert out["uio_out"] == 0x00


def _add_layer1_uart_case(stream: VectorStream) -> None:
    stream.begin_case("uart_tx_dual_payload")
    img = assemble((ROOT / "programs/od128-sram-v1/uart_tx.asm").read_text(encoding="utf-8"))
    stream.load_image(img)
    halted_seen = 0
    for cyc in range(12000):
        ena = 0 if 50 <= cyc < 55 else 1
        stream.tick(rst_n=1, ena=ena, ui_in=0x00, uio_in=img["idle_inputs"])
        if stream.chip.state == HALTED:
            halted_seen += 1
            if halted_seen >= 8:
                break
    assert stream.chip.state == HALTED
    stream.probe_runtime_regs(0x00)


def _add_layer1_spi_case(stream: VectorStream, name: str, rel: str, miso_byte: int, msb_first: bool) -> None:
    stream.begin_case(name)
    img = assemble((ROOT / rel).read_text(encoding="utf-8"))
    stream.load_image(img)
    # Feed time-varying MISO on bit 1 tied to bit progress (shift_bits_done)
    halted_seen = 0
    for _ in range(1200):
        bit_idx = stream.chip.shift_bits_done
        miso_bit = (miso_byte >> (7 - bit_idx)) & 1 if msb_first else (miso_byte >> bit_idx) & 1
        uio_in = (miso_bit << 1)
        stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=uio_in)
        if stream.chip.state == HALTED:
            halted_seen += 1
            if halted_seen in (1, 5):
                stream.probe_runtime_regs(0x00)
            if halted_seen >= 6:
                break
    assert stream.chip.state == HALTED
    assert stream.chip.rx_valid == 1
    assert stream.chip.rx_result == miso_byte, f"{name}: rx={stream.chip.rx_result:#x} != {miso_byte:#x}"


def _add_layer1_i2c_case(stream: VectorStream) -> None:
    stream.begin_case("i2c_write_open_drain")
    img = assemble((ROOT / "programs/od128-sram-v1/i2c_write.asm").read_text(encoding="utf-8"))
    stream.load_image(img)
    # Pull-up open-drain bus model: SCL(bit0) & SDA(bit1) idle high unless driven low.
    # Acknowledge both bytes by pulling SDA low during the two ACK check windows (pc 13..18, 27..32).
    halted_seen = 0
    pad_in = img["idle_inputs"]
    for _ in range(15000):
        out = stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=pad_in)
        scl = 0 if (out["uio_oe"] & 0x01) else 1
        ack_phase = (13 <= stream.chip.pc <= 18) or (27 <= stream.chip.pc <= 32)
        sda = 0 if ((out["uio_oe"] & 0x02) or ack_phase) else 1
        pad_in = (sda << 1) | scl
        if stream.chip.state == HALTED:
            halted_seen += 1
            if halted_seen >= 6:
                break
    assert stream.chip.state == HALTED
    assert (stream.chip.gpio_value & 0x1C) == 0x04, f"I2C did not finish with ACK marker: {stream.chip.gpio_value:#x}"
    stream.probe_runtime_regs(0x00)


def _add_layer1_ws2812b_case(stream: VectorStream) -> None:
    stream.begin_case("ws2812b_tx_nzr")
    img = assemble((ROOT / "experiments/protocol_pack/ws2812b_tx.asm").read_text(encoding="utf-8"))
    stream.load_image(img)
    halted_seen = 0
    for _ in range(4500):
        stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=img["idle_inputs"])
        if stream.chip.state == HALTED:
            halted_seen += 1
            if halted_seen >= 6:
                break
    assert stream.chip.state == HALTED
    stream.probe_runtime_regs(0x00)


def _add_layer1_manchester_case(stream: VectorStream) -> None:
    stream.begin_case("manchester_tx_self_sense")
    img = assemble((ROOT / "experiments/manchester/manchester_tx.asm").read_text(encoding="utf-8"))
    stream.load_image(img)
    pad_in = img["idle_inputs"]
    halted_seen = 0
    for _ in range(1000):
        out = stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=pad_in)
        pad_in = (out["uio_out"] & out["uio_oe"]) | (img["idle_inputs"] & ~out["uio_oe"] & 0xFF)
        if stream.chip.state == HALTED:
            halted_seen += 1
            if halted_seen >= 6:
                break
    assert stream.chip.state == HALTED
    stream.probe_runtime_regs(0x00)


def _add_layer1_waitpin_loop_abort_case(stream: VectorStream) -> None:
    stream.begin_case("wait_pin_final_edge_skip_jump_abort")
    asm = """
.target od128-sram-v1
.data TX0 0xa5
.data TX1 0x3c
.idle 0x00

entry:
    ; 1. Mid-shift WAIT_PIN(timeout=0, on_timeout=skip) must preserve shift_active
    DRIVE tx=0 rx=1 order=msb mask=0x04 value=0x00
    WAIT_PIN pin=2 level=1 timeout=0 on_timeout=skip
    SET mask=0x80 value=0x80 oe=0x80
    SAMPLE tx=0 rx=1 order=msb delay=0

    ; 2. WAIT_PIN(timeout=3) where pin 2 rises on exact final cycle (wait_left==1)
    WAIT_PIN pin=2 level=1 timeout=3 on_timeout=abort_land

    ; 3. LOOP(count=0) must forward-jump over sentinel SET
    LOOP count=0 end=after_skip_loop
    SET mask=0x40 value=0x40 oe=0x40
after_skip_loop:

    ; 4. Counted LOOP(count=3) toggling pin 4
    LOOP count=3 end=after_cnt_loop
    SET mask=0x10 value=0x10 oe=0x10
    SET mask=0x10 value=0x00 oe=0x10
after_cnt_loop:

    ; 5. Active LOOP + active SHIFT aborted by WAIT_PIN(on_timeout=label) -> must clear both so HALT succeeds!
    LOOP count=4 end=never_reach
    DRIVE tx=0 rx=1 order=msb mask=0x04 value=0x04
    WAIT_PIN pin=3 level=1 timeout=2 on_timeout=abort_land
    SET mask=0x20 value=0x20 oe=0x20
never_reach:
    SET mask=0x20 value=0x20 oe=0x20
abort_land:
    SET mask=0x08 value=0x08 oe=0x08
    HALT
"""
    img = assemble(asm)
    stream.load_image(img)

    # Track exact occurrence of all 3 critical micro-architectural events
    saw_midshift_skip = False
    saw_final_edge_match = False
    saw_abort_with_loop_and_shift = False
    pin2_countdown: int | None = None
    halted_seen = 0

    for _ in range(120):
        # Detect mid-shift skip at pc == 1 while shift_active == 1
        if stream.chip.pc == 1 and stream.chip.shift_active == 1:
            saw_midshift_skip = True

        # For WAIT_PIN(timeout=3) at pc == 4:
        # Cycle A (pc==4, state==RUN): enters WAITING with wait_left=3
        # Cycle B (wait_left=3 -> 2): drive uio_in[2]=1 here -> enters metastability_stage
        # Cycle C (wait_left=2 -> 1): sampled_inputs[2] becomes 1 after edge C!
        # Cycle D (wait_left==1): latched_input == 1 on the exact final wait cycle!
        uio_in = 0x02  # keep rx pin 1 = 1
        if stream.chip.pc == 4 and stream.chip.state == 0 and pin2_countdown is None:
            pin2_countdown = 1
        elif pin2_countdown is not None:
            if pin2_countdown == 1:
                uio_in |= 0x04  # enters metastability_stage on wait_left=3 edge
                pin2_countdown = 2
            elif pin2_countdown == 2:
                uio_in |= 0x04  # enters sampled_inputs on wait_left=2 edge
                pin2_countdown = 3
            else:
                uio_in |= 0x04

        if (
            stream.chip.state == 1
            and stream.chip.wait_is_input == 1
            and stream.chip.wait_left == 1
            and ((stream.chip.sampled_inputs >> stream.chip.wait_pin) & 1) == stream.chip.wait_level
        ):
            saw_final_edge_match = True

        if (
            stream.chip.state == 1
            and stream.chip.wait_is_input == 1
            and stream.chip.wait_left == 1
            and stream.chip.wait_timeout_jump == 1
            and stream.chip.loop_active == 1
            and stream.chip.shift_active == 1
            and ((stream.chip.sampled_inputs >> stream.chip.wait_pin) & 1) != stream.chip.wait_level
        ):
            saw_abort_with_loop_and_shift = True

        stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=uio_in)
        if stream.chip.state == HALTED:
            halted_seen += 1
            if halted_seen >= 6:
                break

    assert saw_midshift_skip, "Directed case did not hit mid-shift WAIT_PIN skip"
    assert saw_final_edge_match, "Directed case did not hit WAIT_PIN final-edge match (wait_left==1)"
    assert saw_abort_with_loop_and_shift, "Directed case did not hit WAIT_PIN jump abort from loop+shift"
    assert stream.chip.state == HALTED, f"Expected HALTED, got state={stream.chip.state}"
    assert (stream.chip.gpio_value & 0xC8) == 0x08, f"Unexpected sentinel/marker GPIO: {stream.chip.gpio_value:#x}"
    stream.probe_runtime_regs(0x00)


def _add_layer1_ena_rst_illegal_case(stream: VectorStream) -> None:
    stream.begin_case("ena_freeze_rst_gpio_illegal_fault")
    # Sub-part 1: SET distinct value=0x5A / oe=0xF0, ena=0 freeze, HALT stickiness, mid-flight rst_n=0
    words_ok = [
        0x00FF_F05A,  # SET mask=0xFF oe=0xF0 value=0x5A
        0x4000_0004,  # WAIT cycles=4
        0x8000_0000,  # HALT
    ]
    stream.load_raw_words(words_ok, tx0=0x12, tx1=0x34, idle_inputs=0x00)
    stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)  # executes SET
    assert stream.chip.gpio_value == 0x5A and stream.chip.gpio_oe == 0xF0
    for _ in range(3):
        stream.tick(rst_n=1, ena=0, ui_in=0x00, uio_in=0x00)  # ena=0 freeze in Run
    stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)  # enters WAIT(4)
    for _ in range(3):
        stream.tick(rst_n=1, ena=0, ui_in=0x00, uio_in=0x00)  # ena=0 freeze in Waiting
    for _ in range(10):
        stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
    assert stream.chip.state == HALTED
    # Mid-flight synchronous reset while gpio_value=0x5A, gpio_oe=0xF0
    out_rst = stream.tick(rst_n=0, ena=1, ui_in=0x00, uio_in=0xFF)
    assert out_rst["uio_out"] == 0x00 and out_rst["uio_oe"] == 0x00

    # Sub-part 2: Illegal SET with nonzero reserved bits [29:24] must enter FAULT
    words_illegal = [
        0x01FF_FF55,  # opcode=00 (SET), bit 24 set -> illegal!
        0x8000_0000,  # HALT (must never execute)
    ]
    stream.load_raw_words(words_illegal, tx0=0x00, tx1=0x00, idle_inputs=0x00)
    for _ in range(5):
        stream.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=0x00)
    assert stream.chip.state == FAULTED
    stream.probe_runtime_regs(0x00)


def generate_layer1(out_hex: Path) -> dict[str, Any]:
    """Generate Layer 1 directed protocol & loader golden vectors."""
    stream = VectorStream()
    _add_layer1_loader_case(stream)
    _add_layer1_uart_case(stream)
    _add_layer1_spi_case(stream, "spi_mode0_msb_rx", "programs/od128-sram-v1/spi_mode0_msb.asm", 0xC5, True)
    _add_layer1_spi_case(stream, "spi_mode3_lsb_rx", "programs/od128-sram-v1/spi_mode3_lsb.asm", 0xA3, False)
    _add_layer1_i2c_case(stream)
    _add_layer1_ws2812b_case(stream)
    _add_layer1_manchester_case(stream)
    _add_layer1_waitpin_loop_abort_case(stream)
    _add_layer1_ena_rst_illegal_case(stream)
    return stream.write_hex(out_hex)


def _gen_random_word(rng: random.Random, pc: int, length: int) -> int:
    """Constrained-random full-ISA instruction generator spanning all 9 opcodes + illegals."""
    kind = rng.randrange(13)
    if kind == 0:  # SET
        return (rng.randrange(256) << 16) | (rng.randrange(256) << 8) | rng.randrange(256)
    if kind == 1:  # WAIT (0..6)
        return 0x4000_0000 | rng.randrange(7)
    if kind == 2:  # HALT
        return 0x8000_0000
    if kind == 3:  # LOOP (count 0..3)
        max_body = min(31, max(1, length - pc - 2))
        body = rng.randint(1, max_body) if pc + 2 < length else 1
        count = rng.choice([0, 0, 1, 2, 3])
        return 0x6000_0000 | (body << 24) | count
    if kind == 4:  # WAIT_PIN fault/skip/jump
        pin = rng.randrange(8)
        lvl = rng.randrange(2)
        tmo = rng.randrange(5)
        mode = rng.randrange(3)
        w = 0xC000_0000 | (pin << 27) | (lvl << 26) | tmo
        if mode == 1:
            w |= 1 << 25
        elif mode == 2:
            dest = rng.randrange(max(1, length))
            w |= (1 << 24) | (dest << 16)
        return w
    if kind == 5:  # SHIFT_STEP
        tx = rng.randrange(8)
        rx = (tx + rng.randint(1, 7)) % 8
        return (
            0xA000_0000
            | (rng.randrange(2) << 28)
            | (tx << 25)
            | (rx << 22)
            | (rng.randrange(2) << 1)
            | rng.randrange(2)
        )
    if kind == 6:  # SHIFT_BURST (period 2..5)
        tx = rng.randrange(8)
        rx = (tx + rng.randint(1, 7)) % 8
        period = rng.randint(2, 5)
        return 0xA000_0000 | (rng.randrange(2) << 28) | (tx << 25) | (rx << 22) | (1 << 21) | (period << 5)
    if kind == 7:  # DRIVE + aux
        tx = rng.randrange(8)
        rx = (tx + rng.randint(1, 7)) % 8
        aux_mask = rng.randrange(256) & ~((1 << tx) | (1 << rx))
        aux_val = rng.randrange(256)
        return (
            0xA000_0000
            | (rng.randrange(2) << 28)
            | (tx << 25)
            | (rx << 22)
            | (1 << 19)
            | (aux_mask << 11)
            | (aux_val << 3)
            | (rng.randrange(2) << 1)
            | rng.randrange(2)
        )
    if kind == 8:  # SAMPLE (delay 0..4)
        tx = rng.randrange(8)
        rx = (tx + rng.randint(1, 7)) % 8
        delay = rng.randrange(5)
        return 0xA000_0000 | (rng.randrange(2) << 28) | (tx << 25) | (rx << 22) | (2 << 19) | (delay << 3)
    if kind == 9:  # Matched DRIVE on pin 0/1
        aux_mask = rng.randrange(256) & ~0x03
        return (
            0xA000_0000
            | (1 << 28)
            | (0 << 25)
            | (1 << 22)
            | (1 << 19)
            | (aux_mask << 11)
            | (rng.randrange(256) << 3)
            | rng.randrange(4)
        )
    if kind == 10:  # Matched SAMPLE on pin 0/1
        return 0xA000_0000 | (1 << 28) | (0 << 25) | (1 << 22) | (2 << 19) | (rng.randrange(4) << 3)
    if kind == 11:  # Illegal SET with nonzero reserved bits [29:24]
        return (rng.randint(1, 63) << 24) | rng.randrange(1 << 24)
    return rng.getrandbits(32)


def _gen_structured_random_program(rng: random.Random, variant: int) -> list[int]:
    """Constrained-random stateful ISA kernels hitting deep multi-cycle sequences."""
    tx = rng.randrange(8)
    rx = (tx + rng.randint(1, 7)) % 8
    order = rng.randrange(2)
    od = rng.randrange(2)
    slot = rng.randrange(2)
    aux_pin = next(p for p in range(8) if p not in (tx, rx))
    aux_mask = 1 << aux_pin
    wait_pin = next(p for p in range(8) if p not in (tx, rx, aux_pin))
    words: list[int] = []

    if variant % 3 == 0:
        # Randomized 8-bit DRIVE/SAMPLE loop with optional open_drain + TX1 + HALT
        delay = rng.randint(0, 3)
        drive_w = (
            0xA000_0000
            | (order << 28)
            | (tx << 25)
            | (rx << 22)
            | (1 << 19)
            | (aux_mask << 11)
            | (0 << 3)
            | (slot << 1)
            | od
        )
        sample_w = 0xA000_0000 | (order << 28) | (tx << 25) | (rx << 22) | (2 << 19) | (delay << 3)
        set_clk = (aux_mask << 16) | (aux_mask << 8) | aux_mask
        words.extend(
            [
                0x6000_0000 | (3 << 24) | 8,  # LOOP count=8 body=3
                drive_w,
                set_clk,
                sample_w,
                0x4000_0000 | rng.randint(2, 5),  # WAIT
                0x8000_0000,  # HALT
            ]
        )
    elif variant % 3 == 1:
        # Randomized SHIFT_BURST dual-slot TX0/TX1 + WAIT_PIN skip mid-shift + LOOP(0)
        period = rng.randint(2, 4)
        burst_w = 0xA000_0000 | (order << 28) | (tx << 25) | (rx << 22) | (1 << 21) | (period << 5)
        drive_w = 0xA000_0000 | (order << 28) | (tx << 25) | (rx << 22) | (1 << 19) | (slot << 1) | od
        sample_w = 0xA000_0000 | (order << 28) | (tx << 25) | (rx << 22) | (2 << 19)
        skip_w = 0xC000_0000 | (wait_pin << 27) | (1 << 26) | (1 << 25)  # timeout=0 skip
        words.extend(
            [
                0x6000_0000 | (1 << 24) | 2,  # LOOP count=2 body=1
                burst_w,
                drive_w,
                skip_w,
                (aux_mask << 16) | (aux_mask << 8) | aux_mask,
                sample_w,
                0x6000_0000 | (1 << 24) | 0,  # LOOP count=0 skip next
                (aux_mask << 16) | (aux_mask << 8) | aux_mask,
                0xC000_0000 | (wait_pin << 27) | (1 << 26) | (1 << 24) | (10 << 16) | 1,  # abort to pc 10
                (aux_mask << 16) | (aux_mask << 8) | 0,
                0x8000_0000,  # pc 10: HALT
            ]
        )
    else:
        # Randomized WAIT_PIN timeout/match boundary + abort from active LOOP + SHIFT
        tmo = rng.randint(2, 4)
        drive_w = 0xA000_0000 | (order << 28) | (tx << 25) | (rx << 22) | (1 << 19) | (slot << 1) | od
        words.extend(
            [
                0xC000_0000 | (wait_pin << 27) | (1 << 26) | (1 << 24) | (6 << 16) | tmo,
                0x6000_0000 | (3 << 24) | 3,  # LOOP count=3 body=3
                drive_w,
                0xC000_0000 | (wait_pin << 27) | (0 << 26) | (1 << 24) | (6 << 16) | 2,
                (aux_mask << 16) | (aux_mask << 8) | aux_mask,
                0x4000_0002,
                0x8000_0000,  # pc 6: HALT
            ]
        )
    return words


def generate_layer2(out_hex: Path, *, seed: int = 0x20261207, num_programs: int = 40) -> dict[str, Any]:
    """Generate Layer 2 40-seed constrained-random full-ISA differential fuzzer vectors."""
    rng = random.Random(seed)
    stream = VectorStream()

    for prog_idx in range(num_programs):
        stream.begin_case(f"fuzz_seed_{prog_idx:02d}")
        # Reset edge; on every 4th seed probe stale SRAM byte before rewriting to catch word_valid leaks
        stream.tick(rst_n=0, ena=0, ui_in=0x00, uio_in=rng.randrange(256))
        if prog_idx > 0 and prog_idx % 4 == 0:
            stream.tick(rst_n=1, ena=0, ui_in=0x84, uio_in=0x00)

        if prog_idx < 30:
            length = (
                rng.choice([1, 4, 8, 12, 16, 24, 33, 48, 64])
                if prog_idx < 12
                else rng.randint(4, 28)
            )
            words = [_gen_random_word(rng, pc, length) for pc in range(length)]
        else:
            words = _gen_structured_random_program(rng, prog_idx - 30)
            length = len(words)

        binary = b"".join((w & 0xFFFFFFFF).to_bytes(4, "little") for w in words)
        for offset, byte in enumerate(binary):
            if offset % 32 == 0:
                stream.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32)
            stream.tick(rst_n=1, ena=1, ui_in=0xC0 | (offset % 32), uio_in=byte)

        # Sampled readback across banks
        rb_step = max(1, len(binary) // 12)
        for offset in range(0, len(binary), rb_step):
            stream.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=offset // 32)
            stream.tick(rst_n=1, ena=0, ui_in=0x80 | (offset % 32), uio_in=0x00)

        # Commit length (include invalid 0 and 129 commits on selected seeds!)
        if prog_idx == 7:
            commit_len = 0
        elif prog_idx == 15:
            commit_len = 129
        else:
            commit_len = length
        stream.tick(rst_n=1, ena=1, ui_in=0xE0, uio_in=commit_len)
        stream.tick(rst_n=1, ena=1, ui_in=0xE1, uio_in=rng.randint(1, 254))
        stream.tick(rst_n=1, ena=1, ui_in=0xE4, uio_in=rng.randint(1, 254))
        stream.tick(rst_n=1, ena=0, ui_in=0x00, uio_in=rng.randrange(256))
        stream.tick(rst_n=1, ena=0, ui_in=0x00, uio_in=rng.randrange(256))

        # Execute 100 runtime edges with freezes, warm rearms, mid-run resets, and comb reg checks
        for step in range(100):
            if step == 65 and (prog_idx % 5 == 0):
                # Warm rearm: load_mode=1 write TX0 without reloading SRAM
                stream.tick(rst_n=1, ena=1, ui_in=0xE1, uio_in=rng.randint(1, 254))
                continue
            if step == 85 and (prog_idx % 7 == 0):
                # Mid-flight synchronous reset with random uio_in
                stream.tick(rst_n=0, ena=rng.randrange(2), ui_in=0x00, uio_in=rng.randrange(256))
                continue
            ena = 0 if rng.randrange(9) == 0 else 1
            if prog_idx >= 30 and (prog_idx - 30) % 3 == 2 and step in (2, 3):
                # Synchronize pin toggle right near WAIT_PIN timeout expiry boundary
                uio_in = 0xFF
            else:
                uio_in = rng.randrange(256)
            stream.tick(rst_n=1, ena=ena, ui_in=0x00, uio_in=uio_in)
            if step in (19, 49, 79, 99):
                stream.probe_runtime_regs(0x00)

    meta = stream.write_hex(out_hex)
    meta["seed"] = f"0x{seed:08x}"
    meta["num_programs"] = num_programs
    return meta


if __name__ == "__main__":
    tmp = ROOT / "build/rtl_mutation/selftest_vectors"
    m1 = generate_layer1(tmp / "layer1.hex")
    m2 = generate_layer2(tmp / "layer2.hex")
    print(
        json.dumps(
            {
                "layer1": {k: m1[k] for k in ("vector_count", "clock_edges", "comb_probes", "case_count", "sha256")},
                "layer2": {k: m2[k] for k in ("vector_count", "clock_edges", "comb_probes", "case_count", "sha256")},
            },
            indent=2,
        )
    )
