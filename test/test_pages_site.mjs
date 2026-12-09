/* SPDX-License-Identifier: Apache-2.0 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { assemblePages } from '../tools/build_pages.mjs';
import { repoRoot } from '../tools/export_atlas.mjs';

const outDir = resolve(repoRoot, 'build/pages');

function parseRgb(hex) {
  const clean = hex.trim().slice(1);
  return [0, 2, 4].map((offset) => parseInt(clean.slice(offset, offset + 2), 16));
}

function luminance(channels) {
  return channels
    .map((n) => n / 255)
    .map((n) => (n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4))
    .reduce((sum, value, idx) => sum + value * [0.2126, 0.7152, 0.0722][idx], 0);
}

function contrastRatio(hexA, hexB) {
  const [bright, dark] = [luminance(parseRgb(hexA)), luminance(parseRgb(hexB))].sort((a, b) => b - a);
  return (bright + 0.05) / (dark + 0.05);
}

function extractTokens(cssBlock) {
  return Object.fromEntries([...cssBlock.matchAll(/(--[a-z-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)].map((m) => [m[1], m[2]]));
}

test('Pages publishes only pushes to main with deployment credentials scoped to deploy', () => {
  const workflow = readFileSync(resolve(repoRoot, '.github/workflows/pages.yaml'), 'utf8').replaceAll('\r\n', '\n');
  const [config, jobs = ''] = workflow.split('\njobs:\n');
  const job = name => jobs.split(`  ${name}:\n`)[1]?.split(/^  \S/m)[0] ?? '';
  const build = job('build');
  const deploy = job('deploy');

  assert.match(config, /^on:\n  push:\n    branches:\n      - main$/m);
  assert.doesNotMatch(config, /workflow_dispatch/);
  assert.match(config, /^permissions: \{\}$/m);
  for (const section of [build, deploy]) {
    assert.match(section, /^    if: github\.event_name == 'push' && github\.ref == 'refs\/heads\/main'$/m);
  }
  assert.match(build, /^    permissions:\n      contents: read\n      pages: read\n(?!      )/m);
  assert.match(build, /^        uses: actions\/checkout@[^\n]+\n        with:\n          ref: \$\{\{ github\.sha \}\}$/m);
  assert.match(deploy, /^    permissions:\n      pages: write\n      id-token: write\n(?!      )/m);
  assert.match(deploy, /^    environment:\n      name: github-pages$/m);
});

test('Pages assembler produces root showcase and /atlas/ bundle with valid local links', () => {
  const result = assemblePages();
  assert.equal(result.qualification, 'E0045');
  assert.equal(result.matchCount, 5);
  for (const rel of ['index.html', '404.html', 'styles.css', 'app.js', 'favicon.svg', '.nojekyll', 'atlas/index.html', 'studio/index.html']) {
    assert.equal(existsSync(resolve(outDir, rel)), true, `missing built file: ${rel}`);
  }
  const atlasHtml = readFileSync(resolve(outDir, 'atlas/index.html'), 'utf8');
  assert.match(atlasHtml, /\.\/assets\//);
  assert.doesNotMatch(atlasHtml, /["']\/assets\//);
});

test('Landing page preserves neutral achromatic tokens and WCAG contrast in light and dark themes', () => {
  const css = readFileSync(resolve(repoRoot, 'site/styles.css'), 'utf8');
  const lightBlock = css.match(/:root\s*\{([\s\S]*?)\}/)?.[1] ?? '';
  const darkBlock = css.match(/:root\[data-theme="dark"\]\s*\{([\s\S]*?)\}/)?.[1] ?? '';
  const themes = [
    ['light', extractTokens(lightBlock)],
    ['dark', extractTokens(darkBlock)],
  ];
  for (const [name, tokens] of themes) {
    for (const surface of ['--page', '--surface', '--region', '--incident']) {
      const [r, g, b] = parseRgb(tokens[surface]);
      assert.equal(r === g && g === b, true, `${name} ${surface} must be achromatic neutral gray`);
    }
    for (const surface of ['--page', '--surface', '--region', '--incident']) {
      for (const text of ['--ink', '--muted']) {
        assert.ok(contrastRatio(tokens[text], tokens[surface]) >= 4.5, `${name} ${text} on ${surface} < 4.5`);
      }
    }
    for (const surface of ['--page', '--surface', '--region']) {
      for (const ui of ['--focus', '--selection', '--line']) {
        assert.ok(contrastRatio(tokens[ui], tokens[surface]) >= 3.0, `${name} ${ui} on ${surface} < 3.0`);
      }
    }
  }
});

test('Landing page links all four Atlas views, shares theme storage key, and preserves honest boundaries', () => {
  const html = readFileSync(resolve(outDir, 'index.html'), 'utf8');
  const js = readFileSync(resolve(outDir, 'app.js'), 'utf8');
  assert.match(html, /protocol-atlas-theme/);
  assert.match(js, /'protocol-atlas-theme'/);
  for (const href of [
    './studio/',
    './atlas/',
    './atlas/#view=architecture',
    './atlas/#view=cycles',
    './atlas/#view=evidence',
    './atlas/#view=progress',
  ]) {
    assert.ok(html.includes(`href="${href}"`), `missing Atlas link ${href}`);
  }
  assert.match(html, /od128-sram-v1/);
  assert.match(html, /0x22/);
  assert.match(html, /45c55f7/);
  assert.match(html, /G6.*PENDING/i);
  assert.match(html, /not measured silicon Fmax/i);
  assert.match(html, /Fabricated silicon: NOT EVALUATED/);
  assert.match(html, /WS2812B/);
  assert.match(html, /JTAG TAP/);
  assert.match(html, /PS\/2 RX/);
});

test('Material Symbols sprite definitions match every icon reference across site HTML and JS', () => {
  const js = readFileSync(resolve(outDir, 'app.js'), 'utf8');
  for (const file of ['index.html', '404.html']) {
    const html = readFileSync(resolve(outDir, file), 'utf8');
    const defined = new Set([...html.matchAll(/<symbol\s+id="(ms-[a-z0-9-]+)"/g)].map((m) => m[1]));
    const referenced = new Set([...html.matchAll(/<use\s+href="#(ms-[a-z0-9-]+)"/g)].map((m) => m[1]));
    if (file === 'index.html') {
      for (const match of js.matchAll(/#(ms-[a-z0-9-]+)/g)) referenced.add(match[1]);
    }
    assert.ok(defined.size > 0, `${file} missing Material Symbols definitions`);
    for (const id of referenced) {
      assert.ok(defined.has(id), `${file} references undefined Material Symbol #${id}`);
    }
    for (const id of defined) {
      assert.ok(referenced.has(id), `${file} defines unused Material Symbol #${id}`);
    }
  }
});
