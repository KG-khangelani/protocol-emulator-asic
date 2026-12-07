// SPDX-License-Identifier: Apache-2.0
import type { IsaVariant } from './types';

export declare const TARGET: string;
export declare const CAPACITY: number;
export declare const RUN: number;
export declare const WAITING: number;
export declare const HALTED: number;
export declare const FAULTED: number;
export declare const STATE_NAMES: readonly string[];

export type FaultId =
  | 'NONE'
  | 'M01_WAIT_OFF_BY_ONE'
  | 'M04_SET_OE_VAL_SWAP'
  | 'M06_WAIT_PIN_SKIP_CLEARS_SHIFT'
  | 'M10_SHIFT_BIT_ORDER_FLIP'
  | 'M11_OPEN_DRAIN_OE_BROKEN'
  | 'M26_SYNC_SINGLE_STAGE';

export interface FaultCatalogEntry {
  id: FaultId;
  mutantId: string;
  module: string;
  category: string;
  label: string;
  shortLabel: string;
  description: string;
  recommendedPresetId: string;
  killedLayers: string;
}

export declare const FAULT_CATALOG: readonly FaultCatalogEntry[];
export declare const VALID_FAULTS: ReadonlySet<string>;

export interface AssembledInstruction {
  pc: number;
  line: number;
  word: number;
  hex: string;
  opcode: string;
  source: string;
}

export interface AssembledImage {
  target: string;
  wordCount: number;
  words: number[];
  instructions: AssembledInstruction[];
  payloads: { TX0: number; TX1: number };
  idleInputs: number;
}

export interface EngineTraceRow {
  cycle: number;
  pc: number;
  nextPc: number;
  state: number;
  nextState: number;
  uoOut: number;
  uioOut: number;
  uioOe: number;
  uioIn: number;
  rx: number;
  rxValid: number;
  waitLeft: number;
  loopActive: number;
  loopRemaining: number;
  shiftActive: number;
  shiftBitsDone: number;
}

export interface EngineRunResult {
  image: AssembledImage;
  isaVariant: IsaVariant;
  fault: FaultId;
  loadEdges: number;
  cycles: number;
  haltEdge: number | null;
  faultEdge: number | null;
  terminalState: string;
  finalSnap: Record<string, number | string>;
  trace: EngineTraceRow[];
}

export interface FaultDiffSide {
  pc: number;
  nextPc: number;
  state: number;
  stateName: string;
  uoOut: number;
  uioOut: number;
  uioOe: number;
  uioIn: number;
  rx: number;
  rxValid: number;
  shiftActive: number;
  waitLeft: number;
  ended: boolean;
}

export interface FaultDiffEntry {
  cycle: number;
  changedFields: string[];
  changedUioOutMask: number;
  changedUioOeMask: number;
  golden: FaultDiffSide;
  mutated: FaultDiffSide;
}

export interface FaultComparisonResult {
  faultId: FaultId;
  killed: boolean;
  golden: EngineRunResult;
  mutated: EngineRunResult;
  firstMismatchCycle: number | null;
  mismatchCount: number;
  diffs: FaultDiffEntry[];
}

export interface RunProgramOpts {
  isaVariant?: IsaVariant;
  fault?: FaultId;
  tx0?: number;
  tx1?: number;
  idleInputs?: number;
  maxCycles?: number;
  uioInTrace?: number[] | null;
  stimulusFn?: ((cycle: number, chip: Od128Chip) => number) | null;
  uiInTrace?: number[] | null;
  maxDiffs?: number;
}

export declare class AssemblyError extends Error {
  line: number;
  rawMessage: string;
}

export declare class Od128Chip {
  isaVariant: IsaVariant;
  fault: FaultId;
  pc: number;
  state: number;
  gpioValue: number;
  gpioOe: number;
  rxResult: number;
  rxValid: number;
  shiftActive: number;
  shiftBitsDone: number;
  phaseActive: number;
  constructor(isaVariant?: IsaVariant, fault?: FaultId);
  resetState(): void;
  outputs(uiIn?: number): { uoOut: number; uioOut: number; uioOe: number };
  tick(args?: { rstN?: number; ena?: number; uiIn?: number; uioIn?: number }): {
    uoOut: number;
    uioOut: number;
    uioOe: number;
  };
  loadWordsPublic(words: number[], opts?: { tx0?: number; tx1?: number; idleInputs?: number }): number;
  snapshot(): Record<string, number | string>;
}

export declare function assemble(text: string): AssembledImage;
export declare function runProgram(asmSourceOrImage: string | AssembledImage, opts?: RunProgramOpts): EngineRunResult;
export declare function runFaultComparison(
  asmSource: string | AssembledImage,
  opts?: RunProgramOpts,
  faultId?: FaultId,
): FaultComparisonResult;
