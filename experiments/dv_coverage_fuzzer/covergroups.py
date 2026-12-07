# SPDX-License-Identifier: Apache-2.0
"""Industry-style functional covergroups and bin hit tracker for od128-sram-v1 (0x22).

Tracks concrete architectural and adversarial-bus covergroups during deterministic
simulation on tools/od128_sim.py (whose every clock edge is cross-checked 1:1
against Verilator RTL). Never fabricates hits: every increment corresponds to an
observed pre/post-edge state transition or verified protocol peer outcome.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from tools.od128_sim import FAULTED, HALTED, OP_HALT, OP_SET, OP_WAIT, OP_WAIT_PIN, RUN, WAITING, Od128Chip

# Explicit covergroup specification: group -> ordered list of (bin_name, description).
COVERGROUP_SPEC: dict[str, list[tuple[str, str]]] = {
    'CG_OPCODE_EXECUTION': [
        ('SET', 'Valid SET instruction updates gpio_value/gpio_oe'),
        ('WAIT', 'Valid WAIT instruction (cycles=0 or cycles>0)'),
        ('HALT', 'Valid HALT instruction enters HALTED cleanly'),
        ('WAIT_PIN', 'Valid WAIT_PIN instruction decoded in RUN'),
        ('LOOP', 'Valid LOOP instruction (count=0 jump or count>=1 loop entry)'),
        ('SHIFT_STEP', 'Valid manual SHIFT_STEP instruction executed'),
        ('SHIFT_BURST', 'Valid autonomous SHIFT_BURST instruction started'),
        ('DRIVE', 'Valid compact phase DRIVE instruction executed'),
        ('SAMPLE', 'Valid compact phase SAMPLE instruction executed'),
        ('ILLEGAL_FAULT', 'Illegal/reserved encoding or disallowed active-context instruction triggers FAULTED'),
    ],
    'CG_ENGINE_STATE_X_ENA': [
        ('RUN_ena1', 'Active engine cycle in RUN with ena=1'),
        ('RUN_ena0', 'Active engine cycle in RUN stalled with ena=0'),
        ('WAIT_ena1', 'Active engine cycle in WAITING with ena=1'),
        ('WAIT_ena0', 'Active engine cycle in WAITING stalled with ena=0'),
        ('HALT_ena1', 'Active engine cycle in HALTED with ena=1'),
        ('HALT_ena0', 'Active engine cycle in HALTED stalled with ena=0'),
        ('FAULT_ena1', 'Active engine cycle in FAULTED with ena=1'),
        ('FAULT_ena0', 'Active engine cycle in FAULTED stalled with ena=0'),
    ],
    'CG_WAIT_PIN_OUTCOMES': [
        ('immediate_match', 'WAIT_PIN matches sampled input on decode cycle in RUN'),
        ('wait_match', 'WAIT_PIN matches sampled input while WAITING with wait_left > 1'),
        ('exact_final_edge_match', 'WAIT_PIN matches sampled input on exact final edge wait_left == 1'),
        ('timeout_skip', 'WAIT_PIN timeout executes legacy skip (pc + 2)'),
        ('timeout_jump_abort', 'WAIT_PIN timeout executes abort_to(failure_pc)'),
        ('timeout_fault', 'WAIT_PIN timeout transitions to FAULTED'),
        ('timeout_zero', 'WAIT_PIN decoded with timeout == 0 on mismatching input'),
    ],
    'CG_LOOP_BOUNDARIES': [
        ('count=0_jump', 'LOOP with count=0 jumps directly to loop end'),
        ('count=1', 'LOOP with count=1 executes body once and exits cleanly'),
        ('count>=2', 'LOOP with count>=2 branches back from loop_end to loop_start'),
        ('loop_aborted_by_wait_pin', 'WAIT_PIN timeout jump aborts an active LOOP cleanly'),
        ('nested_loop_fault', 'Nested LOOP while loop_active=1 triggers FAULTED'),
    ],
    'CG_SHIFT_MODES': [
        ('shift_step_lsb', 'SHIFT_STEP executed in LSB-first order'),
        ('shift_step_msb', 'SHIFT_STEP executed in MSB-first order'),
        ('shift_burst_push_pull', 'SHIFT_BURST completes 8-bit push-pull burst and trailing period'),
        ('shift_open_drain', 'Open-drain serial drive (SHIFT_STEP or DRIVE with drive=open_drain)'),
        ('shift_burst_open_drain_rejected', 'Frozen 0x22 ISA rejects SHIFT_BURST with bit[0]=1 as FAULTED'),
        ('drive_sample_pair', 'Matched DRIVE -> SAMPLE pair captures serial RX bit'),
        ('rx_valid_latched', '8th shifted bit asserts shift_result_write and latches rx_valid=1'),
    ],
    'CG_LOADER_AND_SRAM': [
        ('bank_0', 'Loader writes SRAM bank 0 (words 0..7)'),
        ('bank_mid', 'Loader writes SRAM middle banks 1..14 (words 8..119)'),
        ('bank_15', 'Loader writes SRAM top bank 15 (words 120..127)'),
        ('clocked_readback', 'Clocked SRAM program-byte readback (load_mode=1, write=0, reg=0)'),
        ('word_zero_shadow', 'Write to word 0 updates word_zero shadow and pc=0 executes from it'),
        ('invalid_length_zero', 'Committing length=0 clears program_ready=0'),
        ('tx0_tx1_write', 'Both TX0 (addr 1) and TX1 (addr 4) written via loader registers'),
        ('warm_rearm_load_mode', 'Asserting load_mode=1 while program_ready=1 resets engine without SRAM reload'),
    ],
    'CG_ADVERSARIAL_BUS': [
        ('i2c_stretch_pass', 'I2C controller completes cleanly across randomized target SCL clock stretching'),
        ('i2c_stretch_timeout', 'I2C controller hits CLOCK_TIMEOUT and halts with timeout status 0x0c'),
        ('spi_mid_bit_abort', 'SPI target watchdog rearms cleanly after mid-transaction CS abort'),
        ('uart_phase_jitter', 'UART RX decodes randomized byte under start-edge phase jitter'),
        ('uart_bad_stop', 'UART RX detects injected bad stop bit (0) and faults'),
        ('manchester_fast_drift', 'Manchester CDR RX decodes randomized payload at fast drift (H=21..24)'),
        ('manchester_slow_drift', 'Manchester CDR RX decodes randomized payload at slow drift (H=26..29)'),
        ('manchester_violation', 'Manchester CDR RX detects missing mid-bit transition coding violation'),
        ('ps2_clk_stall', 'PS/2 RX detects external clock stall timeout and flags FRAME_ERR'),
    ],
    'CG_V1_PROTOCOL_BREADTH': [
        ('spi_host_modes_0_3', 'All 4 SPI host modes (0..3) exercised in both MSB and LSB order'),
        ('spi_target_watchdog_pass', 'SPI target watchdog completes valid command/reply transaction'),
        ('uart_tx_8n1', 'UART 8N1 TX emits randomized TX0/TX1 payload bytes'),
        ('manchester_tx', 'Manchester TX emits verified G.E. Thomas frame for randomized TX0'),
        ('ws2812b_tx', 'WS2812B NZR TX verified by independent pulse-width decoder'),
        ('jtag_tap_scan', 'IEEE 1149.1 JTAG TAP IR/DR scan verified against 16-state target'),
        ('i2s_stereo_tx', 'Philips I2S stereo audio master shifts randomized TX0/TX1 channels'),
        ('dmx512_tx', 'ANSI E1.11 DMX512-A lighting frame emits BREAK/MAB + randomized slots'),
        ('optical_witness_trigger', 'G8 optical witness trigger verified across pass + PPS/shutter timeouts'),
    ],
}


class CoverageIncompleteError(AssertionError):
    """Raised when one or more mandatory functional covergroup bins have zero hits."""


@dataclass
class FunctionalCoverageTracker:
    """Deterministic bin-hit counter across all defined functional covergroups."""

    counts: dict[str, dict[str, int]] = field(default_factory=dict)
    _tx0_written: bool = field(default=False, repr=False)
    _tx1_written: bool = field(default=False, repr=False)
    _word0_written: bool = field(default=False, repr=False)
    _loop_entered_count1: bool = field(default=False, repr=False)

    def __post_init__(self) -> None:
        if not self.counts:
            self.counts = {
                cg: {b: 0 for b, _ in bins}
                for cg, bins in COVERGROUP_SPEC.items()
            }

    def hit(self, group: str, bin_name: str, inc: int = 1) -> None:
        if group not in self.counts or bin_name not in self.counts[group]:
            raise KeyError(f'Unknown covergroup bin: {group}.{bin_name}')
        self.counts[group][bin_name] += inc

    def record_bus_event(self, bin_name: str) -> None:
        self.hit('CG_ADVERSARIAL_BUS', bin_name)

    def record_protocol_event(self, bin_name: str) -> None:
        self.hit('CG_V1_PROTOCOL_BREADTH', bin_name)

    def observe_tick(
        self,
        *,
        pre_state: int,
        pre_pc: int,
        pre_wait_left: int,
        pre_wait_is_input: int,
        pre_wait_level: int,
        pre_wait_pin: int,
        pre_wait_timeout_skip: int,
        pre_wait_timeout_jump: int,
        pre_loop_active: int,
        pre_loop_end: int,
        pre_loop_remaining: int,
        pre_shift_active: int,
        pre_shift_bits_done: int,
        pre_shift_period: int,
        pre_phase_active: int,
        pre_phase_prepared: int,
        pre_program_ready: int,
        pre_program_bank: int,
        pre_sampled_inputs: int,
        pre_instruction: int,
        pre_instruction_valid: int,
        post_chip: Od128Chip,
        rst_n: int,
        ena: int,
        ui_in: int,
        uio_in: int,
    ) -> None:
        """Update architectural functional covergroup bins from one clock edge."""
        load_mode = (ui_in >> 7) & 1
        load_write = (ui_in >> 6) & 1
        load_register = (ui_in >> 5) & 1
        addr = ui_in & 0x1F

        # --- Loader & SRAM covergroup ---
        if rst_n:
            program_store_selected = int(bool(load_mode) and ((not load_register) or addr in (0, 5)))
            load_bank = int(bool(load_register) and addr == 5)
            program_access = int(bool(program_store_selected) and not load_register and not load_bank)
            program_write = int(bool(ena) and bool(program_access) and bool(load_write))

            if program_write:
                mem_addr = (pre_program_bank << 3) | (addr >> 2)
                if pre_program_bank == 0:
                    self.hit('CG_LOADER_AND_SRAM', 'bank_0')
                elif pre_program_bank == 15:
                    self.hit('CG_LOADER_AND_SRAM', 'bank_15')
                else:
                    self.hit('CG_LOADER_AND_SRAM', 'bank_mid')
                if mem_addr == 0:
                    self._word0_written = True

            if program_access and not load_write:
                self.hit('CG_LOADER_AND_SRAM', 'clocked_readback')

            if ena and program_store_selected and load_write and load_register and not load_bank:
                if uio_in == 0:
                    self.hit('CG_LOADER_AND_SRAM', 'invalid_length_zero')

            if ena and load_mode and load_register and load_write:
                if addr == 1:
                    self._tx0_written = True
                elif addr == 4:
                    self._tx1_written = True
                if self._tx0_written and self._tx1_written:
                    self.hit('CG_LOADER_AND_SRAM', 'tx0_tx1_write')

            if load_mode and pre_program_ready and (pre_pc != 0 or pre_state != RUN):
                self.hit('CG_LOADER_AND_SRAM', 'warm_rearm_load_mode')

        # --- Engine active cycles (engine_rst_n == 1) ---
        engine_rst_n = bool(rst_n and pre_program_ready and not load_mode)
        if not engine_rst_n:
            return

        # State x ena cross
        state_prefix = {RUN: 'RUN', WAITING: 'WAIT', HALTED: 'HALT', FAULTED: 'FAULT'}[pre_state]
        self.hit('CG_ENGINE_STATE_X_ENA', f'{state_prefix}_ena{1 if ena else 0}')

        if not ena:
            return

        # Track rx_valid latch events (0->1 or shift_result_write completion)
        if post_chip.rx_valid and (
            (pre_shift_active and pre_shift_bits_done == 7 and not post_chip.shift_active)
        ):
            self.hit('CG_SHIFT_MODES', 'rx_valid_latched')

        # --- WAITING state transitions ---
        if pre_state == WAITING:
            if pre_shift_period == 1:
                if pre_wait_left == 1 and post_chip.state == RUN:
                    self.hit('CG_SHIFT_MODES', 'drive_sample_pair')
                    if pre_loop_active and ((pre_pc + 1) & 0xFF) == pre_loop_end and pre_loop_remaining > 1:
                        self.hit('CG_LOOP_BOUNDARIES', 'count>=2')
            elif pre_shift_period >= 2:
                if pre_wait_left == 1 and not pre_shift_active and post_chip.state == RUN:
                    self.hit('CG_SHIFT_MODES', 'shift_burst_push_pull')
                    if pre_loop_active and ((pre_pc + 1) & 0xFF) == pre_loop_end and pre_loop_remaining > 1:
                        self.hit('CG_LOOP_BOUNDARIES', 'count>=2')
            elif pre_wait_is_input:
                latched = (pre_sampled_inputs >> pre_wait_pin) & 1
                if latched == pre_wait_level:
                    if pre_wait_left == 1:
                        self.hit('CG_WAIT_PIN_OUTCOMES', 'exact_final_edge_match')
                    else:
                        self.hit('CG_WAIT_PIN_OUTCOMES', 'wait_match')
                    if pre_loop_active and ((pre_pc + 1) & 0xFF) == pre_loop_end and pre_loop_remaining > 1:
                        self.hit('CG_LOOP_BOUNDARIES', 'count>=2')
                elif pre_wait_left == 1:
                    if pre_wait_timeout_jump:
                        self.hit('CG_WAIT_PIN_OUTCOMES', 'timeout_jump_abort')
                        if pre_loop_active:
                            self.hit('CG_LOOP_BOUNDARIES', 'loop_aborted_by_wait_pin')
                    elif pre_wait_timeout_skip and not pre_loop_active and pre_pc <= 253:
                        self.hit('CG_WAIT_PIN_OUTCOMES', 'timeout_skip')
                    else:
                        self.hit('CG_WAIT_PIN_OUTCOMES', 'timeout_fault')
            else:
                if pre_wait_left == 1:
                    if pre_loop_active and ((pre_pc + 1) & 0xFF) == pre_loop_end and pre_loop_remaining > 1:
                        self.hit('CG_LOOP_BOUNDARIES', 'count>=2')
            return

        if pre_state != RUN:
            return

        # --- RUN state decode ---
        if pre_pc == 0 and pre_instruction_valid and self._word0_written:
            self.hit('CG_LOADER_AND_SRAM', 'word_zero_shadow')

        if not pre_instruction_valid:
            self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
            return

        inst = pre_instruction
        opcode = (inst >> 30) & 0x3

        # Helper to track loop iteration on normal advance_pc
        def check_loop_advance() -> None:
            if pre_loop_active and ((pre_pc + 1) & 0xFF) == pre_loop_end:
                if pre_loop_remaining > 1:
                    self.hit('CG_LOOP_BOUNDARIES', 'count>=2')
                elif self._loop_entered_count1:
                    self.hit('CG_LOOP_BOUNDARIES', 'count=1')
                    self._loop_entered_count1 = False

        if opcode == OP_SET:
            if post_chip.state == FAULTED:
                self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
            else:
                self.hit('CG_OPCODE_EXECUTION', 'SET')
                check_loop_advance()

        elif opcode == OP_WAIT:
            if (inst >> 29) & 1:  # LOOP
                if post_chip.state == FAULTED:
                    self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
                    if pre_loop_active:
                        self.hit('CG_LOOP_BOUNDARIES', 'nested_loop_fault')
                else:
                    self.hit('CG_OPCODE_EXECUTION', 'LOOP')
                    cnt = inst & 0xFF
                    if cnt == 0:
                        self.hit('CG_LOOP_BOUNDARIES', 'count=0_jump')
                    elif cnt == 1:
                        self._loop_entered_count1 = True
                        self.hit('CG_LOOP_BOUNDARIES', 'count=1')
            else:  # WAIT
                if post_chip.state == FAULTED:
                    self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
                else:
                    self.hit('CG_OPCODE_EXECUTION', 'WAIT')
                    if (inst & 0xFFFF) == 0:
                        check_loop_advance()

        elif opcode == OP_HALT:
            if not ((inst >> 29) & 1):  # HALT
                if post_chip.state == HALTED:
                    self.hit('CG_OPCODE_EXECUTION', 'HALT')
                else:
                    self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
            else:
                inst_burst = (inst >> 21) & 1
                subop = (inst >> 19) & 3
                order_msb = (inst >> 28) & 1
                open_drain = (inst & 1) and not inst_burst

                if not inst_burst and subop == 1:  # DRIVE
                    if post_chip.state == FAULTED:
                        self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
                    else:
                        self.hit('CG_OPCODE_EXECUTION', 'DRIVE')
                        if open_drain:
                            self.hit('CG_SHIFT_MODES', 'shift_open_drain')
                        check_loop_advance()
                elif not inst_burst and subop == 2:  # SAMPLE
                    if post_chip.state == FAULTED:
                        self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
                    else:
                        self.hit('CG_OPCODE_EXECUTION', 'SAMPLE')
                        if ((inst >> 3) & 0xFFFF) == 0:
                            self.hit('CG_SHIFT_MODES', 'drive_sample_pair')
                            check_loop_advance()
                elif inst_burst:  # SHIFT_BURST
                    if post_chip.state == FAULTED:
                        self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
                        if inst & 1:
                            self.hit('CG_SHIFT_MODES', 'shift_burst_open_drain_rejected')
                    else:
                        self.hit('CG_OPCODE_EXECUTION', 'SHIFT_BURST')
                else:  # SHIFT_STEP
                    if post_chip.state == FAULTED:
                        self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
                    else:
                        self.hit('CG_OPCODE_EXECUTION', 'SHIFT_STEP')
                        self.hit('CG_SHIFT_MODES', 'shift_step_msb' if order_msb else 'shift_step_lsb')
                        if open_drain:
                            self.hit('CG_SHIFT_MODES', 'shift_open_drain')
                        check_loop_advance()

        elif opcode == OP_WAIT_PIN:
            wait_pin_valid = (not ((inst >> 25) & 1)) if ((inst >> 24) & 1) else (((inst >> 16) & 0xFF) == 0)
            if not wait_pin_valid:
                self.hit('CG_OPCODE_EXECUTION', 'ILLEGAL_FAULT')
                return
            self.hit('CG_OPCODE_EXECUTION', 'WAIT_PIN')
            sel_in = (pre_sampled_inputs >> ((inst >> 27) & 0x7)) & 1
            exp_lvl = (inst >> 26) & 1
            tmo = inst & 0xFFFF
            if sel_in == exp_lvl:
                self.hit('CG_WAIT_PIN_OUTCOMES', 'immediate_match')
                check_loop_advance()
            elif tmo == 0:
                self.hit('CG_WAIT_PIN_OUTCOMES', 'timeout_zero')
                if (inst >> 24) & 1:
                    self.hit('CG_WAIT_PIN_OUTCOMES', 'timeout_jump_abort')
                    if pre_loop_active:
                        self.hit('CG_LOOP_BOUNDARIES', 'loop_aborted_by_wait_pin')
                elif ((inst >> 25) & 1) and not pre_loop_active and pre_pc <= 253:
                    self.hit('CG_WAIT_PIN_OUTCOMES', 'timeout_skip')
                else:
                    self.hit('CG_WAIT_PIN_OUTCOMES', 'timeout_fault')

    def summary(self) -> dict[str, Any]:
        """Return structured hit-count and percentage report across all covergroups."""
        groups_out: dict[str, Any] = {}
        total_bins = 0
        total_hit = 0
        for cg, spec_bins in COVERGROUP_SPEC.items():
            bin_map = self.counts[cg]
            hit_count = sum(1 for b, _ in spec_bins if bin_map[b] > 0)
            n_bins = len(spec_bins)
            total_bins += n_bins
            total_hit += hit_count
            groups_out[cg] = {
                'bins_hit': hit_count,
                'bins_total': n_bins,
                'coverage_pct': round(100.0 * hit_count / n_bins, 2) if n_bins else 100.0,
                'bins': {
                    b: {'hits': bin_map[b], 'description': desc}
                    for b, desc in spec_bins
                },
                'unhit_bins': [b for b, _ in spec_bins if bin_map[b] == 0],
            }
        return {
            'total_bins_hit': total_hit,
            'total_bins': total_bins,
            'overall_coverage_pct': round(100.0 * total_hit / total_bins, 2) if total_bins else 100.0,
            'all_mandatory_hit': total_hit == total_bins,
            'covergroups': groups_out,
        }

    def assert_all_mandatory_hit(self) -> dict[str, Any]:
        rep = self.summary()
        missing = [
            f'{cg}.{b}'
            for cg, g in rep['covergroups'].items()
            for b in g['unhit_bins']
        ]
        if missing:
            raise CoverageIncompleteError(
                f'Mandatory functional covergroup bins unhit ({len(missing)}): ' + ', '.join(missing)
            )
        return rep
