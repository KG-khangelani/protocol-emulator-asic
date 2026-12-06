// SPDX-License-Identifier: Apache-2.0
export function isDarkTheme(): boolean {
  return document.documentElement.dataset.theme === 'dark';
}

export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export function parseHexByte(str: string, fallback = 0): number {
  const clean = String(str || '').trim().replace(/^0x/i, '');
  const val = parseInt(clean, 16);
  return Number.isFinite(val) ? val & 0xff : fallback;
}

export function setupCanvasHiDPI(canvas: HTMLCanvasElement): {
  ctx: CanvasRenderingContext2D;
  w: number;
  h: number;
} {
  const rect = canvas.getBoundingClientRect();
  const dpr = Math.max(1, window.devicePixelRatio || 1);
  const w = Math.max(100, Math.round(rect.width));
  const h = Math.max(100, Math.round(rect.height));
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const ctx = canvas.getContext('2d')!;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w, h };
}
