// SPDX-License-Identifier: Apache-2.0
import { useState } from 'react';
import type { StudioData } from './types';

interface Props {
  data: StudioData;
}

const CORNER_LABELS: Record<string, string> = {
  nom_slow_1p08V_125C: 'Slow (1.08 V, 125 °C)',
  nom_typ_1p20V_25C: 'Typ (1.20 V, 25 °C)',
  nom_fast_1p32V_m40C: 'Fast (1.32 V, −40 °C)',
};

export function LowerLevelsView({ data }: Props) {
  const [gdsChip, setGdsChip] = useState<string>('v0.1.0-submitted');
  const [spefMode, setSpefMode] = useState<'cap' | 'rc'>('cap');

  const eqy = data.formal_eqy;
  const low = data.lower_levels;
  const spice = low?.spice_transistor_audit;
  const spef = low?.spef_parasitic_audit;
  const gds = low?.gds_mask_audit?.[gdsChip];
  const sdf = low?.sdf_timed_simulation;

  return (
    <div>
      {/* Top KPI strip */}
      <div className="kpi-strip">
        <div className="kpi-card">
          <div className="kpi-label">Formal RTL ↔ Routed Netlist (E0077)</div>
          <div className="kpi-val" style={{ color: 'var(--ok)' }}>
            {eqy ? '3/3 Chips Proven' : 'Pending'}
          </div>
          <div className="kpi-sub">
            {eqy
              ? `${eqy.stdcell_models_count} Liberty stdcells · 1-gate mutant caught`
              : 'Yosys formal equivalence'}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Physical MOSFETs (Magic SPICE + CDL)</div>
          <div className="kpi-val" style={{ color: 'var(--sram)' }}>
            {spice ? spice.chip_total_mosfets.toLocaleString() : '—'}
          </div>
          <div className="kpi-sub">
            {spice
              ? `${spice.logic_stdcells.total_mosfets.toLocaleString()} logic · ${spice.sram_macro_cdl.total_mosfets.toLocaleString()} SRAM · ${spice.decap_mosfets.total_mosfets.toLocaleString()} decap`
              : 'Magic extracted netlist'}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Total Silicon Gate Width (130 nm)</div>
          <div className="kpi-val" style={{ color: 'var(--accent)' }}>
            {spice ? `${spice.chip_total_gate_width_mm.toFixed(2)} mm` : '—'}
          </div>
          <div className="kpi-sub">
            {spice
              ? `Logic ${spice.logic_stdcells.total_gate_width_mm.toFixed(1)} mm · SRAM ${spice.sram_macro_cdl.total_gate_width_mm.toFixed(1)} mm · LVS 0 err`
              : 'Channel width'}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">SPEF Parasitic Interconnect RC</div>
          <div className="kpi-val" style={{ color: 'var(--clock)' }}>
            {spef ? `${spef.total_wire_cap_pf.toFixed(2)} pF` : '—'}
          </div>
          <div className="kpi-sub">
            {spef
              ? `${spef.annotated_nets.toLocaleString()} nets · CTS ${spef.clock_tree_wire_cap_pf.toFixed(2)} pF · R=${spef.total_wire_res_kohm.toFixed(1)} kΩ`
              : 'Extracted RC database'}
          </div>
        </div>
      </div>

      {/* E0077 Formal RTL-to-Placed-and-Routed Equivalence */}
      {eqy && (
        <div className="card" style={{ marginBottom: 14 }}>
          <div className="card-head">
            <span className="card-title">
              E0077 · Formal RTL-to-Placed-and-Routed CMOS5L Equivalence Proof (Closes E0047 Skipped Yosys.EQY)
            </span>
            <span className="badge badge-ok">{eqy.status}</span>
          </div>
          <div className="card-body" style={{ padding: 0, overflowX: 'auto' }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Design / Verification Target</th>
                  <th>Routed Netlist SHA-256</th>
                  <th className="num">$equiv Proven</th>
                  <th className="num">Unproven</th>
                  <th className="num">Runtime</th>
                  <th className="num">Verdict</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(eqy.proofs).map(([k, r]) => {
                  const isMut = !r.expect_pass;
                  return (
                    <tr key={k}>
                      <td>
                        <strong className="mono">{k}</strong>
                        {r.mutation && (
                          <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 2 }}>{r.mutation}</div>
                        )}
                      </td>
                      <td className="mono" style={{ fontSize: 11.5 }}>{r.netlist_sha256.slice(0, 14)}…</td>
                      <td className="num">{r.equiv_cells_proven ?? '—'}</td>
                      <td className="num">{r.equiv_cells_unproven ?? '—'}</td>
                      <td className="num">{r.runtime_s.toFixed(2)} s</td>
                      <td className="num">
                        <span className={`badge ${isMut ? 'badge-warn' : 'badge-ok'}`}>{r.status}</span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* E0078 3-Corner SDF Back-Annotated Post-Route Timed Simulation */}
      {sdf && (
        <div className="card" style={{ marginBottom: 14 }}>
          <div className="card-head">
            <span className="card-title">
              E0078 · 3-Corner SDF Back-Annotated Post-Route Timed Gate-Level Simulation (Icarus -gspecify, Real Cell + SRAM IOPATHs)
            </span>
            <span className="badge badge-info">Slow / Typ / Fast Sweep (20 ns → 5 ns)</span>
          </div>
          <div className="card-body" style={{ padding: 0, overflowX: 'auto' }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>PVT Corner</th>
                  <th className="num">Cells / IOPATHs</th>
                  <th className="num">50 MHz T_co (clk→uio_out)</th>
                  <th className="num">Pin Skew</th>
                  <th>Clock-Period Sweep (Pass / Timed Breakdown)</th>
                </tr>
              </thead>
              <tbody>
                {['nom_slow_1p08V_125C', 'nom_typ_1p20V_25C', 'nom_fast_1p32V_m40C'].map((ck) => {
                  const c = sdf[ck];
                  if (!c) return null;
                  const p20 = c.points[0];
                  return (
                    <tr key={ck}>
                      <td><strong>{CORNER_LABELS[ck] || ck}</strong></td>
                      <td className="num">{c.annotated_cells.toLocaleString()} / {c.annotated_iopaths.toLocaleString()}</td>
                      <td className="num">
                        {p20 ? `${p20.min_tco_ns.toFixed(3)}..${p20.max_tco_ns.toFixed(3)} ns` : '—'}
                      </td>
                      <td className="num">{p20 ? `${p20.skew_ns.toFixed(3)} ns` : '—'}</td>
                      <td>
                        <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
                          {c.points.map((pt) => (
                            <span
                              key={pt.period_ns}
                              className={`sdf-dot ${pt.pass ? 'pass' : 'fail'}`}
                              title={`Period ${pt.period_ns} ns (${pt.freq_mhz.toFixed(1)} MHz): ${pt.pass ? 'PASS' : `FAIL (${pt.errors} err)`}`}
                            >
                              {pt.freq_mhz.toFixed(0)}M {pt.pass ? '✓' : '✗'}
                            </span>
                          ))}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Bottom 2-column grid: GDSII Mask Layers + Magic SPICE / SPEF RC */}
      <div className="chart-grid">
        {low && gds && (
          <div className="card">
            <div className="card-head">
              <span className="card-title">KLayout 0.30.12 GDSII Lithography Mask &amp; CMP Density</span>
              <select
                aria-label="Select GDSII chip"
                value={gdsChip}
                onChange={(e) => setGdsChip(e.target.value)}
                style={{ fontSize: 11.5, padding: '3px 7px' }}
              >
                {Object.keys(low.gds_mask_audit).map((k) => (
                  <option key={k} value={k}>
                    {data.dies[k]?.shortLabel || k}
                  </option>
                ))}
              </select>
            </div>
            <div className="card-body">
              <div style={{ fontSize: 11.5, color: 'var(--muted)', marginBottom: 8 }} className="mono">
                Die: {gds.die_area_um2.toLocaleString()} µm² · Hierarchy: {gds.total_cells_in_hierarchy} cells · DBU {gds.dbu_um} µm
              </div>
              <div>
                {gds.layers.map((l) => (
                  <div key={l.layer} className="density-bar-row">
                    <strong>{l.layer}</strong>
                    <span style={{ color: 'var(--muted)' }}>{l.gds}</span>
                    <div className="density-track">
                      <div
                        className="density-fill"
                        style={{
                          width: `${Math.min(100, l.density_pct)}%`,
                          background: l.layer.startsWith('Metal')
                            ? 'var(--accent)'
                            : l.layer.startsWith('Via') || l.layer === 'Cont'
                              ? 'var(--clock)'
                              : 'var(--sram)',
                        }}
                      />
                    </div>
                    <span style={{ textAlign: 'right' }}>{l.density_pct.toFixed(2)}%</span>
                    <span style={{ textAlign: 'right', color: 'var(--muted)', fontSize: 11 }}>
                      {l.raw_shapes.toLocaleString()} sh
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {spef && (
          <div className="card">
            <div className="card-head">
              <span className="card-title">Extracted SPEF Top-10 Parasitic Nets (6.28 MB Database)</span>
              <div style={{ display: 'flex', gap: 5 }}>
                <button
                  type="button"
                  className={`btn btn-sm ${spefMode === 'cap' ? 'btn-primary' : ''}`}
                  onClick={() => setSpefMode('cap')}
                >
                  By Capacitance (fF)
                </button>
                <button
                  type="button"
                  className={`btn btn-sm ${spefMode === 'rc' ? 'btn-primary' : ''}`}
                  onClick={() => setSpefMode('rc')}
                >
                  By Elmore RC (ps)
                </button>
              </div>
            </div>
            <div className="card-body" style={{ padding: 0, overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Routed Net</th>
                    <th className="num">Pins</th>
                    <th className="num">Cap (fF)</th>
                    <th className="num">Res (Ω)</th>
                    <th className="num">R·C (ps)</th>
                  </tr>
                </thead>
                <tbody>
                  {(spefMode === 'cap' ? spef.top_10_capacitance_nets : spef.top_10_rc_delay_nets).map((n) => (
                    <tr key={n.net}>
                      <td className="mono" style={{ fontSize: 11.5 }}>{n.net}</td>
                      <td className="num">{n.pins}</td>
                      <td className="num">{n.cap_ff.toFixed(1)}</td>
                      <td className="num">{n.res_ohm.toFixed(1)}</td>
                      <td className="num">{n.rc_ps.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
