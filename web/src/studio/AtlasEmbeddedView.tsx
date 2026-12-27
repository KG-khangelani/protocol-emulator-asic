// SPDX-License-Identifier: Apache-2.0
import { useState } from 'react';
import { Architecture } from '../Architecture';
import { Cycles } from '../Cycles';
import { EvidenceView, Progress } from '../Evidence';
import { atlas, short } from '../data';
import { useLocation } from '../navigation';
import type { View } from '../navigation';

const ATLAS_VIEWS: { id: View; label: string }[] = [
  { id: 'architecture', label: 'Architecture' },
  { id: 'cycles', label: 'Cycles' },
  { id: 'evidence', label: 'Evidence' },
  { id: 'progress', label: 'Progress' },
];

export function AtlasEmbeddedView() {
  const [location, navigate] = useLocation();
  const [copyStatus, setCopyStatus] = useState('');

  const copyViewLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopyStatus('View link copied');
    } catch {
      setCopyStatus('Copy unavailable — use address bar');
    }
  };

  const standaloneHref = `../atlas/${window.location.hash.includes('view=') ? window.location.hash : `#view=${location.view}`}`;

  return (
    <div className="atlas-embed" data-atlas-view={location.view}>
      <div className="control-bar atlas-subbar">
        <div className="atlas-subbar-left">
          <div className="nav-tabs" role="tablist" aria-label="Protocol Atlas views">
            {ATLAS_VIEWS.map((view) => (
              <button
                key={view.id}
                type="button"
                role="tab"
                className={`tab-btn ${location.view === view.id ? 'active' : ''}`}
                aria-selected={location.view === view.id}
                onClick={() => navigate({ view: view.id })}
              >
                {view.label}
              </button>
            ))}
          </div>
          <span className={`badge ${atlas.source.allSourceMatches ? 'badge-ok' : 'badge-warn'}`}>
            {atlas.source.allSourceMatches
              ? `✓ ${atlas.source.matchCount}/5 source hashes match ${atlas.source.qualification}`
              : 'Source qualification unavailable'}
          </span>
        </div>

        <div className="atlas-subbar-right">
          <span className="atlas-context-meta">
            Snapshot <code>{short(atlas.source.mainSnapshot)}</code> ·{' '}
            {atlas.source.allSourceMatches
              ? 'qualified 0x22 RTL'
              : atlas.source.evidenceIntegrity
                ? 'retained reference'
                : 'unverified record'}{' '}
            <code>{short(atlas.source.revision)}</code>
          </span>
          <button type="button" className="btn btn-sm" onClick={copyViewLink}>
            Copy view link
          </button>
          <a className="pill-link btn-sm" href={standaloneHref}>
            Standalone /atlas/ ↗
          </a>
          <span className="sr-only" role="status">
            {copyStatus}
          </span>
        </div>
      </div>

      <div className="atlas-embed-body">
        {location.view === 'architecture' ? (
          <Architecture location={location} navigate={navigate} />
        ) : location.view === 'cycles' ? (
          <Cycles location={location} navigate={navigate} />
        ) : location.view === 'evidence' ? (
          <EvidenceView location={location} navigate={navigate} />
        ) : (
          <Progress />
        )}
      </div>
    </div>
  );
}
