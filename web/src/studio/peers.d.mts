// SPDX-License-Identifier: Apache-2.0
import type { AssembledImage } from './od128_engine.mjs';
import type { IsaVariant, PeerConfig } from './types';

export declare const WS2812B_LIMITS: Record<string, [number, number] | number>;
export declare const JTAG_STATES: readonly string[];
export declare const PS2_KEYMAP: Record<number, string>;

export interface TraceSample {
  cycle: number;
  pc: number;
  nextState: number;
  uoOut: number;
  uioOut: number;
  uioOe: number;
  uioIn: number;
  waitLeft: number;
  loopActive: number;
  loopRemaining: number;
  shiftActive: number;
  shiftBitsDone: number;
  rx: number;
  rxValid: number;
  jtagState?: string;
}

export interface SimRunResult {
  isaVariant: IsaVariant;
  clockMhz: number;
  loadEdges: number;
  cycles: number;
  terminalState: string;
  haltEdge: number | null;
  faultEdge: number | null;
  trace: TraceSample[];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  decoded: Record<string, any>;
}

export declare function runWithPeer(
  image: AssembledImage,
  opts?: {
    isaVariant?: IsaVariant;
    clockMhz?: number;
    tx0?: number;
    tx1?: number;
    peerMode?: string;
    maxCycles?: number;
    peerConfig?: Partial<PeerConfig>;
  },
): SimRunResult;
