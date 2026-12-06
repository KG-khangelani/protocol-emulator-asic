// SPDX-License-Identifier: Apache-2.0
export declare const TARGET: string;
export declare const CAPACITY: number;
export declare const RUN: number;
export declare const WAITING: number;
export declare const HALTED: number;
export declare const FAULTED: number;
export declare const STATE_NAMES: readonly string[];

export interface AssembledInstruction {
  pc: number;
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

export declare class AssemblyError extends Error {
  line: number;
  rawMessage: string;
}

export declare function assemble(text: string): AssembledImage;
