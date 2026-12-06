// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from 'react';
import { DieXRay } from './DieXRay';
import { LiveLab } from './LiveLab';
import { LowerLevelsView } from './LowerLevelsView';
import { PhysicsView } from './PhysicsView';
import type { StudioData } from './types';

type TabKey = 'lab' | 'die' | 'physics' | 'lower';

const THEME_STORAGE_KEY = 'protocol-atlas-theme';

export function StudioApp() {
  const [data, setData] = useState<StudioData | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabKey>('lab');
  const [selectedPresetId, setSelectedPresetId] = useState<string | null>(null);
  const [theme, setTheme] = useState<string>(() => document.documentElement.dataset.theme || 'light');

  useEffect(() => {
    let active = true;
    fetch('./studio_data.json')
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<StudioData>;
      })
      .then((json) => {
        if (!active) return;
        setData(json);
        setSelectedPresetId(json.presets[0]?.id ?? null);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setLoadError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      active = false;
    };
  }, []);

  const toggleTheme = () => {
    const next = theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      /* ignore storage failure */
    }
    setTheme(next);
  };

  const handleOpenPresetInLab = (presetId: string) => {
    setSelectedPresetId(presetId);
    setTab('lab');
    window.scrollTo({ top: 0, behavior: 'instant' });
  };

  const switchTab = (next: TabKey) => {
    setTab(next);
    window.scrollTo({ top: 0, behavior: 'instant' });
  };

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">0x22</div>
          <div>
            <div className="brand-title">Protocol Emulator ASIC · Silicon Studio</div>
            <div className="brand-sub">
              React 19 · od128-sram-v1 · 130 nm CMOS5L · OpenSTA · Z3 · EQY · SDF · GDSII
            </div>
          </div>
        </div>

        <nav className="nav-tabs" role="tablist" aria-label="Studio workspace views">
          <button
            type="button"
            className={`tab-btn ${tab === 'lab' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'lab'}
            onClick={() => switchTab('lab')}
          >
            Live Silicon Lab
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'die' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'die'}
            onClick={() => switchTab('die')}
          >
            130 nm Die X-Ray &amp; Metal2–4
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'physics' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'physics'}
            onClick={() => switchTab('physics')}
          >
            PVT Fmax, Power &amp; Z3 Bounds
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'lower' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'lower'}
            onClick={() => switchTab('lower')}
          >
            Lower Levels (EQY · SDF · GDSII)
          </button>
        </nav>

        <div className="top-actions">
          <a className="pill-link" href="../">Showcase</a>
          <a className="pill-link" href="../atlas/">Atlas</a>
          <button type="button" className="btn" id="theme-toggle" onClick={toggleTheme} title="Toggle light/dark theme">
            {theme === 'dark' ? 'Light' : 'Dark'}
          </button>
        </div>
      </header>

      <main className="shell">
        {loadError && <div className="asm-error">Failed to load studio_data.json: {loadError}</div>}
        {!data && !loadError && (
          <div className="card">
            <div className="card-body mono">Loading 130 nm CMOS5L silicon datasets &amp; verified firmware presets…</div>
          </div>
        )}

        {data && tab === 'lab' && (
          <LiveLab
            data={data}
            themeKey={theme}
            presetId={selectedPresetId || data.presets[0].id}
            onSelectPresetId={setSelectedPresetId}
          />
        )}
        {data && tab === 'die' && <DieXRay data={data} themeKey={theme} />}
        {data && tab === 'physics' && (
          <PhysicsView data={data} themeKey={theme} onOpenPresetInLab={handleOpenPresetInLab} />
        )}
        {data && tab === 'lower' && <LowerLevelsView data={data} />}

        <footer className="honest-footer">
          <span>
            <strong>Qualification Boundary:</strong> Live simulator cross-verified 0-mismatch against production RTL (
            <code>src/*.v</code>) and <code>v0.1.0</code> submitted netlist (E0073). Formal EQY proves RTL↔routed-netlist
            equivalence (blackbox SRAM boundary, E0077). OpenSTA <code>Fmax</code>/power (E0074) and SDF cell-IOPATH timed
            sim (E0078) are post-route signoff models — not measured fabricated silicon.
          </span>
          <span>
            Fabricated silicon: <strong>NOT EVALUATED</strong> · Production lock (<code>v0.1.0</code>):{' '}
            <strong>UNCHANGED</strong>
          </span>
        </footer>
      </main>
    </>
  );
}
