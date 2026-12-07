# SPDX-License-Identifier: Apache-2.0
"""Curated 30-mutant RTL fault catalog spanning all 5 frozen production modules.

Every mutant applies a single, syntactically valid, unique exact-substring
replacement (verified count == 1) to a scratch copy of frozen src/*.v inside
build/rtl_mutation/. Production files under src/ are never modified.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
from pathlib import Path
import shutil

PRODUCTION_MODULES: tuple[str, ...] = (
    "src/m1_engine.v",
    "src/m1_program_store.v",
    "src/m1_data_store.v",
    "src/m1_input_sync.v",
    "src/project.v",
)


@dataclass(frozen=True)
class MutantSpec:
    mutant_id: str
    slug: str
    module: str
    category: str
    description: str
    target: str
    replacement: str

    def to_metadata(self) -> dict[str, str]:
        data = asdict(self)
        data["target_sha256"] = hashlib.sha256(self.target.encode("utf-8")).hexdigest()
        data["replacement_sha256"] = hashlib.sha256(self.replacement.encode("utf-8")).hexdigest()
        return data


MUTANTS: tuple[MutantSpec, ...] = (
    # ------------------------------------------------------------------
    # src/m1_engine.v (16 mutants: M01-M16)
    # ------------------------------------------------------------------
    MutantSpec(
        mutant_id="M01",
        slug="wait_countdown_off_by_one",
        module="src/m1_engine.v",
        category="timing",
        description="WAIT countdown terminates 1 cycle early (wait_left > 2 instead of > 1).",
        target=(
            "                    end else if (wait_left > 16'd1)\n"
            "                        wait_left_next = wait_left - 16'd1;"
        ),
        replacement=(
            "                    end else if (wait_left > 16'd2)\n"
            "                        wait_left_next = wait_left - 16'd1;"
        ),
    ),
    MutantSpec(
        mutant_id="M02",
        slug="ena_freeze_bypassed",
        module="src/m1_engine.v",
        category="control_reset",
        description="Engine ignores ena=0 freeze and continues stepping while deselected.",
        target=(
            "        end else begin\n"
            "            if (ena) begin\n"
            "                case (state)"
        ),
        replacement=(
            "        end else begin\n"
            "            if (1'b1) begin\n"
            "                case (state)"
        ),
    ),
    MutantSpec(
        mutant_id="M03",
        slug="rst_n_gpio_not_cleared",
        module="src/m1_engine.v",
        category="control_reset",
        description="Synchronous reset omits clearing gpio_value and gpio_oe outputs.",
        target="            gpio_value_next = 8'd0; gpio_oe_next = 8'd0;",
        replacement="            gpio_value_next = gpio_value; gpio_oe_next = gpio_oe;",
    ),
    MutantSpec(
        mutant_id="M04",
        slug="set_value_oe_swapped",
        module="src/m1_engine.v",
        category="gpio",
        description="SET instruction swaps value [7:0] and oe [15:8] bit-fields.",
        target=(
            "                                    gpio_value_next = (gpio_value & ~instruction[23:16]) |\n"
            "                                                  (instruction[7:0] & instruction[23:16]);\n"
            "                                    gpio_oe_next = (gpio_oe & ~instruction[23:16]) |\n"
            "                                               (instruction[15:8] & instruction[23:16]);"
        ),
        replacement=(
            "                                    gpio_value_next = (gpio_value & ~instruction[23:16]) |\n"
            "                                                  (instruction[15:8] & instruction[23:16]);\n"
            "                                    gpio_oe_next = (gpio_oe & ~instruction[23:16]) |\n"
            "                                               (instruction[7:0] & instruction[23:16]);"
        ),
    ),
    MutantSpec(
        mutant_id="M05",
        slug="wait_pin_final_edge_priority",
        module="src/m1_engine.v",
        category="branch_wait",
        description="WAIT_PIN checks timeout expiry before pin match on the final wait cycle.",
        target=(
            "                    end else if (wait_is_input && (latched_input == wait_level)) begin\n"
            "                        wait_left_next = 16'd0; advance_pc(); state_next = Run;\n"
            "                        wait_is_input_next = 1'b0;\n"
            "                    end else if (wait_is_input && (wait_left == 16'd1)) begin\n"
            "                        wait_left_next = 16'd0; wait_is_input_next = 1'b0;\n"
            "                        if (wait_timeout_jump) begin\n"
            "                            abort_to(wait_failure_pc);\n"
            "                        end else if (wait_timeout_skip && !loop_active && (pc <= 8'd253)) begin\n"
            "                            pc_next = pc + 8'd2; state_next = Run;\n"
            "                        end else\n"
            "                            state_next = Faulted;"
        ),
        replacement=(
            "                    end else if (wait_is_input && (wait_left == 16'd1)) begin\n"
            "                        wait_left_next = 16'd0; wait_is_input_next = 1'b0;\n"
            "                        if (wait_timeout_jump) begin\n"
            "                            abort_to(wait_failure_pc);\n"
            "                        end else if (wait_timeout_skip && !loop_active && (pc <= 8'd253)) begin\n"
            "                            pc_next = pc + 8'd2; state_next = Run;\n"
            "                        end else\n"
            "                            state_next = Faulted;\n"
            "                    end else if (wait_is_input && (latched_input == wait_level)) begin\n"
            "                        wait_left_next = 16'd0; advance_pc(); state_next = Run;\n"
            "                        wait_is_input_next = 1'b0;"
        ),
    ),
    MutantSpec(
        mutant_id="M06",
        slug="wait_pin_skip_clears_shift",
        module="src/m1_engine.v",
        category="branch_wait",
        description="Immediate WAIT_PIN(on_timeout=skip) erroneously clears shift_active.",
        target=(
            "                                    else if (instruction[25] && !loop_active && (pc <= 8'd253))\n"
            "                                        pc_next = pc + 8'd2;"
        ),
        replacement=(
            "                                    else if (instruction[25] && !loop_active && (pc <= 8'd253)) begin\n"
            "                                        pc_next = pc + 8'd2;\n"
            "                                        shift_active_next = 1'b0;\n"
            "                                    end"
        ),
    ),
    MutantSpec(
        mutant_id="M07",
        slug="wait_pin_jump_keeps_loop_shift",
        module="src/m1_engine.v",
        category="branch_wait",
        description="WAIT_PIN timeout jump (abort_to) fails to clear active loop and shift state.",
        target=(
            "            loop_active_next = 1'b0;\n"
            "            loop_remaining_next = 8'd0;\n"
            "            loop_start_next = 8'd0;\n"
            "            loop_end_next = 8'd0;\n"
            "            shift_active_next = 1'b0;"
        ),
        replacement=(
            "            loop_active_next = loop_active;\n"
            "            loop_remaining_next = loop_remaining;\n"
            "            loop_start_next = loop_start;\n"
            "            loop_end_next = loop_end;\n"
            "            shift_active_next = shift_active;"
        ),
    ),
    MutantSpec(
        mutant_id="M08",
        slug="loop_zero_count_no_jump",
        module="src/m1_engine.v",
        category="control_flow",
        description="LOOP(count=0) falls through to pc+1 instead of jumping over loop body.",
        target=(
            "                                    end else if (instruction[7:0] == 8'd0) begin\n"
            "                                        pc_next = loop_target_wide[7:0];\n"
            "                                        wait_left_next = 16'd0;"
        ),
        replacement=(
            "                                    end else if (instruction[7:0] == 8'd0) begin\n"
            "                                        pc_next = pc + 8'd1;\n"
            "                                        wait_left_next = 16'd0;"
        ),
    ),
    MutantSpec(
        mutant_id="M09",
        slug="loop_off_by_one_iterations",
        module="src/m1_engine.v",
        category="control_flow",
        description="LOOP end condition checks loop_remaining > 0 instead of > 1 (extra iteration).",
        target=(
            "                if (loop_remaining > 8'd1) begin\n"
            "                    pc_next = loop_start;\n"
            "                    loop_remaining_next = loop_remaining - 8'd1;"
        ),
        replacement=(
            "                if (loop_remaining > 8'd0) begin\n"
            "                    pc_next = loop_start;\n"
            "                    loop_remaining_next = loop_remaining - 8'd1;"
        ),
    ),
    MutantSpec(
        mutant_id="M10",
        slug="shift_msb_lsb_flipped",
        module="src/m1_engine.v",
        category="serial_shift",
        description="Serial TX bit extraction inverts MSB-first vs LSB-first order.",
        target=(
            "    wire selected_shift_tx_bit = shift_active ?\n"
            "                                 (shift_msb_first ? shift_tx_data[7] : shift_tx_data[0]) :\n"
            "                                 (instruction[28] ? selected_payload[7] :\n"
            "                                                    selected_payload[0]);"
        ),
        replacement=(
            "    wire selected_shift_tx_bit = shift_active ?\n"
            "                                 (shift_msb_first ? shift_tx_data[0] : shift_tx_data[7]) :\n"
            "                                 (instruction[28] ? selected_payload[0] :\n"
            "                                                    selected_payload[7]);"
        ),
    ),
    MutantSpec(
        mutant_id="M11",
        slug="open_drain_drives_high_oe",
        module="src/m1_engine.v",
        category="serial_shift",
        description="Open-drain serial drive leaves TX output-enable asserted on logic-1 bits.",
        target=(
            "    wire [7:0] serial_drive_oe =\n"
            "        (!serial_open_drain || !selected_shift_tx_bit) ? shift_tx_mask : 8'd0;"
        ),
        replacement="    wire [7:0] serial_drive_oe = shift_tx_mask;",
    ),
    MutantSpec(
        mutant_id="M12",
        slug="shift_burst_seven_bits",
        module="src/m1_engine.v",
        category="serial_shift",
        description="SHIFT_BURST completes after 7 bits (shift_bits_done == 6) instead of 8 bits.",
        target=(
            "                            if (shift_bits_done == 3'd7) begin\n"
            "                                shift_active_next = 1'b0;\n"
            "                                shift_bits_done_next = 3'd0;\n"
            "                                shift_tx_slot_next = ~shift_tx_slot;"
        ),
        replacement=(
            "                            if (shift_bits_done == 3'd6) begin\n"
            "                                shift_active_next = 1'b0;\n"
            "                                shift_bits_done_next = 3'd0;\n"
            "                                shift_tx_slot_next = ~shift_tx_slot;"
        ),
    ),
    MutantSpec(
        mutant_id="M13",
        slug="drive_drops_tx_pin_value",
        module="src/m1_engine.v",
        category="serial_shift",
        description="DRIVE omits serial_drive_value when updating gpio_value_next.",
        target=(
            "                                        gpio_value_next =\n"
            "                                            (gpio_value & ~phase_aux_mask & ~shift_tx_mask) |\n"
            "                                            (phase_aux_value & phase_aux_mask) |\n"
            "                                            serial_drive_value;"
        ),
        replacement=(
            "                                        gpio_value_next =\n"
            "                                            (gpio_value & ~phase_aux_mask & ~shift_tx_mask) |\n"
            "                                            (phase_aux_value & phase_aux_mask);"
        ),
    ),
    MutantSpec(
        mutant_id="M14",
        slug="sample_drops_rx_latch",
        module="src/m1_engine.v",
        category="serial_shift",
        description="SAMPLE fails to latch shift_rx_next into shift_rx_data_next.",
        target=(
            "    task automatic capture_phase_sample;\n"
            "        begin\n"
            "            shift_rx_data_next = shift_rx_next;\n"
            "            phase_prepared_next = 1'b0;"
        ),
        replacement=(
            "    task automatic capture_phase_sample;\n"
            "        begin\n"
            "            shift_rx_data_next = shift_rx_data;\n"
            "            phase_prepared_next = 1'b0;"
        ),
    ),
    MutantSpec(
        mutant_id="M15",
        slug="reserved_set_bits_no_fault",
        module="src/m1_engine.v",
        category="fault_safety",
        description="SET silently executes words with nonzero reserved bits [29:24] instead of faulting.",
        target=(
            "                                if (!set_valid) begin\n"
            "                                    state_next = Faulted; wait_left_next = 16'd0;\n"
            "                                end else begin"
        ),
        replacement=(
            "                                if (1'b0) begin\n"
            "                                    state_next = Faulted; wait_left_next = 16'd0;\n"
            "                                end else begin"
        ),
    ),
    MutantSpec(
        mutant_id="M16",
        slug="halt_not_sticky",
        module="src/m1_engine.v",
        category="fault_safety",
        description="HALT fails to remain sticky and transitions back to Run on the next cycle.",
        target=(
            "                case (state)\n"
            "                Halted: begin end\n"
            "                Faulted: begin end"
        ),
        replacement=(
            "                case (state)\n"
            "                Halted: begin state_next = Run; end\n"
            "                Faulted: begin end"
        ),
    ),
    # ------------------------------------------------------------------
    # src/m1_program_store.v (6 mutants: M17-M22)
    # ------------------------------------------------------------------
    MutantSpec(
        mutant_id="M17",
        slug="word_zero_shadow_bypassed",
        module="src/m1_program_store.v",
        category="memory_fetch",
        description="Bypasses word_zero shadow register so pc==0 relies on stale SRAM read_address.",
        target=(
            "        if (pc == 8'd0)\n"
            "            instruction = word_zero;\n"
            "        else if (!pc[7] && (read_address == pc) && read_present)\n"
            "            instruction = memory_data;"
        ),
        replacement=(
            "        if (1'b0)\n"
            "            instruction = word_zero;\n"
            "        else if (!pc[7] && (read_address == pc) && read_present)\n"
            "            instruction = memory_data;"
        ),
    ),
    MutantSpec(
        mutant_id="M18",
        slug="wrong_bank_address_bit",
        module="src/m1_program_store.v",
        category="memory_addressing",
        description="Drops program_bank[0] in SRAM address formation, aliasing odd and even banks.",
        target=(
            "    wire [7:0] memory_address = program_access ?\n"
            "        {1'b0, program_bank, byte_address[4:2]} : prefetch_pc;"
        ),
        replacement=(
            "    wire [7:0] memory_address = program_access ?\n"
            "        {1'b0, program_bank[3:1], 1'b0, byte_address[4:2]} : prefetch_pc;"
        ),
    ),
    MutantSpec(
        mutant_id="M19",
        slug="stale_word_valid_across_reset",
        module="src/m1_program_store.v",
        category="memory_reset",
        description="Synchronous reset fails to clear word_valid bitmap, exposing stale SRAM contents.",
        target=(
            "        if (!rst_n) begin\n"
            "            word_valid <= 128'd0;\n"
            "            word_zero <= 32'd0;"
        ),
        replacement=(
            "        if (!rst_n) begin\n"
            "            word_valid <= word_valid;\n"
            "            word_zero <= 32'd0;"
        ),
    ),
    MutantSpec(
        mutant_id="M20",
        slug="program_ready_accepts_zero_length",
        module="src/m1_program_store.v",
        category="loader_control",
        description="Drops lower-bound check (data_in >= 1), wrongly marking 0-length commit ready.",
        target="    wire length_valid = (data_in >= 8'd1) && (data_in <= 8'd128);",
        replacement="    wire length_valid = (data_in <= 8'd128);",
    ),
    MutantSpec(
        mutant_id="M21",
        slug="readback_byte_lanes_swapped",
        module="src/m1_program_store.v",
        category="loader_readback",
        description="Swaps byte lanes 1 and 2 in clocked program-byte readback mux.",
        target=(
            "            2'd1: data_out = read_word[15:8];\n"
            "            2'd2: data_out = read_word[23:16];"
        ),
        replacement=(
            "            2'd1: data_out = read_word[23:16];\n"
            "            2'd2: data_out = read_word[15:8];"
        ),
    ),
    MutantSpec(
        mutant_id="M22",
        slug="current_pc_instead_of_prefetch",
        module="src/m1_program_store.v",
        category="memory_fetch",
        description="Drives SRAM address from current pc instead of lookahead prefetch_pc.",
        target=(
            "    wire [7:0] memory_address = program_access ?\n"
            "        {1'b0, program_bank, byte_address[4:2]} : prefetch_pc;"
        ),
        replacement=(
            "    wire [7:0] memory_address = program_access ?\n"
            "        {1'b0, program_bank, byte_address[4:2]} : pc;"
        ),
    ),
    # ------------------------------------------------------------------
    # src/m1_data_store.v (3 mutants: M23-M25)
    # ------------------------------------------------------------------
    MutantSpec(
        mutant_id="M23",
        slug="tx1_write_overwrites_tx0",
        module="src/m1_data_store.v",
        category="data_registers",
        description="Writing TX1 (register 4) overwrites tx_payload (TX0) instead of tx_payload_alt.",
        target=(
            "            if (ena && register_select && register_write &&\n"
            "                (register_address == 5'd4)) begin\n"
            "                tx_payload_alt <= data_in;\n"
            "                rx_valid <= 1'b0;\n"
            "            end"
        ),
        replacement=(
            "            if (ena && register_select && register_write &&\n"
            "                (register_address == 5'd4)) begin\n"
            "                tx_payload <= data_in;\n"
            "                rx_valid <= 1'b0;\n"
            "            end"
        ),
    ),
    MutantSpec(
        mutant_id="M24",
        slug="rx_valid_not_set_on_shift_done",
        module="src/m1_data_store.v",
        category="data_registers",
        description="Completing an 8-bit shift fails to assert rx_valid.",
        target=(
            "            if (shift_result_write) begin\n"
            "                rx_result <= shift_result_data;\n"
            "                rx_valid <= 1'b1;\n"
            "            end"
        ),
        replacement=(
            "            if (shift_result_write) begin\n"
            "                rx_result <= shift_result_data;\n"
            "                rx_valid <= 1'b0;\n"
            "            end"
        ),
    ),
    MutantSpec(
        mutant_id="M25",
        slug="rx_result_not_held_after_capture",
        module="src/m1_data_store.v",
        category="data_registers",
        description="Clears rx_result to 0 on the cycle after shift_result_write instead of holding it.",
        target=(
            "            if (shift_result_write) begin\n"
            "                rx_result <= shift_result_data;\n"
            "                rx_valid <= 1'b1;\n"
            "            end"
        ),
        replacement=(
            "            if (shift_result_write) begin\n"
            "                rx_result <= shift_result_data;\n"
            "                rx_valid <= 1'b1;\n"
            "            end else begin\n"
            "                rx_result <= 8'd0;\n"
            "            end"
        ),
    ),
    # ------------------------------------------------------------------
    # src/m1_input_sync.v (2 mutants: M26-M27)
    # ------------------------------------------------------------------
    MutantSpec(
        mutant_id="M26",
        slug="sync_single_stage_bypass",
        module="src/m1_input_sync.v",
        category="cdc_sync",
        description="Bypasses 2nd synchronizer stage (1-cycle latency instead of 2-cycle CDC sync).",
        target=(
            "            metastability_stage <= async_in;\n"
            "            sampled_in <= metastability_stage;"
        ),
        replacement=(
            "            metastability_stage <= async_in;\n"
            "            sampled_in <= async_in;"
        ),
    ),
    MutantSpec(
        mutant_id="M27",
        slug="sync_rst_n_clear_omitted",
        module="src/m1_input_sync.v",
        category="cdc_sync",
        description="Omits rst_n=0 clear on both synchronizer stages (shifts async_in during reset).",
        target=(
            "        if (!rst_n) begin\n"
            "            metastability_stage <= 8'd0;\n"
            "            sampled_in <= 8'd0;\n"
            "        end else begin"
        ),
        replacement=(
            "        if (!rst_n) begin\n"
            "            metastability_stage <= async_in;\n"
            "            sampled_in <= metastability_stage;\n"
            "        end else begin"
        ),
    ),
    # ------------------------------------------------------------------
    # src/project.v (3 mutants: M28-M30)
    # ------------------------------------------------------------------
    MutantSpec(
        mutant_id="M28",
        slug="wrong_runtime_interface_id",
        module="src/project.v",
        category="top_interface",
        description="Reports stale runtime interface ID 0x21 instead of frozen 0x22 at register 7.",
        target="                               (byte_address == 5'd7) ? 8'h22 : register_data_out_raw;",
        replacement="                               (byte_address == 5'd7) ? 8'h21 : register_data_out_raw;",
    ),
    MutantSpec(
        mutant_id="M29",
        slug="load_mode_uio_oe_contention",
        module="src/project.v",
        category="top_interface",
        description="Drives uio_oe=0xff during load_mode writes instead of tri-stating (0x00).",
        target="    assign uio_oe = load_mode ? (load_write ? 8'h00 : 8'hff) : gpio_oe;",
        replacement="    assign uio_oe = load_mode ? 8'hff : gpio_oe;",
    ),
    MutantSpec(
        mutant_id="M30",
        slug="engine_rst_n_omits_load_mode",
        module="src/project.v",
        category="top_interface",
        description="Omits !load_mode from engine_rst_n, letting engine run during load_mode=1.",
        target="    wire engine_rst_n = rst_n && program_ready && !load_mode;",
        replacement="    wire engine_rst_n = rst_n && program_ready;",
    ),
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_catalog(root: Path) -> dict[str, str]:
    """Verify every mutant hook matches its frozen src/*.v module uniquely (count == 1)."""
    root = Path(root).resolve()
    if len(MUTANTS) != 30:
        raise ValueError(f"Expected 30 curated mutants, found {len(MUTANTS)}")

    source_texts: dict[str, str] = {}
    source_hashes: dict[str, str] = {}
    for rel in PRODUCTION_MODULES:
        path = root / rel
        if not path.is_file():
            raise FileNotFoundError(f"Missing frozen production RTL module: {path}")
        raw = path.read_bytes()
        source_hashes[rel] = hashlib.sha256(raw).hexdigest()
        source_texts[rel] = raw.decode("utf-8")

    seen_ids: set[str] = set()
    seen_slugs: set[str] = set()
    covered_modules: set[str] = set()
    for m in MUTANTS:
        if m.mutant_id in seen_ids:
            raise ValueError(f"Duplicate mutant_id: {m.mutant_id}")
        if m.slug in seen_slugs:
            raise ValueError(f"Duplicate slug: {m.slug}")
        if m.module not in source_texts:
            raise ValueError(f"Unknown module {m.module} in {m.mutant_id}")
        if m.target == m.replacement:
            raise ValueError(f"No-op mutant {m.mutant_id}")
        count = source_texts[m.module].count(m.target)
        if count != 1:
            raise ValueError(
                f"Mutant {m.mutant_id} ({m.slug}) target count={count} in {m.module} (expected 1)"
            )
        seen_ids.add(m.mutant_id)
        seen_slugs.add(m.slug)
        covered_modules.add(m.module)

    if covered_modules != set(PRODUCTION_MODULES):
        missing = sorted(set(PRODUCTION_MODULES) - covered_modules)
        raise ValueError(f"Catalog does not cover all 5 production modules: missing {missing}")

    return source_hashes


def materialize_baseline(root: Path, dest_src_dir: Path) -> dict[str, Path]:
    """Copy all 5 frozen src/*.v modules into an isolated scratch directory."""
    root = Path(root).resolve()
    dest_src_dir.mkdir(parents=True, exist_ok=True)
    copied: dict[str, Path] = {}
    for rel in PRODUCTION_MODULES:
        src_path = root / rel
        dst_path = dest_src_dir / src_path.name
        shutil.copyfile(src_path, dst_path)
        copied[rel] = dst_path
    return copied


def apply_mutant(root: Path, mutant: MutantSpec, dest_src_dir: Path) -> Path:
    """Materialize a scratch copy of all 5 RTL modules with exactly one mutant applied."""
    copied = materialize_baseline(root, dest_src_dir)
    target_file = copied[mutant.module]
    original = target_file.read_text(encoding="utf-8")
    if original.count(mutant.target) != 1:
        raise ValueError(f"Mutant {mutant.mutant_id} target not unique in {mutant.module}")
    mutated = original.replace(mutant.target, mutant.replacement, 1)
    if mutated == original:
        raise ValueError(f"Mutant {mutant.mutant_id} produced unchanged RTL")
    with target_file.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(mutated)
    return target_file
