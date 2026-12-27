// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from 'react';
import { AtlasEmbeddedView } from './AtlasEmbeddedView';
import { VerificationDVView } from './components/VerificationDVView';
import { DieXRay } from './DieXRay';
import { LiveLab } from './LiveLab';
import { LowerLevelsView } from './LowerLevelsView';
import { PhysicsView } from './PhysicsView';
import { SignoffView } from './SignoffView';
import type { StudioData } from './types';

type TabKey = 'lab' | 'dv' | 'die' | 'physics' | 'lower' | 'signoff' | 'atlas';

const STUDIO_TABS: readonly TabKey[] = ['lab', 'dv', 'die', 'physics', 'lower', 'signoff', 'atlas'];
const THEME_STORAGE_KEY = 'protocol-atlas-theme';

function readInitialTab(): TabKey {
  const params = new URLSearchParams(window.location.hash.slice(1));
  if (params.has('view')) return 'atlas';
  const requested = params.get('tab');
  if (requested && (STUDIO_TABS as readonly string[]).includes(requested)) {
    return requested as TabKey;
  }
  return 'lab';
}

export function StudioApp() {
  const [data, setData] = useState<StudioData | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabKey>(readInitialTab);
  const [selectedPresetId, setSelectedPresetId] = useState<string | null>(null);
  const [theme, setTheme] = useState<string>(() => document.documentElement.dataset.theme || 'light');

  useEffect(() => {
    const onHashChange = () => {
      const params = new URLSearchParams(window.location.hash.slice(1));
      if (params.has('view')) {
        setTab('atlas');
        return;
      }
      const requested = params.get('tab');
      if (requested && (STUDIO_TABS as readonly string[]).includes(requested)) {
        setTab(requested as TabKey);
      }
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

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
    if (next === 'atlas') {
      if (!window.location.hash.includes('view=')) {
        window.history.replaceState(null, '', '#view=architecture');
      }
    } else if (window.location.hash) {
      const nextUrl = next === 'lab' ? window.location.pathname + window.location.search : `#tab=${next}`;
      window.history.replaceState(null, '', nextUrl);
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
  };

  return (
    <>
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">0x22</div>
          <div>
            <div className="brand-title">Protocol Emulator ASIC · Silicon Studio</div>
            <div className="brand-sub">React 19 · od128-sram-v1 · 130 nm CMOS5L · Atlas</div>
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
            Live Lab
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'dv' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'dv'}
            onClick={() => switchTab('dv')}
          >
            Verification &amp; DV
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'die' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'die'}
            onClick={() => switchTab('die')}
          >
            130 nm Die X-Ray
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'physics' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'physics'}
            onClick={() => switchTab('physics')}
          >
            PVT Fmax &amp; Z3
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'lower' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'lower'}
            onClick={() => switchTab('lower')}
          >
            Lower Levels
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'signoff' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'signoff'}
            onClick={() => switchTab('signoff')}
          >
            Tape-Out Signoff
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'atlas' ? 'active' : ''}`}
            role="tab"
            aria-selected={tab === 'atlas'}
            onClick={() => switchTab('atlas')}
          >
            Protocol Atlas
          </button>
        </nav>

        <div className="top-actions">
          <a className="pill-link" href="../">Showcase</a>
          <button type="button" className="btn" id="theme-toggle" onClick={toggleTheme} title="Toggle light/dark theme">
            {theme === 'dark' ? 'Light' : 'Dark'}
          </button>
        </div>
      </header>

      <p className="entry-note">
        <strong>This studio shows the earlier chip, interface 0x22.</strong> The competition entry is{' '}
        <a href="https://github.com/KG-khangelani/protocol-emulator-asic#readme" target="_blank" rel="noreferrer">
          the two-channel chip, 0x24
        </a>
        .
      </p>

      <main className="shell">
        {tab === 'atlas' && <AtlasEmbeddedView />}

        {tab !== 'atlas' && loadError && <div className="asm-error">Failed to load studio_data.json: {loadError}</div>}
        {tab !== 'atlas' && !data && !loadError && (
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
            onOpenDvTab={() => switchTab('dv')}
          />
        )}
        {data && tab === 'dv' && <VerificationDVView data={data} themeKey={theme} />}
        {data && tab === 'die' && <DieXRay data={data} themeKey={theme} />}
        {data && tab === 'physics' && (
          <PhysicsView data={data} themeKey={theme} onOpenPresetInLab={handleOpenPresetInLab} />
        )}
        {data && tab === 'lower' && <LowerLevelsView data={data} />}
        {data && tab === 'signoff' && <SignoffView data={data} themeKey={theme} />}

        <footer className="honest-footer">
          <span>
            <strong>Qualification Boundary:</strong> Live simulator cross-verified 0-mismatch against the 0x22 RTL (
            <code>reference/0x22/src/*.v</code>), Verilator 5.051 (282,271 edges, E0090), and the <code>v0.1.0</code> netlist (E0073).
            3-layer RTL mutation matrix kills 30/30 mutants (E0089); formal EQY proves RTL↔routed-netlist
            equivalence (blackbox SRAM, E0077). OpenSTA <code>Fmax</code>/OCV (E0074/E0080), PDNSim static IR/EM (E0079),
            KLayout DRC/CMP (E0081), and SDF IOPATH timed sim (E0078/E0081) are post-route signoff models — not measured fabricated silicon.
          </span>
          <span>
            Fabricated silicon: <strong>NOT EVALUATED</strong> · 0x22 lock (<code>v0.1.0</code>):{' '}
            <strong>UNCHANGED</strong>
          </span>
        </footer>
      </main>
    </>
  );
}
