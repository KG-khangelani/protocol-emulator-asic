// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useRef, useState } from 'react';
import { cssVar, isDarkTheme, setupCanvasHiDPI } from './canvasUtils';
import type { CritHop, DieData, StudioData } from './types';

interface Props {
  data: StudioData;
  themeKey: string;
}

const CAT_COLORS: Record<string, string> = {
  sram: '#7c3aed',
  ff_engine: '#0284c7',
  ff_program_store: '#2563eb',
  ff_data_store: '#0891b2',
  ff_input_sync: '#14b8a6',
  ff_other: '#0ea5e9',
  clock_tree: '#d97706',
  timing_buf: '#059669',
  io_buf: '#65a30d',
  antenna: '#ec4899',
  comb_engine: '#64748b',
  comb_program_store: '#475569',
  comb_data_store: '#334155',
  comb_logic: '#94a3b8',
};

const CAT_LABELS: Record<string, string> = {
  sram: 'SRAM 256×32 Macro',
  ff_engine: 'm1_engine Flip-Flops',
  ff_program_store: 'Program Store FFs',
  ff_data_store: 'Data Store FFs',
  ff_input_sync: '2-FF Input Sync',
  ff_other: 'Other Sequential',
  clock_tree: 'Clock Tree (CTS)',
  timing_buf: 'Timing / Hold Buffers',
  io_buf: 'I/O Buffers',
  antenna: 'Antenna Diodes',
  comb_engine: 'm1_engine Comb',
  comb_program_store: 'Store Comb',
  comb_data_store: 'Data Comb',
  comb_logic: 'General Comb Logic',
};

const METAL_META: { key: 'Metal2' | 'Metal3' | 'Metal4'; label: string; colorVar: string }[] = [
  { key: 'Metal2', label: 'Metal 2 Signal Tracks', colorVar: '--m2' },
  { key: 'Metal3', label: 'Metal 3 Signal Tracks', colorVar: '--m3' },
  { key: 'Metal4', label: 'Metal 4 Top Signal/CTS', colorVar: '--m4' },
];

function getViewport(die: DieData, zoomActive: boolean, w: number, h: number) {
  const pad = 22;
  const vx0 = 0;
  const vx1 = zoomActive ? 680 : die.die_um.x1;
  const vy0 = zoomActive ? 275 : 0;
  const vy1 = die.die_um.y1;
  const spanX = vx1 - vx0;
  const spanY = vy1 - vy0;
  const scale = Math.min((w - pad * 2) / spanX, (h - pad * 2) / spanY);
  const ox = (w - spanX * scale) / 2;
  const oy = (h - spanY * scale) / 2;
  return { vx0, vx1, vy0, vy1, scale, ox, oy };
}

function thermalRgba(t: number, alpha: number): string {
  const c = Math.max(0, Math.min(1, t));
  let r = 0, g = 0, b = 0;
  if (c < 0.33) {
    const u = c / 0.33;
    r = Math.round(14 + u * 22);
    g = Math.round(116 + u * 72);
    b = Math.round(180 - u * 40);
  } else if (c < 0.66) {
    const u = (c - 0.33) / 0.33;
    r = Math.round(36 + u * 209);
    g = Math.round(188 - u * 30);
    b = Math.round(140 - u * 116);
  } else {
    const u = (c - 0.66) / 0.34;
    r = Math.round(245 - u * 25);
    g = Math.round(158 - u * 120);
    b = Math.round(24 + u * 14);
  }
  return `rgba(${r},${g},${b},${alpha.toFixed(2)})`;
}

type HeatmapMode = 'none' | 'ir_vpwr' | 'ir_vgnd' | 'ir_surge' | 'cmp';

