# SPDX-License-Identifier: Apache-2.0
"""Cycle-exact full-chip behavioral simulator for od128-sram-v1 (interface 0x22).

Models all five production Verilog modules (project.v, m1_program_store.v,
m1_data_store.v, m1_input_sync.v, m1_engine.v) using Python stdlib only, with
public-pin loading, VCD waveform export, and fast host execution without Docker.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.assembler import assemble, load_plan

RUN, WAITING, HALTED, FAULTED = 0, 1, 2, 3
OP_SET, OP_WAIT, OP_HALT, OP_WAIT_PIN = 0, 1, 2, 3
STATE_NAMES = {RUN: 'RUN', WAITING: 'WAITING', HALTED: 'HALTED', FAULTED: 'FAULTED'}


@dataclass
class Od128Chip:
    """Cycle-exact model of tt_um_khangelani_protocol_emulator (interface 0x22)."""
    # m1_program_store state
    sram: list[int] = field(default_factory=lambda: [0] * 256)
    memory_data: int = 0
    word_valid: int = 0
    word_zero: int = 0
    program_length: int = 0
    program_ready: int = 0
    program_bank: int = 0
    read_address: int = 0
    read_lane: int = 0
    read_present: int = 0

    # m1_data_store state
    tx_payload: int = 0
    tx_payload_alt: int = 0
    rx_result: int = 0
    rx_valid: int = 0

    # m1_input_sync state
    metastability_stage: int = 0
    sampled_inputs: int = 0

    # m1_engine state
    pc: int = 0
    state: int = RUN
    wait_left: int = 0
    gpio_value: int = 0
    gpio_oe: int = 0
    wait_is_input: int = 0
    wait_pin: int = 0
    wait_level: int = 0
    wait_timeout_skip: int = 0
    wait_timeout_jump: int = 0
    wait_failure_pc: int = 0
    loop_active: int = 0
    loop_start: int = 0
    loop_end: int = 0
    loop_remaining: int = 0
    shift_active: int = 0
    shift_bits_done: int = 0
    shift_msb_first: int = 0
    shift_tx_pin: int = 0
    shift_rx_pin: int = 0
    shift_tx_data: int = 0
    shift_rx_data: int = 0
    shift_period: int = 0
    shift_tx_slot: int = 0
    phase_active: int = 0
    phase_prepared: int = 0

    def _current_fetch(self) -> tuple[int, int]:
        if self.pc == 0:
            instruction = self.word_zero
        elif (self.pc & 0x80) == 0 and self.read_address == self.pc and self.read_present:
            instruction = self.memory_data
        else:
            instruction = 0
        valid = int(
            bool(self.program_ready)
            and self.pc < self.program_length
            and self.pc < 128
            and (self.pc == 0 or self.read_address == self.pc)
        )
        return instruction, valid

    def _engine_comb(self, engine_rst_n: int, ena: int) -> tuple[dict, int, int]:
        instruction, instruction_valid = self._current_fetch()
        opcode = (instruction >> 30) & 0x3
        set_valid = ((instruction >> 24) & 0x3F) == 0
        wait_valid = ((instruction >> 16) & 0x3FFF) == 0
        loop_body = (instruction >> 24) & 0x1F
        loop_valid = bool((instruction >> 29) & 1) and (loop_body != 0) and (((instruction >> 8) & 0xFFFF) == 0)
        loop_target_wide = self.pc + 1 + loop_body
        loop_target_valid = (loop_target_wide & 0x100) == 0
        halt_valid = (instruction & 0x3FFFFFFF) == 0

        inst_shift_burst = (instruction >> 21) & 1
        inst_shift_period = (instruction >> 5) & 0xFFFF
        shift_manual_valid = (not inst_shift_burst) and (((instruction >> 2) & 0x7FFFF) == 0)
        shift_burst_valid = bool(inst_shift_burst) and (inst_shift_period >= 2) and ((instruction & 0x1F) == 0)
        inst_tx_pin = (instruction >> 25) & 0x7
        inst_rx_pin = (instruction >> 22) & 0x7
        inst_order = (instruction >> 28) & 1
        shift_valid = bool((instruction >> 29) & 1) and (inst_tx_pin != inst_rx_pin) and (
            shift_manual_valid or shift_burst_valid
        )
        shift_config_matches = (
            inst_order == self.shift_msb_first
            and inst_tx_pin == self.shift_tx_pin
            and inst_rx_pin == self.shift_rx_pin
            and not inst_shift_burst
        )
        sel_order = self.shift_msb_first if self.shift_active else inst_order
        sel_tx_pin = self.shift_tx_pin if self.shift_active else inst_tx_pin
        sel_rx_pin = self.shift_rx_pin if self.shift_active else inst_rx_pin
        serial_open_drain = int((not inst_shift_burst) and bool(instruction & 1))
        sel_payload_alt = self.shift_tx_slot if inst_shift_burst else ((instruction >> 1) & 1)
        sel_payload = self.tx_payload_alt if sel_payload_alt else self.tx_payload
        if self.shift_active:
            sel_tx_bit = (self.shift_tx_data >> (7 if self.shift_msb_first else 0)) & 1
        else:
            sel_tx_bit = (sel_payload >> (7 if inst_order else 0)) & 1
        sel_rx_bit = (self.sampled_inputs >> sel_rx_pin) & 1
        tx_mask = 1 << sel_tx_pin
        rx_mask = 1 << sel_rx_pin
        rx_base = self.shift_rx_data if self.shift_active else 0
        if sel_order:
            rx_next = ((rx_base << 1) | sel_rx_bit) & 0xFF
        else:
            rx_next = ((sel_rx_bit << 7) | (rx_base >> 1)) & 0xFF

        wait_pin_valid = (not ((instruction >> 25) & 1)) if ((instruction >> 24) & 1) else (
            ((instruction >> 16) & 0xFF) == 0
        )
        selected_input = (self.sampled_inputs >> ((instruction >> 27) & 0x7)) & 1
        latched_input = (self.sampled_inputs >> self.wait_pin) & 1

        phase_drive_word = bool((instruction >> 29) & 1) and (not inst_shift_burst) and (((instruction >> 19) & 3) == 1)
        phase_sample_word = bool((instruction >> 29) & 1) and (not inst_shift_burst) and (((instruction >> 19) & 3) == 2)
        phase_aux_mask = (instruction >> 11) & 0xFF
        phase_aux_value = (instruction >> 3) & 0xFF
        phase_delay = (instruction >> 3) & 0xFFFF
        phase_pins_valid = inst_tx_pin != inst_rx_pin
        phase_drive_valid = (
            phase_drive_word
            and phase_pins_valid
            and ((instruction & 0x4) == 0)
            and ((phase_aux_mask & (tx_mask | rx_mask)) == 0)
            and (
                (not self.phase_active and not self.phase_prepared)
                if not self.shift_active
                else (bool(self.phase_active) and not self.phase_prepared and shift_config_matches)
            )
        )
        phase_sample_valid = (
            phase_sample_word
            and phase_pins_valid
            and ((instruction & 0x7) == 0)
            and bool(self.phase_active)
            and bool(self.phase_prepared)
            and bool(self.shift_active)
            and shift_config_matches
        )

        shift_result_write = int(
            bool(engine_rst_n)
            and bool(ena)
            and (
                (
                    self.state == RUN
                    and bool(instruction_valid)
                    and opcode == OP_HALT
                    and (
                        (
                            shift_valid
                            and not self.phase_active
                            and bool(self.shift_active)
                            and shift_config_matches
                            and self.shift_bits_done == 7
                        )
                        or (phase_sample_valid and phase_delay == 0 and self.shift_bits_done == 7)
                    )
                )
                or (
                    self.state == WAITING
                    and self.wait_left == 1
                    and bool(self.shift_active)
                    and self.shift_bits_done == 7
                    and (
                        (self.shift_period >= 2 and not self.phase_active)
                        or (self.shift_period == 1 and bool(self.phase_active) and bool(self.phase_prepared))
                    )
                )
            )
        )
        shift_result_data = rx_next if engine_rst_n else 0

        serial_drive_value = tx_mask if (sel_tx_bit and not serial_open_drain) else 0
        serial_drive_oe = tx_mask if ((not serial_open_drain) or (not sel_tx_bit)) else 0

        nxt = {
            'gpio_oe': self.gpio_oe,
            'gpio_value': self.gpio_value,
            'loop_active': self.loop_active,
            'loop_end': self.loop_end,
            'loop_remaining': self.loop_remaining,
            'loop_start': self.loop_start,
            'pc': self.pc,
            'phase_active': self.phase_active,
            'phase_prepared': self.phase_prepared,
            'shift_active': self.shift_active,
            'shift_bits_done': self.shift_bits_done,
            'shift_msb_first': self.shift_msb_first,
            'shift_period': self.shift_period,
            'shift_rx_data': self.shift_rx_data,
            'shift_rx_pin': self.shift_rx_pin,
            'shift_tx_data': self.shift_tx_data,
            'shift_tx_pin': self.shift_tx_pin,
            'shift_tx_slot': self.shift_tx_slot,
            'state': self.state,
            'wait_failure_pc': self.wait_failure_pc,
            'wait_is_input': self.wait_is_input,
            'wait_left': self.wait_left,
            'wait_level': self.wait_level,
            'wait_pin': self.wait_pin,
            'wait_timeout_jump': self.wait_timeout_jump,
            'wait_timeout_skip': self.wait_timeout_skip,
        }

        def abort_to(dest: int) -> None:
            nxt['pc'] = dest & 0xFF
            nxt['state'] = RUN
            nxt['wait_left'] = 0
            nxt['wait_is_input'] = 0
            nxt['wait_timeout_skip'] = 0
            nxt['wait_timeout_jump'] = 0
            nxt['wait_failure_pc'] = 0
            nxt['loop_active'] = 0
            nxt['loop_remaining'] = 0
            nxt['loop_start'] = 0
            nxt['loop_end'] = 0
            nxt['shift_active'] = 0
            nxt['shift_bits_done'] = 0
            nxt['shift_period'] = 0
            nxt['phase_active'] = 0
            nxt['phase_prepared'] = 0

        def advance_pc() -> None:
            if self.loop_active and ((self.pc + 1) & 0xFF) == self.loop_end:
                if self.loop_remaining > 1:
                    nxt['pc'] = self.loop_start
                    nxt['loop_remaining'] = (self.loop_remaining - 1) & 0xFF
                else:
                    nxt['pc'] = self.loop_end
                    nxt['loop_remaining'] = 0
                    nxt['loop_active'] = 0
            else:
                nxt['pc'] = (self.pc + 1) & 0xFF

        def capture_phase_sample() -> None:
            nxt['shift_rx_data'] = rx_next
            nxt['phase_prepared'] = 0
            if self.shift_bits_done == 7:
                nxt['shift_active'] = 0
                nxt['shift_bits_done'] = 0
                nxt['phase_active'] = 0
            else:
                nxt['shift_bits_done'] = (self.shift_bits_done + 1) & 0x7
            nxt['shift_period'] = 0
            nxt['wait_left'] = 0
            advance_pc()
            nxt['state'] = RUN

        if not engine_rst_n:
            for k in nxt:
                nxt[k] = 0
            nxt['state'] = RUN
        elif ena:
            if self.state in (HALTED, FAULTED):
                pass
            elif self.state == WAITING:
                if self.shift_period == 1:
                    if not self.phase_active or not self.phase_prepared or not self.shift_active:
                        nxt['state'] = FAULTED
                        nxt['wait_left'] = 0
                    elif self.wait_left > 1:
                        nxt['wait_left'] = self.wait_left - 1
                    else:
                        capture_phase_sample()
                elif self.shift_period >= 2:
                    if self.wait_left > 1:
                        nxt['wait_left'] = self.wait_left - 1
                    elif self.shift_active:
                        nxt['gpio_value'] = (self.gpio_value & ~tx_mask & 0xFF) | (tx_mask if sel_tx_bit else 0)
                        nxt['gpio_oe'] = ((self.gpio_oe | tx_mask) & ~rx_mask) & 0xFF
                        nxt['shift_rx_data'] = rx_next
                        nxt['shift_tx_data'] = (
                            ((self.shift_tx_data << 1) & 0xFF)
                            if self.shift_msb_first
                            else (self.shift_tx_data >> 1)
                        )
                        if self.shift_bits_done == 7:
                            nxt['shift_active'] = 0
                            nxt['shift_bits_done'] = 0
                            nxt['shift_tx_slot'] = self.shift_tx_slot ^ 1
                            nxt['wait_left'] = (self.shift_period - 1) & 0xFFFF
                        else:
                            nxt['shift_bits_done'] = (self.shift_bits_done + 1) & 0x7
                            nxt['wait_left'] = self.shift_period
                    else:
                        nxt['wait_left'] = 0
                        nxt['shift_period'] = 0
                        advance_pc()
                        nxt['state'] = RUN
                elif self.wait_is_input and (latched_input == self.wait_level):
                    nxt['wait_left'] = 0
                    advance_pc()
                    nxt['state'] = RUN
                    nxt['wait_is_input'] = 0
                elif self.wait_is_input and self.wait_left == 1:
                    nxt['wait_left'] = 0
                    nxt['wait_is_input'] = 0
                    if self.wait_timeout_jump:
                        abort_to(self.wait_failure_pc)
                    elif self.wait_timeout_skip and not self.loop_active and self.pc <= 253:
                        nxt['pc'] = (self.pc + 2) & 0xFF
                        nxt['state'] = RUN
                    else:
                        nxt['state'] = FAULTED
                elif self.wait_left > 1:
                    nxt['wait_left'] = self.wait_left - 1
                else:
                    nxt['wait_left'] = 0
                    advance_pc()
                    nxt['state'] = RUN
            else:  # RUN
                if not instruction_valid:
                    nxt['state'] = FAULTED
                    nxt['wait_left'] = 0
                elif opcode == OP_SET:
                    if not set_valid:
                        nxt['state'] = FAULTED
                        nxt['wait_left'] = 0
                    else:
                        m = (instruction >> 16) & 0xFF
                        e = (instruction >> 8) & 0xFF
                        v = instruction & 0xFF
                        nxt['gpio_value'] = ((self.gpio_value & ~m) | (v & m)) & 0xFF
                        nxt['gpio_oe'] = ((self.gpio_oe & ~m) | (e & m)) & 0xFF
                        advance_pc()
                        nxt['wait_left'] = 0
                elif opcode == OP_WAIT:
                    nxt['wait_is_input'] = 0
                    if (instruction >> 29) & 1:
                        if not loop_valid or not loop_target_valid or self.loop_active:
                            nxt['state'] = FAULTED
                            nxt['wait_left'] = 0
                        elif (instruction & 0xFF) == 0:
                            nxt['pc'] = loop_target_wide & 0xFF
                            nxt['wait_left'] = 0
                        else:
                            nxt['loop_active'] = 1
                            nxt['loop_start'] = (self.pc + 1) & 0xFF
                            nxt['loop_end'] = loop_target_wide & 0xFF
                            nxt['loop_remaining'] = instruction & 0xFF
                            nxt['pc'] = (self.pc + 1) & 0xFF
                            nxt['wait_left'] = 0
                    elif not wait_valid:
                        nxt['state'] = FAULTED
                        nxt['wait_left'] = 0
                    elif (instruction & 0xFFFF) == 0:
                        advance_pc()
                        nxt['wait_left'] = 0
                    else:
                        nxt['state'] = WAITING
                        nxt['wait_left'] = instruction & 0xFFFF
                elif opcode == OP_HALT:
                    nxt['wait_is_input'] = 0
                    nxt['wait_left'] = 0
                    if not ((instruction >> 29) & 1):
                        nxt['state'] = HALTED if (halt_valid and not self.loop_active and not self.shift_active) else FAULTED
                    elif phase_drive_word:
                        if not phase_drive_valid:
                            nxt['state'] = FAULTED
                        else:
                            nxt['gpio_value'] = (
                                (self.gpio_value & ~phase_aux_mask & ~tx_mask & 0xFF)
                                | (phase_aux_value & phase_aux_mask)
                                | serial_drive_value
                            ) & 0xFF
                            nxt['gpio_oe'] = (
                                ((self.gpio_oe | phase_aux_mask) & ~tx_mask & ~rx_mask & 0xFF)
                                | serial_drive_oe
                            ) & 0xFF
                            nxt['phase_active'] = 1
                            nxt['phase_prepared'] = 1
                            nxt['shift_period'] = 0
                            if not self.shift_active:
                                nxt['shift_active'] = 1
                                nxt['shift_bits_done'] = 0
                                nxt['shift_rx_data'] = 0
                                nxt['shift_msb_first'] = inst_order
                                nxt['shift_tx_pin'] = inst_tx_pin
                                nxt['shift_rx_pin'] = inst_rx_pin
                                nxt['shift_tx_data'] = (
                                    ((sel_payload << 1) & 0xFF) if inst_order else (sel_payload >> 1)
                                )
                            else:
                                nxt['shift_tx_data'] = (
                                    ((self.shift_tx_data << 1) & 0xFF)
                                    if self.shift_msb_first
                                    else (self.shift_tx_data >> 1)
                                )
                            advance_pc()
                    elif phase_sample_word:
                        if not phase_sample_valid:
                            nxt['state'] = FAULTED
                        elif phase_delay == 0:
                            capture_phase_sample()
                        else:
                            nxt['state'] = WAITING
                            nxt['wait_left'] = phase_delay
                            nxt['shift_period'] = 1
                    elif not shift_valid or self.phase_active or (self.shift_active and not shift_config_matches):
                        nxt['state'] = FAULTED
                    else:
                        nxt['gpio_value'] = ((self.gpio_value & ~tx_mask) | serial_drive_value) & 0xFF
                        nxt['gpio_oe'] = ((self.gpio_oe & ~tx_mask & ~rx_mask) | serial_drive_oe) & 0xFF
                        nxt['shift_rx_data'] = rx_next
                        if not self.shift_active:
                            nxt['shift_active'] = 1
                            nxt['shift_bits_done'] = 1
                            nxt['shift_msb_first'] = inst_order
                            nxt['shift_tx_pin'] = inst_tx_pin
                            nxt['shift_rx_pin'] = inst_rx_pin
                            nxt['shift_period'] = inst_shift_period if inst_shift_burst else 0
                            nxt['shift_tx_data'] = (
                                ((sel_payload << 1) & 0xFF) if inst_order else (sel_payload >> 1)
                            )
                        else:
                            nxt['shift_tx_data'] = (
                                ((self.shift_tx_data << 1) & 0xFF)
                                if self.shift_msb_first
                                else (self.shift_tx_data >> 1)
                            )
                            if self.shift_bits_done == 7:
                                nxt['shift_active'] = 0
                                nxt['shift_bits_done'] = 0
                            else:
                                nxt['shift_bits_done'] = (self.shift_bits_done + 1) & 0x7
                        if inst_shift_burst:
                            nxt['state'] = WAITING
                            nxt['wait_left'] = inst_shift_period
                        else:
                            advance_pc()
                elif opcode == OP_WAIT_PIN:
                    if not wait_pin_valid:
                        nxt['state'] = FAULTED
                        nxt['wait_left'] = 0
                    elif selected_input == ((instruction >> 26) & 1):
                        advance_pc()
                        nxt['wait_left'] = 0
                    elif (instruction & 0xFFFF) == 0:
                        nxt['wait_left'] = 0
                        if (instruction >> 24) & 1:
                            abort_to((instruction >> 16) & 0xFF)
                        elif ((instruction >> 25) & 1) and not self.loop_active and self.pc <= 253:
                            nxt['pc'] = (self.pc + 2) & 0xFF
                        else:
                            nxt['state'] = FAULTED
                    else:
                        nxt['state'] = WAITING
                        nxt['wait_left'] = instruction & 0xFFFF
                        nxt['wait_is_input'] = 1
                        nxt['wait_pin'] = (instruction >> 27) & 0x7
                        nxt['wait_level'] = (instruction >> 26) & 1
                        nxt['wait_timeout_skip'] = (instruction >> 25) & 1
                        nxt['wait_timeout_jump'] = (instruction >> 24) & 1
                        nxt['wait_failure_pc'] = (instruction >> 16) & 0xFF
        return nxt, shift_result_write, shift_result_data

    def outputs(self, ui_in: int) -> dict[str, int]:
        """Compute combinational public outputs (uo_out, uio_out, uio_oe) for given ui_in."""
        ui_in &= 0xFF
        load_mode = (ui_in >> 7) & 1
        load_write = (ui_in >> 6) & 1
        load_register = (ui_in >> 5) & 1
        addr = ui_in & 0x1F

        if addr == 1:
            reg_raw = self.tx_payload
        elif addr == 2:
            reg_raw = self.rx_result
        elif addr == 3:
            reg_raw = self.rx_valid & 1
        elif addr == 4:
            reg_raw = self.tx_payload_alt
        else:
            reg_raw = 0

        if addr == 5:
            reg_out = self.program_bank & 0xF
        elif addr == 6:
            reg_out = self.pc & 0xFF
        elif addr == 7:
            reg_out = 0x22
        else:
            reg_out = reg_raw

        read_word = self.memory_data if self.read_present else 0
        prog_out = self.program_length if load_register else ((read_word >> (self.read_lane * 8)) & 0xFF)
        loader_out = reg_out if (load_register and addr != 0) else prog_out

        uio_out = loader_out if load_mode else self.gpio_value
        uio_oe = (0x00 if load_write else 0xFF) if load_mode else self.gpio_oe
        runtime_read = (not load_mode) and bool(load_write) and bool(load_register)
        uo_out = reg_out if runtime_read else ((self.state << 6) | (self.program_ready << 5) | (self.pc & 0x1F))
        return {'uo_out': uo_out & 0xFF, 'uio_out': uio_out & 0xFF, 'uio_oe': uio_oe & 0xFF}

    def tick(self, *, rst_n: int = 1, ena: int = 1, ui_in: int = 0, uio_in: int = 0) -> dict[str, int]:
        """Execute one rising clock edge and return post-edge public outputs."""
        rst_n = 1 if rst_n else 0
        ena = 1 if ena else 0
        ui_in &= 0xFF
        uio_in &= 0xFF

        load_mode = (ui_in >> 7) & 1
        load_write = (ui_in >> 6) & 1
        load_register = (ui_in >> 5) & 1
        addr = ui_in & 0x1F

        engine_rst_n = int(bool(rst_n) and bool(self.program_ready) and not load_mode)
        program_store_selected = int(bool(load_mode) and ((not load_register) or addr in (0, 5)))
        data_store_selected = int(bool(load_mode) and bool(load_register))
        load_length = load_register
        load_bank = int(bool(load_register) and addr == 5)
        program_access = int(bool(program_store_selected) and not load_length and not load_bank)
        program_write = int(bool(rst_n) and bool(ena) and bool(program_access) and bool(load_write))

        # 1. Combinational next-state of m1_engine (supplies prefetch_pc & shift_result_write)
        eng_nxt, shift_result_write, shift_result_data = self._engine_comb(engine_rst_n, ena)
        prefetch_pc = eng_nxt['pc']
        memory_address = ((self.program_bank << 3) | (addr >> 2)) if program_access else prefetch_pc
        byte_shift = (addr & 3) * 8
        byte_mask = 0xFF << byte_shift
        write_mask = byte_mask if ((self.word_valid >> (memory_address & 0x7F)) & 1) else 0xFFFFFFFF
        write_data = uio_in << byte_shift

        # 2. Synchronous update of m1_input_sync
        if not rst_n:
            sync_meta_next, sync_samp_next = 0, 0
        else:
            sync_meta_next = uio_in
            sync_samp_next = self.metastability_stage

        # 3. Synchronous update of m1_data_store
        if not rst_n:
            tx0_next = tx1_next = rx_next = rxv_next = 0
        else:
            tx0_next, tx1_next, rx_next, rxv_next = self.tx_payload, self.tx_payload_alt, self.rx_result, self.rx_valid
            if shift_result_write:
                rx_next = shift_result_data & 0xFF
                rxv_next = 1
            if ena and data_store_selected and load_write and addr == 1:
                tx0_next = uio_in
                rxv_next = 0
            if ena and data_store_selected and load_write and addr == 4:
                tx1_next = uio_in
                rxv_next = 0

        # 4. Synchronous update of m1_program_store & RM_IHPSG13_1P_256x32 SRAM
        if not rst_n:
            wv_next = 0
            wz_next = 0
            plen_next = 0
            prdy_next = 0
            pbank_next = 0
            raddr_next = 0
            rlane_next = 0
            rpres_next = 0
            mdata_next = self.memory_data  # A_MEN=0 holds SRAM output
        else:
            if program_write:
                updated = (self.sram[memory_address] & ~write_mask) | (write_data & write_mask)
                self.sram[memory_address] = updated & 0xFFFFFFFF
                mdata_next = self.sram[memory_address]
            else:
                mdata_next = self.sram[memory_address]

            raddr_next = memory_address & 0xFF
            rlane_next = addr & 3
            rpres_next = int(bool(program_write) or ((memory_address < 128) and bool((self.word_valid >> (memory_address & 0x7F)) & 1)))
            wv_next = self.word_valid
            wz_next = self.word_zero
            if program_write:
                wv_next |= 1 << (memory_address & 0x7F)
                if memory_address == 0:
                    wz_next = (wz_next & ~byte_mask) | write_data

            plen_next, prdy_next, pbank_next = self.program_length, self.program_ready, self.program_bank
            if ena and program_store_selected and load_write:
                if load_bank:
                    pbank_next = (uio_in & 0xF) if uio_in < 16 else 0
                    plen_next = 0
                    prdy_next = 0
                elif load_length:
                    pbank_next = 0
                    if 1 <= uio_in <= 128:
                        plen_next = uio_in
                        prdy_next = 1
                    else:
                        plen_next = 0
                        prdy_next = 0
                else:
                    prdy_next = 0

        # 5. Commit all sequential registers simultaneously
        self.metastability_stage = sync_meta_next
        self.sampled_inputs = sync_samp_next
        self.tx_payload = tx0_next
        self.tx_payload_alt = tx1_next
        self.rx_result = rx_next
        self.rx_valid = rxv_next
        self.memory_data = mdata_next
        self.word_valid = wv_next
        self.word_zero = wz_next
        self.program_length = plen_next
        self.program_ready = prdy_next
        self.program_bank = pbank_next
        self.read_address = raddr_next
        self.read_lane = rlane_next
        self.read_present = rpres_next
        for k, v in eng_nxt.items():
            setattr(self, k, v)

        return self.outputs(ui_in)

    def load_program(self, image: dict, *, payloads: dict | None = None, idle_inputs: int | None = None) -> int:
        """Execute the full verified public-pin load + readback plan on this chip."""
        plan = load_plan(image, payloads=payloads, idle_inputs=idle_inputs)
        for idx, step in enumerate(plan['steps']):
            out = self.tick(rst_n=step['rst_n'], ena=step['ena'], ui_in=step['ui_in'], uio_in=step['uio_in'])
            actual = {k: out[k] for k in step['expected']}
            if actual != step['expected']:
                raise RuntimeError(f"load step {idx} ({step['action']}): expected {step['expected']}, got {actual}")
            if step['host_drives_uio'] and out['uio_oe']:
                raise RuntimeError(f"bus contention at load step {idx}")
        return len(plan['steps'])

    def read_runtime_register(self, addr: int) -> int:
        return self.outputs(0x60 | (addr & 0x1F))['uo_out']


def write_vcd(path: Path, rows: list[dict], *, period_ns: int = 20) -> None:
    """Write a standard IEEE 1364 VCD waveform inspectable in GTKWave or Surfer."""
    half = period_ns // 2
    lines = [
        '$timescale 1ns $end',
        '$scope module od128_sram_v1 $end',
        '$var wire 1 ! clk $end',
        '$var wire 8 " uio_in $end',
        '$var wire 8 # uio_out $end',
        '$var wire 8 $ uio_oe $end',
        '$var wire 8 % uo_out $end',
        '$var wire 8 & pc $end',
        '$var wire 2 \' state $end',
        '$upscope $end',
        '$enddefinitions $end',
        '#0',
        '0!',
        'b00000000 "',
        'b00000000 #',
        'b00000000 $',
        'b00000000 %',
        'b00000000 &',
        "b00 '",
    ]
    t = 0
    for row in rows:
        t += half
        lines.append(f'#{t}')
        lines.append('1!')
        lines.append(f'b{row["in"]:08b} "')
        lines.append(f'b{row["out"]:08b} #')
        lines.append(f'b{row["oe"]:08b} $')
        lines.append(f'b{row["status"]:08b} %')
        lines.append(f'b{row["pc"]:08b} &')
        lines.append(f'b{row["state"]:02b} \'')
        t += half
        lines.append(f'#{t}')
        lines.append('0!')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Assembly source (.asm) targeting od128-sram-v1')
    parser.add_argument('--tx0', type=lambda s: int(s, 0), default=None)
    parser.add_argument('--tx1', type=lambda s: int(s, 0), default=None)
    parser.add_argument('--max-edges', type=int, default=20000)
    parser.add_argument('--pad-feedback', action='store_true',
                        help='Feed driven uio_out back to uio_in when uio_oe=1 (bidirectional pad model)')
    parser.add_argument('--vcd', type=Path, help='Optional VCD output path')
    parser.add_argument('--json-out', type=Path, help='Optional JSON summary output path')
    args = parser.parse_args(argv)

    image = assemble(args.source.read_text(encoding='utf-8'))
    payloads = dict(image['payloads'])
    if args.tx0 is not None:
        payloads['TX0'] = args.tx0 & 0xFF
    if args.tx1 is not None:
        payloads['TX1'] = args.tx1 & 0xFF

    chip = Od128Chip()
    load_steps = chip.load_program(image, payloads=payloads)
    rows = []
    pad_in = image['idle_inputs']
    halt_edge = None
    halted_seen = 0
    for edge in range(1, args.max_edges + 1):
        out = chip.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=pad_in)
        rows.append({
            'edge': edge, 'in': pad_in, 'out': out['uio_out'], 'oe': out['uio_oe'],
            'status': out['uo_out'], 'pc': chip.pc, 'state': chip.state,
        })
        if args.pad_feedback:
            pad_in = (out['uio_out'] & out['uio_oe']) | (image['idle_inputs'] & ~out['uio_oe'] & 0xFF)
        if chip.state in (HALTED, FAULTED):
            if halt_edge is None:
                halt_edge = edge
            halted_seen += 1
            if halted_seen >= 4:
                break

    summary = {
        'source': str(args.source),
        'words': len(image['words']),
        'binary_sha256': image['binary_sha256'],
        'load_steps': load_steps,
        'runtime_edges': len(rows),
        'terminal_edge': halt_edge,
        'terminal_state': STATE_NAMES[chip.state],
        'final_pc': chip.pc,
        'rx_result': chip.read_runtime_register(2),
        'rx_valid': chip.read_runtime_register(3),
        'interface_id': f'0x{chip.read_runtime_register(7):02x}',
    }
    if args.vcd:
        write_vcd(args.vcd, rows)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
