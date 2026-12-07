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

export interface IrHeatmapGrid {
  nx: number;
  ny: number;
  die_w_um: number;
  die_h_um: number;
  max_mv: number;
  cells_max_mv: number[][];
}

export interface PdnStripesOverlay {
  VPWR_metal4: [number, number, number, number][];
  VGND_metal4: [number, number, number, number][];
  sram_bridges_vpwr: [number, number, number, number][];
  sram_bridges_vgnd: [number, number, number, number][];
}

export interface CtsTreeOverlay {
  root_xy: [number, number];
  cts_buffer_count: number;
  ff_sink_count: number;
  max_buffer_depth: number;
  edges: [number, number, number, number, number, number][];
  nodes: [number, number, number, number][];
}

export interface CmpDensityGrid {
  die_w_um: number;
  die_h_um: number;
  tile_um: number;
  nx: number;
  ny: number;
  layers: Record<string, { max_pct: number; global_pct: number; grid: number[][] }>;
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
  ir_heatmap?: { VPWR: IrHeatmapGrid; VGND: IrHeatmapGrid; VPWR_surge?: IrHeatmapGrid };
  pdn_stripes?: PdnStripesOverlay;
  cts_tree?: CtsTreeOverlay;
  cmp_density_grid?: CmpDensityGrid;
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

export interface PdnScenario {
  corner: string;
  supply_v: number;
  freq_mhz: number;
  toggle_activity: number;
  odb: string;
  VPWR: { worst_drop_mv: number; avg_drop_mv: number; total_power_mw: number };
  VGND: { worst_drop_mv: number; avg_drop_mv: number; total_power_mw: number };
  combined_worst_drop_mv: number;
  combined_drop_pct: number;
}

export interface PdnSignoffData {
  status: string;
  final_odb_sha256: string;
  e0047_official_2d_voltage_audit: Record<
    string,
    {
      total_nodes: number;
      all_die: { mean_mv: number; p99_mv: number; max_mv: number };
      sram_terminals: { count: number; mean_mv: number; max_mv: number };
      worst_node: { instance: string; x_um: number; y_um: number; drop_mv: number };
    }
  >;
  final_odb_pdn_geometry: {
    sram_supply_rectangles_total: number;
    sram_supply_rectangles_covered: number;
    sram_opposite_net_shorts: number;
    custom_sram_bridges_found: { VPWR: number; VGND: number; total: number };
    metal4_opposite_net_shorts: number;
    metal4_min_vpwr_vgnd_clearance_um: number;
    ablation_bridges_removed: number;
  };
  pdnsim_stress_scenarios: Record<string, PdnScenario>;
  electromigration_dc_margin: {
    worst_case_surge_power_mw: number;
    worst_case_surge_current_ma: number;
    metal4_stripe_width_um: number;
    sram_parallel_vpwr_columns: number;
    distributed_36col_density_ma_per_um: number;
    ihp_m4_em_conservative_limit_ma_per_um: number;
    distributed_36col_em_safety_factor: number;
    nominal_50mhz_36col_em_safety_factor: number;
  };
}

export interface CtsCornerSkew {
  ff_sink_count: number;
  ff_min_arrival_ps: number;
  ff_median_arrival_ps: number;
  ff_max_arrival_ps: number;
  ff_total_skew_ps: number;
  ff_max_clock_slew_ps: number;
  sram_a_clk: { arr_ps: number; slew_ps: number } | null;
  sram_minus_ff_median_ps: number | null;
  arrival_histogram_ps: { lo_ps: number; hi_ps: number; count: number }[];
}

export interface CtsOcvSiData {
  status: string;
  cts_topology_summary: {
    root_xy: [number, number];
    cts_buffer_count: number;
    cts_dummy_count: number;
    ff_sink_count: number;
    sram_sink_count: number;
    max_buffer_depth: number;
    total_clock_edges: number;
  };
  clock_skew_3corner: Record<string, CtsCornerSkew>;
  ocv_derating_cliff: {
    setup_50mhz_slow_max_passing_derate_pct: number;
    setup_50mhz_slow_first_failing_derate_pct: number | null;
    setup_50mhz_slow_zero_crossing_pct: number | null;
    hold_fast_max_passing_derate_pct: number;
    hold_fast_first_failing_derate_pct: number | null;
    hold_fast_zero_crossing_pct: number | null;
    setup_sweep: { derate_pct: number; wns_all_ns: number; wns_r2r_ns: number; pass: boolean }[];
    hold_sweep: { derate_pct: number; wns_hold_all_ns: number; wns_hold_r2r_ns: number; pass: boolean }[];
  };
  signal_integrity: {
    corner: string;
    max_slew_limit_ns: number;
    drv_violators_count: number;
    top_15_worst_signal_slews: { slew_ns: number; pin: string }[];
  };
  antenna_signoff: {
    pre_repair_pin_violations: number;
    pre_repair_net_violations: number;
    post_repair_pin_violations: number;
    post_repair_net_violations: number;
    diodes_inserted_stage46: number;
    total_antenna_diodes_final_gds: number;
    pre_repair_violators: {
      ratio_pr: number;
      partial_ratio: number;
      required_limit: number;
      net: string;
      pin: string;
      layer: string;
    }[];
  };
}

export interface CmpLayerSummary {
  layer: string;
  gds: string;
  filler_shapes: number;
  global_density_pct: number;
  foundry_global_min_pct: number | null;
  foundry_global_max_pct: number | null;
  foundry_local800_min_pct: number | null;
  foundry_local800_max_pct: number | null;
  tile100_min_pct: number;
  tile100_median_pct: number;
  tile100_p95_pct: number;
  tile100_max_pct: number;
  west_active_zone_avg_pct: number;
  east_spare_zone_avg_pct: number;
  window800_min_pct: number | null;
  window800_max_pct: number | null;
  overfill_violation: boolean;
}

export interface FoundrySignoffData {
  status: string;
  cmp_2d_local_density: {
    die_um: number[];
    tile_um: number;
    nx: number;
    ny: number;
    layers: CmpLayerSummary[];
  };
  klayout_full_drc_3chips: Record<
    string,
    {
      gds_file: string;
      gds_size_bytes: number;
      returncode: number;
      runtime_s: number;
      rule_categories_checked?: number;
      lyrdb_reports_parsed: number;
      total_drc_violations: number;
      clean_pass: boolean;
    }
  >;
  adversarial_critpath_sdf: {
    static_opensta_slow_endpoint_arrival_ns: number;
    static_opensta_slow_fmax_mhz: number;
    corners: Record<
      string,
      {
        arrival_probe_ns: {
          stage1_3913_ns?: number;
          stage7_3986_ns?: number;
          stage19_5386_ns?: number;
          stage22_5954_ns?: number;
          endpoint_7498_D_ns?: number;
          toggles_3913?: number;
          toggles_7498_d?: number;
        };
        max_passing_freq_mhz: number;
        first_failing_freq_mhz: number | null;
        period_sweep: { period_ns: number; freq_mhz: number; errors: number; halted: boolean; pass: boolean }[];
      }
    >;
  };
}

export interface MutationWitness {
  case_name: string;
  case_vec_offset: number;
  global_vec: number;
  exp_uo_uio_oe: string;
  got_uo_uio_oe: string;
  is_comb_probe: boolean;
}

export interface MutantRow {
  id: string;
  slug: string;
  module: string;
  category: string;
  description: string;
  layer1_killed: boolean;
  layer2_killed: boolean;
  layer3_formal_killed: boolean;
  killed_by_any: boolean;
  layer1_witness: MutationWitness | null;
  layer2_witness: MutationWitness | null;
  layer3_failing_tasks: string[];
  first_fail_summary: string;
  playground_fault_id: string | null;
}

export interface MutationModuleSummary {
  total: number;
  killed_by_any: number;
  layer1_killed: number;
  layer1_kill_rate_pct: number;
  layer2_killed: number;
  layer2_kill_rate_pct: number;
  layer3_formal_killed: number;
  layer3_formal_kill_rate_pct: number;
  overall_kill_rate_pct: number;
  survivors: string[];
  formal_tasks: string[];
}

export interface MutationMatrixData {
  experiment_id: string;
  decision_id: string;
  status: string;
  baseline: {
    status: string;
    layer1_checked_vectors: number;
    layer1_mismatches: number;
    layer2_checked_vectors: number;
    layer2_mismatches: number;
    layer3_formal_passed_tasks: number;
    layer3_formal_total_tasks: number;
  };
  summary: {
    total_mutants: number;
    killed_by_any: number;
    overall_kill_rate_pct: number;
    survivor_count: number;
    survivors: string[];
    layer1_killed: number;
    layer1_kill_rate_pct: number;
    layer2_killed: number;
    layer2_kill_rate_pct: number;
    layer3_formal_killed: number;
    layer3_formal_kill_rate_pct: number;
    formal_only_kill_count: number;
    formal_only_kills: string[];
    simulation_only_kill_count: number;
    simulation_only_kills: string[];
    both_sim_and_formal_kill_count: number;
    both_sim_and_formal_kills: string[];
    fuzzer_missed: string[];
    directed_over_fuzzer: string[];
  };
  by_module: Record<string, MutationModuleSummary>;
  mutants: MutantRow[];
}

export interface CoverageMetricStat {
  covered: number;
  total: number;
  pct: number | null;
}

export interface ModuleCoverageStats {
  line: CoverageMetricStat;
  branch: CoverageMetricStat;
  toggle: CoverageMetricStat;
  expr: CoverageMetricStat;
}

export interface UncoveredPoint {
  file: string;
  line: number;
  metric: string;
  category: string;
  comment: string;
  explanation: string;
}

export interface VerilatorCoverageData {
  experiment_id: string;
  decision_id: string;
  status: string;
  verilator_version: string;
  aggregate: ModuleCoverageStats;
  modules: Record<string, ModuleCoverageStats>;
  uncovered_count: number;
  unexplained_gap_count: number;
  uncovered_points: UncoveredPoint[];
  negative_control_status: string;
}

export interface FunctionalCovergroupBin {
  name: string;
  description: string;
  hits: number;
}

export interface FunctionalCovergroup {
  name: string;
  bins_hit: number;
  bins_total: number;
  coverage_pct: number;
  bins: FunctionalCovergroupBin[];
}

export interface FunctionalCovergroupsData {
  total_bins: number;
  total_bins_hit: number;
  overall_coverage_pct: number;
  all_mandatory_hit: boolean;
  total_edges: number;
  mismatches: number;
  trace_sha256: string;
  master_seed_hex: string;
  num_random_programs: number;
  scenario_count: number;
  verilator_elapsed_s: number;
  covergroups: FunctionalCovergroup[];
}

export interface FormalSummaryData {
  eqy_v010_proven: number;
  eqy_v010_total: number;
  eqy_v010_unproven: number;
  eqy_chips_proven: number;
  eqy_mutant_status: string;
  e0073_status: string | null;
  e0073_prove_status: string | null;
  e0073_cover_status: string | null;
  e0073_mutant_status: string | null;
  e0073_theorems: string[];
  e0073_rtl_edges: number;
  e0073_netlist_edges: number;
}

export interface DvVerificationData {
  mutation_matrix: MutationMatrixData;
  verilator_coverage: VerilatorCoverageData;
  functional_covergroups: FunctionalCovergroupsData;
  formal_summary: FormalSummaryData;
}

export interface StudioData {
  presets: Preset[];
  dies: Record<string, DieData>;
  routed_summaries: Record<string, RoutedSummary>;
  z3_compiler: Z3CompilerData;
  formal_eqy?: FormalEqyData;
  lower_levels?: LowerLevelsData;
  pdn_signoff?: PdnSignoffData;
  cts_ocv_si?: CtsOcvSiData;
  foundry_signoff?: FoundrySignoffData;
  dv_verification?: DvVerificationData;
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