export function DieXRay({ data, themeKey }: Props) {
  const [variantKey, setVariantKey] = useState<string>('v0.1.0-submitted');
  const [zoomActive, setZoomActive] = useState(false);
  const [showCritSetup, setShowCritSetup] = useState(true);
  const [showCritHold, setShowCritHold] = useState(false);
  const [showCtsTree, setShowCtsTree] = useState(false);
  const [showSramBridges, setShowSramBridges] = useState(false);
  const [heatmapMode, setHeatmapMode] = useState<HeatmapMode>('none');
  const [cmpLayer, setCmpLayer] = useState<string>('Metal4');
  const [enabledCats, setEnabledCats] = useState<Set<string>>(() => new Set(Object.keys(CAT_LABELS)));
  const [enabledMetals, setEnabledMetals] = useState<Set<string>>(() => new Set(['Metal4']));
  const [hoverText, setHoverText] = useState('Hover die for (µm, µm)');
  const [critProgress, setCritProgress] = useState(1.0);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const animRef = useRef<number | null>(null);

  const die = data.dies[variantKey];
  const summary = data.routed_summaries[variantKey];

  const drawDie = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || !die) return;
    const { ctx, w, h } = setupCanvasHiDPI(canvas);
    const dark = isDarkTheme();

    ctx.fillStyle = cssVar('--bg');
    ctx.fillRect(0, 0, w, h);

    const vp = getViewport(die, zoomActive, w, h);
    const dw = die.die_um.x1;
    const dh = die.die_um.y1;
    const sx = (x: number) => vp.ox + (x - vp.vx0) * vp.scale;
    const sy = (y: number) => vp.oy + (vp.vy1 - y) * vp.scale;

    ctx.save();
    ctx.beginPath();
    ctx.rect(vp.ox, vp.oy, (vp.vx1 - vp.vx0) * vp.scale, (vp.vy1 - vp.vy0) * vp.scale);
    ctx.clip();

    // Die substrate & 8x4 Tiny Tapeout tile grid
    ctx.fillStyle = dark ? '#121215' : '#fafafa';
    ctx.fillRect(sx(0), sy(dh), dw * vp.scale, dh * vp.scale);
    ctx.strokeStyle = dark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
    ctx.lineWidth = 1;
    for (let gx = 1; gx < 8; gx++) {
      const x = sx((dw * gx) / 8);
      ctx.beginPath(); ctx.moveTo(x, sy(dh)); ctx.lineTo(x, sy(0)); ctx.stroke();
    }
    for (let gy = 1; gy < 4; gy++) {
      const y = sy((dh * gy) / 4);
      ctx.beginPath(); ctx.moveTo(sx(0), y); ctx.lineTo(sx(dw), y); ctx.stroke();
    }
    ctx.strokeStyle = cssVar('--border-strong');
    ctx.lineWidth = 1.5;
    ctx.strokeRect(sx(0), sy(dh), dw * vp.scale, dh * vp.scale);

    // SRAM macro
    if (die.sram_macro && enabledCats.has('sram')) {
      const m = die.sram_macro;
      const x = sx(m.x), y = sy(m.y + m.h), mw = m.w * vp.scale, mh = m.h * vp.scale;
      ctx.fillStyle = dark ? 'rgba(124,58,237,0.28)' : 'rgba(124,58,237,0.16)';
      ctx.fillRect(x, y, mw, mh);
      ctx.strokeStyle = cssVar('--sram');
      ctx.lineWidth = 1.8;
      ctx.strokeRect(x, y, mw, mh);
      ctx.fillStyle = cssVar('--ink');
      ctx.font = 'bold 12px ' + cssVar('--mono');
      ctx.fillText('RM_IHPSG13_1P_256x32 SRAM', x + 10, y + mh / 2 - 4);
      ctx.font = '10.5px ' + cssVar('--mono');
      ctx.fillStyle = cssVar('--muted');
      ctx.fillText(`${m.w.toFixed(1)} × ${m.h.toFixed(1)} µm (49,488.5 µm²)`, x + 10, y + mh / 2 + 12);
    }

    // Active placed standard cells
    const catNames = die.category_names;
    for (const [x, y, cw, ch, cid] of die.cells) {
      const cat = catNames[cid];
      if (!enabledCats.has(cat)) continue;
      ctx.fillStyle = CAT_COLORS[cat] || '#888';
      ctx.globalAlpha = cat.startsWith('comb_') ? 0.5 : 0.88;
      ctx.fillRect(sx(x), sy(y + ch), Math.max(1.2, cw * vp.scale), Math.max(1.6, ch * vp.scale));
    }
    ctx.globalAlpha = 1.0;

    // Real routed Metal2 / Metal3 / Metal4 DEF signal wire segments
    if (die.metal_wires?.rendered_segments) {
      for (const meta of METAL_META) {
        if (!enabledMetals.has(meta.key)) continue;
        const segs = die.metal_wires.rendered_segments[meta.key];
        if (!segs || segs.length === 0) continue;
        ctx.strokeStyle = cssVar(meta.colorVar);
        ctx.globalAlpha = meta.key === 'Metal4' ? 0.82 : 0.55;
        ctx.lineWidth = meta.key === 'Metal4' ? 1.25 : 0.85;
        ctx.beginPath();
        for (const [x0, y0, x1, y1] of segs) {
          ctx.moveTo(sx(x0), sy(y0));
          ctx.lineTo(sx(x1), sy(y1));
        }
        ctx.stroke();
      }
      ctx.globalAlpha = 1.0;
    }

    // 2D Physical Heatmap Underlay (OpenROAD PDNSim IR Drop OR KLayout 2D Local CMP Metal Density)
    if (heatmapMode !== 'none') {
      if (heatmapMode === 'cmp' && die.cmp_density_grid?.layers[cmpLayer]) {
        const cg = die.cmp_density_grid;
        const lay = cg.layers[cmpLayer];
        const maxV = Math.max(lay.max_pct, 1.0);
        for (let iy = 0; iy < cg.ny; iy++) {
          const wy0 = iy * cg.tile_um;
          const wy1 = Math.min(cg.die_h_um, wy0 + cg.tile_um);
          for (let ix = 0; ix < cg.nx; ix++) {
            const wx0 = ix * cg.tile_um;
            const wx1 = Math.min(cg.die_w_um, wx0 + cg.tile_um);
            const val = lay.grid[iy]?.[ix] ?? 0;
            const t = val / maxV;
            ctx.fillStyle = thermalRgba(t, 0.14 + 0.44 * t);
            ctx.fillRect(sx(wx0), sy(wy1), (wx1 - wx0) * vp.scale, (wy1 - wy0) * vp.scale);
          }
        }
      } else if (die.ir_heatmap) {
        const grid =
          heatmapMode === 'ir_vpwr'
            ? die.ir_heatmap.VPWR
            : heatmapMode === 'ir_vgnd'
              ? die.ir_heatmap.VGND
              : die.ir_heatmap.VPWR_surge ?? die.ir_heatmap.VPWR;
        if (grid) {
          const cwUm = grid.die_w_um / grid.nx;
          const chUm = grid.die_h_um / grid.ny;
          const maxMv = Math.max(grid.max_mv, 0.001);
          for (let iy = 0; iy < grid.ny; iy++) {
            const wy0 = iy * chUm;
            const wy1 = (iy + 1) * chUm;
            for (let ix = 0; ix < grid.nx; ix++) {
              const mv = grid.cells_max_mv[iy]?.[ix] ?? 0;
              if (mv <= 0) continue;
              const t = mv / maxMv;
              ctx.fillStyle = thermalRgba(t, 0.16 + 0.56 * t);
              ctx.fillRect(sx(ix * cwUm), sy(wy1), cwUm * vp.scale + 0.5, chUm * vp.scale + 0.5);
            }
          }
        }
      }
    }

    // Perimeter I/O pins
    ctx.fillStyle = cssVar('--accent');
    for (const pin of die.pins) {
      ctx.fillRect(sx(pin.x) - 2.5, sy(pin.y) - 2.5, 5, 5);
    }

    // 144 Custom Metal4 SRAM Collar Bridges + Metal4 PDN Stripes (E0079 Final ODB Audit)
    if (showSramBridges && die.pdn_stripes) {
      ctx.globalAlpha = 0.25;
      ctx.fillStyle = '#06b6d4';
      for (const [x0, y0, x1, y1] of die.pdn_stripes.VPWR_metal4) {
        ctx.fillRect(sx(x0), sy(y1), Math.max(1.2, (x1 - x0) * vp.scale), Math.max(1.2, (y1 - y0) * vp.scale));
      }
      ctx.fillStyle = '#f59e0b';
      for (const [x0, y0, x1, y1] of die.pdn_stripes.VGND_metal4) {
        ctx.fillRect(sx(x0), sy(y1), Math.max(1.2, (x1 - x0) * vp.scale), Math.max(1.2, (y1 - y0) * vp.scale));
      }
      ctx.globalAlpha = 0.96;
      ctx.fillStyle = '#06b6d4';
      for (const [x0, y0, x1, y1] of die.pdn_stripes.sram_bridges_vpwr) {
        ctx.fillRect(sx(x0), sy(y1), Math.max(2.0, (x1 - x0) * vp.scale), Math.max(2.0, (y1 - y0) * vp.scale));
      }
      ctx.fillStyle = '#f59e0b';
      for (const [x0, y0, x1, y1] of die.pdn_stripes.sram_bridges_vgnd) {
        ctx.fillRect(sx(x0), sy(y1), Math.max(2.0, (x1 - x0) * vp.scale), Math.max(2.0, (y1 - y0) * vp.scale));
      }
      ctx.globalAlpha = 1.0;
    }

    // Physical CTS Clock-Tree Graph (Root -> 76 Active Buffers -> 353 FF + 1 SRAM Sinks · E0080)
    if (showCtsTree && die.cts_tree) {
      const cts = die.cts_tree;
      for (const [x0, y0, x1, y1, depth, kindIdx] of cts.edges) {
        ctx.strokeStyle = kindIdx === 4 ? '#a855f7' : kindIdx === 1 ? '#f59e0b' : 'rgba(14,165,233,0.58)';
        ctx.lineWidth = kindIdx === 1 ? Math.max(1.1, 2.2 - depth * 0.2) : kindIdx === 4 ? 2.2 : 0.85;
        ctx.beginPath();
        ctx.moveTo(sx(x0), sy(y0));
        ctx.lineTo(sx(x1), sy(y1));
        ctx.stroke();
      }
      for (const [nx, ny, kindIdx, arrPs] of cts.nodes) {
        if (kindIdx === 0) {
          ctx.fillStyle = '#ef4444';
          ctx.beginPath();
          ctx.arc(sx(nx), sy(ny), 5.5, 0, Math.PI * 2);
          ctx.fill();
        } else if (kindIdx === 1) {
          ctx.fillStyle = '#f59e0b';
          ctx.fillRect(sx(nx) - 2.3, sy(ny) - 2.3, 4.6, 4.6);
        } else if (kindIdx === 3 || kindIdx === 4) {
          const t = arrPs > 0 ? Math.max(0, Math.min(1, (arrPs - 818) / (1004 - 818))) : 0.5;
          ctx.fillStyle = kindIdx === 4 ? '#a855f7' : thermalRgba(t, 0.95);
          ctx.beginPath();
          ctx.arc(sx(nx), sy(ny), kindIdx === 4 ? 5.0 : 2.1, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    // Critical path overlay
    const drawPath = (hops: CritHop[] | undefined, color: string, prog: number) => {
      if (!hops || hops.length < 2) return;
      const maxSeg = Math.max(1, Math.floor((hops.length - 1) * prog));
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(sx(hops[0].x), sy(hops[0].y));
      for (let i = 1; i <= maxSeg; i++) ctx.lineTo(sx(hops[i].x), sy(hops[i].y));
      ctx.stroke();
      for (let i = 0; i <= maxSeg; i++) {
        ctx.fillStyle = i === 0 ? cssVar('--sram') : i === maxSeg ? color : '#ffffff';
        ctx.beginPath();
        ctx.arc(sx(hops[i].x), sy(hops[i].y), i === maxSeg ? 4.8 : 2.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.2;
        ctx.stroke();
      }
      const tip = hops[maxSeg];
      ctx.fillStyle = color;
      ctx.font = 'bold 11.5px ' + cssVar('--mono');
      ctx.fillText(
        `${tip.arrival_ns.toFixed(2)} ns (${tip.inst})`,
        Math.min(w - 190, sx(tip.x) + 8),
        Math.max(18, sy(tip.y) - 7),
      );
    };

    if (showCritSetup) drawPath(die.critical_path_coords.slow_setup_r2r, cssVar('--crit'), critProgress);
    if (showCritHold) drawPath(die.critical_path_coords.fast_hold_all, cssVar('--clock'), 1.0);
    ctx.restore();
  }, [die, zoomActive, enabledCats, enabledMetals, showCritSetup, showCritHold, showCtsTree, showSramBridges, heatmapMode, cmpLayer, critProgress]);

  useEffect(() => {
    const raf = requestAnimationFrame(drawDie);
    window.addEventListener('resize', drawDie);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', drawDie);
    };
  }, [drawDie, themeKey]);

  useEffect(() => {
    return () => {
      if (animRef.current !== null) cancelAnimationFrame(animRef.current);
    };
  }, []);

  const animateCriticalPath = () => {
    if (animRef.current !== null) cancelAnimationFrame(animRef.current);
    setShowCritSetup(true);
    const t0 = performance.now();
    const dur = 2400;
    const step = (now: number) => {
      const p = Math.min(1, (now - t0) / dur);
      setCritProgress(p);
      if (p < 1) animRef.current = requestAnimationFrame(step);
    };
    animRef.current = requestAnimationFrame(step);
  };

  const toggleCat = (cat: string) => {
    setEnabledCats((prev) => {
      const next = new Set(prev);
      if (next.has(cat)) next.delete(cat); else next.add(cat);
      return next;
    });
  };

  const toggleMetal = (layer: string) => {
    setEnabledMetals((prev) => {
      const next = new Set(prev);
      if (next.has(layer)) next.delete(layer); else next.add(layer);
      return next;
    });
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!die || !canvasRef.current) return;
    const rect = canvasRef.current.getBoundingClientRect();
    const vp = getViewport(die, zoomActive, rect.width, rect.height);
    const ux = vp.vx0 + (e.clientX - rect.left - vp.ox) / vp.scale;
    const uy = vp.vy1 - (e.clientY - rect.top - vp.oy) / vp.scale;
    if (ux >= 0 && ux <= die.die_um.x1 && uy >= 0 && uy <= die.die_um.y1) {
      const m = die.sram_macro;
      const inSram = m && ux >= m.x && ux <= m.x + m.w && uy >= m.y && uy <= m.y + m.h;
      let extra = inSram ? ' · RM_IHPSG13_1P_256x32 SRAM' : '';
      if (heatmapMode === 'cmp' && die.cmp_density_grid?.layers[cmpLayer]) {
        const cg = die.cmp_density_grid;
        const ix = Math.min(cg.nx - 1, Math.max(0, Math.floor(ux / cg.tile_um)));
        const iy = Math.min(cg.ny - 1, Math.max(0, Math.floor(uy / cg.tile_um)));
        const pct = cg.layers[cmpLayer].grid[iy]?.[ix];
        if (pct !== undefined) extra += ` · ${cmpLayer} CMP ${pct.toFixed(1)}%`;
      } else if (heatmapMode !== 'none' && die.ir_heatmap) {
        const g =
          heatmapMode === 'ir_vpwr'
            ? die.ir_heatmap.VPWR
            : heatmapMode === 'ir_vgnd'
              ? die.ir_heatmap.VGND
              : die.ir_heatmap.VPWR_surge ?? die.ir_heatmap.VPWR;
        if (g) {
          const ix = Math.min(g.nx - 1, Math.max(0, Math.floor((ux / g.die_w_um) * g.nx)));
          const iy = Math.min(g.ny - 1, Math.max(0, Math.floor((uy / g.die_h_um) * g.ny)));
          const mv = g.cells_max_mv[iy]?.[ix];
          if (mv !== undefined) extra += ` · IR ${mv.toFixed(3)} mV`;
        }
      }
      setHoverText(`(${ux.toFixed(1)} µm, ${uy.toFixed(1)} µm)${extra}`);
    }
  };

  const p0 = summary?.critical_paths.slow_setup_top3_r2r?.[0];
  const fm = summary?.flow_metrics;
  const typP50 = summary?.corners.nom_typ_1p20V_25C.power_sweep.find((r) => Math.abs(r.freq_mhz - 50.0) < 0.1);
  const refSummary = data.routed_summaries['v0.1.0-submitted'];

  return (
    <div>
      <div className="control-bar">
        <div className="field">
          <label htmlFor="die-variant-select">Routed 130 nm CMOS5L Silicon Layout</label>
          <select
            id="die-variant-select"
            value={variantKey}
            onChange={(e) => {
              setVariantKey(e.target.value);
              setCritProgress(1.0);
            }}
          >
            {Object.entries(data.dies).map(([k, v]) => (
              <option key={k} value={k}>{v.label}</option>
            ))}
          </select>
        </div>

        <div className="field">
          <label>Viewport &amp; Critical-Path Overlay</label>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            <button type="button" className="btn btn-sm" onClick={() => setZoomActive((z) => !z)}>
              {zoomActive ? 'Show Full 8×4 Die' : 'Zoom to Active Silicon'}
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={animateCriticalPath}>
              Animate Setup Path
            </button>
            <label className="layer-item" style={{ margin: 0 }}>
              <input type="checkbox" checked={showCritSetup} onChange={(e) => setShowCritSetup(e.target.checked)} />
              Slow Setup Path
            </label>
            <label className="layer-item" style={{ margin: 0 }}>
              <input type="checkbox" checked={showCritHold} onChange={(e) => setShowCritHold(e.target.checked)} />
              Fast Hold Path
            </label>
          </div>
        </div>

        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
          <span className="badge badge-neutral">{hoverText}</span>
        </div>
      </div>

      <div className="die-layout">
        <div className="card">
          <div className="card-head">
            <span className="card-title">IHP 130 nm SG13CMOS5L Routed Die (1724.16 × 710.64 µm · 8×4 Tiles)</span>
            <span className="badge badge-info">
              {die?.active_cell_count.toLocaleString()} active cells · {fm?.stdcell_area_um2.toLocaleString()} µm² stdcells
            </span>
          </div>
          <canvas ref={canvasRef} className="die-canvas" onMouseMove={handleMouseMove} />

          {/* Physical Signoff Overlays: PDNSim IR Heatmap, 144 SRAM Bridges, CTS Clock Tree, KLayout 2D CMP */}
          {(die?.ir_heatmap || die?.cts_tree || die?.cmp_density_grid) && (
            <div className="card-body" style={{ borderTop: '1px solid var(--border)', padding: '10px 13px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 7, flexWrap: 'wrap', gap: 8 }}>
                <span style={{ fontSize: 11.5, color: 'var(--muted)', fontWeight: 700, textTransform: 'uppercase' }}>
                  Physical Tape-Out Overlays (E0079 PDN/IR · E0080 CTS Tree · E0081 Local CMP)
                </span>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                  <select
                    aria-label="Physical die heatmap overlay"
                    value={heatmapMode}
                    onChange={(e) => setHeatmapMode(e.target.value as HeatmapMode)}
                    style={{ fontSize: 11.5, padding: '3px 7px' }}
                  >
                    <option value="none">Heatmap: Off</option>
                    {die.ir_heatmap && <option value="ir_vpwr">PDNSim VPWR IR Drop (0.238 mV nom)</option>}
                    {die.ir_heatmap && <option value="ir_vgnd">PDNSim VGND Bounce (0.188 mV nom)</option>}
                    {die.ir_heatmap?.VPWR_surge && <option value="ir_surge">PDNSim 100% Surge IR (0.838 mV)</option>}
                    {die.cmp_density_grid && <option value="cmp">KLayout 2D Local CMP Density (100 µm)</option>}
                  </select>
                  {heatmapMode === 'cmp' && die.cmp_density_grid && (
                    <select
                      aria-label="CMP density layer"
                      value={cmpLayer}
                      onChange={(e) => setCmpLayer(e.target.value)}
                      style={{ fontSize: 11.5, padding: '3px 7px' }}
                    >
                      {Object.keys(die.cmp_density_grid.layers)
                        .filter((l) => l !== 'TopMetal1')
                        .map((l) => (
                          <option key={l} value={l}>
                            {l} ({die.cmp_density_grid!.layers[l].global_pct.toFixed(1)}% glob · max {die.cmp_density_grid!.layers[l].max_pct.toFixed(1)}%)
                          </option>
                        ))}
                    </select>
                  )}
                  {die.cts_tree && (
                    <label className="layer-item" style={{ margin: 0 }}>
                      <input type="checkbox" checked={showCtsTree} onChange={(e) => setShowCtsTree(e.target.checked)} />
                      CTS Clock Tree ({die.cts_tree.cts_buffer_count} buf → {die.cts_tree.ff_sink_count + 1} sinks)
                    </label>
                  )}
                  {die.pdn_stripes && (
                    <label className="layer-item" style={{ margin: 0 }}>
                      <input type="checkbox" checked={showSramBridges} onChange={(e) => setShowSramBridges(e.target.checked)} />
                      144 Custom Metal4 SRAM Bridges
                    </label>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Real Routed Metal2-Metal4 DEF Wire Toggles */}
          {die?.metal_wires && (
            <div className="card-body" style={{ borderTop: '1px solid var(--border)', padding: '10px 13px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 7, flexWrap: 'wrap', gap: 8 }}>
                <span style={{ fontSize: 11.5, color: 'var(--muted)', fontWeight: 700, textTransform: 'uppercase' }}>
                  Real Routed Signal Metal Layers (Extracted from DEF NETS · E0078)
                </span>
                <div style={{ display: 'flex', gap: 5 }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setEnabledMetals(new Set(['Metal2', 'Metal3', 'Metal4']))}
                  >
                    All Metal2–4 On
                  </button>
                  <button type="button" className="btn btn-sm" onClick={() => setEnabledMetals(new Set())}>
                    Hide Wires
                  </button>
                </div>
              </div>
              <div className="layer-list">
                {METAL_META.map((m) => {
                  const mm = die.metal_wires!.total_length_mm[m.key] ?? 0;
                  const segs = die.metal_wires!.total_segment_counts[m.key] ?? 0;
                  return (
                    <label key={m.key} className="layer-item">
                      <input
                        type="checkbox"
                        checked={enabledMetals.has(m.key)}
                        onChange={() => toggleMetal(m.key)}
                      />
                      <span className="swatch" style={{ background: `var(${m.colorVar})` }} />
                      <span>{m.label} ({mm.toFixed(1)} mm · {segs.toLocaleString()} seg)</span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          <div className="card-body" style={{ borderTop: '1px solid var(--border)', padding: '10px 13px' }}>
            <div style={{ fontSize: 11.5, color: 'var(--muted)', marginBottom: 7, fontWeight: 700, textTransform: 'uppercase' }}>
              Physical Cell Layers (Extracted from Routed DEF)
            </div>
            <div className="layer-list">
              {die?.category_names.map((cat) => (
                <label key={cat} className="layer-item">
                  <input type="checkbox" checked={enabledCats.has(cat)} onChange={() => toggleCat(cat)} />
                  <span className="swatch" style={{ background: CAT_COLORS[cat] || '#888' }} />
                  <span>{CAT_LABELS[cat] || cat} ({die.category_counts[cat] || 0})</span>
                </label>
              ))}
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div className="card">
            <div className="card-head"><span className="card-title">Slow-Corner Setup Critical Path Anatomy</span></div>
            <div className="card-body">
              {p0 && summary && (() => {
                const bd = p0.breakdown_ns;
                const totalData = bd.sram_access_clk_to_q + bd.combinational_cells + bd.interconnect_rc;
                const sramPct = totalData > 0 ? ((bd.sram_access_clk_to_q / totalData) * 100).toFixed(1) : '0';
                const epLabel = p0.endpoint_rtl_reg ? `${p0.endpoint_rtl_reg} (${p0.endpoint})` : p0.endpoint;
                return (
                  <>
                    <div className="mono" style={{ fontSize: 12, marginBottom: 8 }}>
                      <strong>{p0.startpoint}</strong> → <strong>{epLabel}</strong>
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 7, fontSize: 12 }} className="mono">
                      <div className="reg-cell"><div className="reg-label">50 MHz Slow Slack</div><div className="reg-val" style={{ color: 'var(--ok)' }}>+{p0.slack_ns.toFixed(4)} ns</div></div>
                      <div className="reg-cell"><div className="reg-label">Slow Core Fmax</div><div className="reg-val">{summary.corners.nom_slow_1p08V_125C.fmax_reg_to_reg.fmax_mhz.toFixed(2)} MHz</div></div>
                      <div className="reg-cell"><div className="reg-label">SRAM A_CLK→A_DOUT</div><div className="reg-val" style={{ color: 'var(--sram)' }}>{bd.sram_access_clk_to_q.toFixed(3)} ns ({sramPct}%)</div></div>
                      <div className="reg-cell"><div className="reg-label">Comb Logic + RC</div><div className="reg-val">{bd.combinational_cells.toFixed(3)} + {bd.interconnect_rc.toFixed(3)} ns</div></div>
                      <div className="reg-cell"><div className="reg-label">Fast Hold Cliff</div><div className="reg-val" style={{ color: 'var(--warn)' }}>{summary.corners.nom_fast_1p32V_m40C.hold_max_clock_uncertainty_ns.toFixed(3)} ns</div></div>
                      <div className="reg-cell"><div className="reg-label">Stages / Hops</div><div className="reg-val">{p0.stage_count} stages</div></div>
                    </div>
                  </>
                );
              })()}
            </div>
          </div>

          <div className="card">
            <div className="card-head"><span className="card-title">Routed Physical Summary</span></div>
            <div className="card-body">
              {fm && die && (
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 7, fontSize: 12 }} className="mono">
                  <div className="reg-cell"><div className="reg-label">Active / Die Util</div><div className="reg-val">{((fm.total_active_area_um2 / die.die_um.area_um2) * 100).toFixed(2)}%</div></div>
                  <div className="reg-cell"><div className="reg-label">Routed Wirelength</div><div className="reg-val">{(fm.routed_wirelength_um / 1000).toFixed(2)} mm</div></div>
                  <div className="reg-cell"><div className="reg-label">Typ Power @ 50 MHz</div><div className="reg-val">{typP50 ? `${typP50.total_mw.toFixed(3)} mW` : '—'}</div></div>
                  <div className="reg-cell"><div className="reg-label">Worst IR Drop</div><div className="reg-val">{fm.ir_drop_worst_mv ?? '—'} mV</div></div>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <span className="card-title">Full-Flow IHP 130 nm SG13CMOS5L Routed Pareto Comparison (E0074 + E0075)</span>
          <span className="badge badge-ok">Exact SramPortsClassic 8×4 Flow</span>
        </div>
        <div className="card-body" style={{ padding: 0, overflowX: 'auto' }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Routed 130 nm Chip (8×4 Die + 256×32 SRAM)</th>
                <th className="num">FFs</th>
                <th className="num">Stdcell (µm²)</th>
                <th className="num">Total Active (µm²)</th>
                <th className="num">Wire (mm)</th>
                <th className="num">Slow Fmax</th>
                <th className="num">Typ Fmax</th>
                <th className="num">Hold Cliff</th>
                <th className="num">Typ Power @ 50 MHz</th>
                <th className="num">DRC / LVS</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(data.routed_summaries).map(([key, s]) => {
                const sfm = s.flow_metrics;
                const area = sfm.stdcell_area_um2;
                const delta =
                  refSummary && key !== 'v0.1.0-submitted'
                    ? ` (${(((area - refSummary.flow_metrics.stdcell_area_um2) / refSummary.flow_metrics.stdcell_area_um2) * 100).toFixed(2)}%)`
                    : '';
                const ffs = s.sequential_cell_count ?? (key === 'v0.1.0-submitted' ? 353 : '—');
                const wl = (sfm.routed_wirelength_um / 1000).toFixed(2);
                const wlDelta =
                  refSummary && key !== 'v0.1.0-submitted'
                    ? ` (${(((sfm.routed_wirelength_um - refSummary.flow_metrics.routed_wirelength_um) / refSummary.flow_metrics.routed_wirelength_um) * 100).toFixed(1)}%)`
                    : '';
                const sf = s.corners.nom_slow_1p08V_125C.fmax_full_chip.fmax_mhz.toFixed(2);
                const tf = s.corners.nom_typ_1p20V_25C.fmax_full_chip.fmax_mhz.toFixed(2);
                const hc = s.corners.nom_fast_1p32V_m40C.hold_max_clock_uncertainty_ns.toFixed(3);
                const p50 = s.corners.nom_typ_1p20V_25C.power_sweep.find((r) => Math.abs(r.freq_mhz - 50.0) < 0.1);
                const clean = sfm.route_drc_errors === 0 && (s.klayout_drc_errors ?? 0) === 0 && (s.lvs_errors ?? 0) === 0;
                return (
                  <tr key={key}>
                    <td><strong>{data.dies[key]?.label || key}</strong></td>
                    <td className="num">{ffs}</td>
                    <td className="num">{area.toLocaleString()}{delta}</td>
                    <td className="num">{sfm.total_active_area_um2.toLocaleString()}</td>
                    <td className="num">{wl}{wlDelta}</td>
                    <td className="num">{sf} MHz</td>
                    <td className="num">{tf} MHz</td>
                    <td className="num">{hc} ns</td>
                    <td className="num">{p50 ? `${p50.total_mw.toFixed(3)} mW` : '—'}</td>
                    <td className="num">
                      <span className={`badge ${clean ? 'badge-ok' : 'badge-warn'}`}>{clean ? '0 / 0 CLEAN' : 'CHECK'}</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
