// SPDX-License-Identifier: Apache-2.0
export type IsaVariant = 'v0.1.0' | 'od128-min' | 'council-2b11';

export interface ChannelDef {
  bit: number;
  name: string;
}

export interface Preset {
  id: string;
  label: string;
  peerMode: string;
  defaultClockMhz: number;
  defaultIsa: IsaVariant;
  tx0: number;
  tx1: number;
  maxCycles: number;
  bitClks?: number;
  channels: ChannelDef[];
  asm: string;
}

export interface CritHop {
  inst: string;
  x: number;
  y: number;
  arrival_ns: number;
}

export interface MetalWires {
  total_segment_counts: Record<string, number>;
  total_length_mm: Record<string, number>;
  rendered_segments: Record<string, [number, number, number, number][]>;
}

export interface DieData {
  label: string;
  shortLabel: string;
  die_um: { x0: number; y0: number; x1: number; y1: number; area_um2: number };
  sram_macro: { x: number; y: number; w: number; h: number } | null;
  active_cell_count: number;
  category_names: string[];
  category_counts: Record<string, number>;
  cells: [number, number, number, number, number][];
  pins: { name: string; x: number; y: number }[];
  critical_path_coords: {
    slow_setup_r2r?: CritHop[];
    fast_hold_all?: CritHop[];
  };
  metal_wires?: MetalWires;
}

export interface PowerPoint {
  freq_mhz: number;
  total_mw: number;
  internal_mw?: number;
  switching_mw?: number;
  leakage_mw?: number;
}

export interface CornerTiming {
  fmax_full_chip: { fmax_mhz: number; min_period_ns: number };
  fmax_reg_to_reg: { fmax_mhz: number; min_period_ns: number };
  hold_max_clock_uncertainty_ns: number;
  power_sweep: PowerPoint[];
}

export interface CritPathEntry {
  startpoint: string;
  endpoint: string;
  endpoint_rtl_reg?: string;
  slack_ns: number;
  stage_count: number;
  breakdown_ns: {
    sram_access_clk_to_q: number;
    combinational_cells: number;
    interconnect_rc: number;
  };
}

export interface RoutedSummary {
  sequential_cell_count?: number;
  klayout_drc_errors?: number;
  lvs_errors?: number;
  flow_metrics: {
    stdcell_area_um2: number;
    total_active_area_um2: number;
    routed_wirelength_um: number;
    ir_drop_worst_mv?: number;
    route_drc_errors?: number;
  };
  corners: Record<string, CornerTiming>;
  critical_paths: {
    slow_setup_top3_r2r?: CritPathEntry[];
  };
}

export interface Z3Program {
  id: string;
  protocol: string;
  clock_mhz: number;
  words: number;
  z3_certificate: Record<string, number | string>;
}

export interface Z3CompilerData {
  ws2812b_min_clock_theorem: {
    min_feasible_clock_mhz: number;
    highest_unsat_below_min_mhz: number;
  };
  manchester_rate_and_10baset_theorems: Record<
    string,
    {
      max_0skew_manchester_mbps: number;
      z3_proved_h_min_clks: number;
      min_silicon_clock_for_10baset_mhz: number;
    }
  >;
  synthesized_programs: Z3Program[];
}

export interface FormalProofRow {
  name: string;
  expect_pass: boolean;
  rc: number;
  equiv_cells_total: number | null;
  equiv_cells_proven: number | null;
  equiv_cells_unproven: number | null;
  runtime_s: number;
  netlist_sha256: string;
  status: string;
  mutation?: string;
}

export interface FormalEqyData {
  status: string;
  method: string;
  stdcell_models_count: number;
  stdcell_lib_sha256: string;
  proofs: Record<string, FormalProofRow>;
}

export interface GdsLayerStat {
  layer: string;
  gds: string;
  desc: string;
  raw_shapes: number;
  merged_polygons: number;
  area_um2: number;
  density_pct: number;
}

export interface GdsChipAudit {
  top_cell: string;
  dbu_um: number;
  bbox_um: number[];
  die_area_um2: number;
  total_cells_in_hierarchy: number;
  layers: GdsLayerStat[];
}

export interface SpiceAudit {
  spice_bytes: number;
  spice_sha256: string;
  top_level_instances: number;
  active_stdcell_instances: number;
  decap_cell_instances: number;
  filler_cell_instances: number;
  logic_stdcells: {
    nmos_count: number;
    pmos_count: number;
    total_mosfets: number;
    total_gate_width_mm: number;
  };
  decap_mosfets: {
    nmos_count: number;
    pmos_count: number;
    total_mosfets: number;
    total_gate_width_mm: number;
  };
  sram_macro_cdl: {
    nmos_count: number;
    pmos_count: number;
    total_mosfets: number;
    total_gate_width_mm: number;
  };
  chip_total_mosfets: number;
  chip_active_plus_sram_mosfets: number;
  chip_total_gate_width_mm: number;
  lvs_summary: {
    subcircuits_verified: number;
    final_nets_matched: number[] | null;
    final_devices_matched: number[] | null;
    pin_errors: number;
  };
}

export interface SpefNet {
  net: string;
  cap_ff: number;
  res_ohm: number;
  rc_ps: number;
  pins: number;
}

export interface SpefAudit {
  spef_bytes: number;
  annotated_nets: number;
  total_wire_cap_pf: number;
  clock_tree_wire_cap_pf: number;
  total_wire_res_kohm: number;
  top_10_capacitance_nets: SpefNet[];
  top_10_rc_delay_nets: SpefNet[];
}

export interface SdfSweepPoint {
  period_ns: number;
  freq_mhz: number;
  errors: number;
  halted_cleanly: boolean;
  pass: boolean;
  min_tco_ns: number;
  max_tco_ns: number;
  skew_ns: number;
  transitions: number;
}

export interface SdfCornerResult {
  annotated_cells: number;
  annotated_iopaths: number;
  tflag: string;
  points: SdfSweepPoint[];
}

export interface LowerLevelsData {
  status: string;
  gds_mask_audit: Record<string, GdsChipAudit>;
  spice_transistor_audit: SpiceAudit;
  spef_parasitic_audit: SpefAudit;
  def_metal_wire_summary: Record<
    string,
    {
      total_segment_counts: Record<string, number>;
      total_length_mm: Record<string, number>;
    }
  >;
  sdf_timed_simulation: Record<string, SdfCornerResult>;
}

export interface StudioData {
  presets: Preset[];
  dies: Record<string, DieData>;
  routed_summaries: Record<string, RoutedSummary>;
  z3_compiler: Z3CompilerData;
  formal_eqy?: FormalEqyData;
  lower_levels?: LowerLevelsData;
}

export interface PeerConfig {
  driftPct: number;
  rxByte: number;
  injectViolation: boolean;
  injectContention: boolean;
  jtagDrInit: number;
  scancode: number;
  badParity: boolean;
  stallClock: boolean;
  spiReply: number;
  i2cStretchClks: number;
  i2cNack: boolean;
  i2cReadByte: number;
  rxByte0: number;
  rxByte1: number;
  badStop: boolean;
  bitClks?: number;
}
