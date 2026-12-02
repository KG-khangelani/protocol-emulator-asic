/* SPDX-License-Identifier: Apache-2.0 */
// Deterministic GitHub Pages bundle assembler: copies site/ to build/pages/ and web/dist/ to build/pages/atlas/.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildAtlas, repoRoot } from './export_atlas.mjs';

const outDir = resolve(repoRoot, 'build/pages');
const siteDir = resolve(repoRoot, 'site');
const atlasDistDir = resolve(repoRoot, 'web/dist');
const atlasDataPath = resolve(repoRoot, 'web/src/data/atlas.json');

function requireCondition(condition, message) {
  if (!condition) throw new Error(message);
}

export function assemblePages({
  root = repoRoot,
  output = resolve(root, 'build/pages'),
  site = resolve(root, 'site'),
  atlasDist = resolve(root, 'web/dist'),
  atlasData = resolve(root, 'web/src/data/atlas.json'),
} = {}) {
  requireCondition(existsSync(resolve(site, 'index.html')), 'Missing site/index.html');
  requireCondition(existsSync(resolve(atlasDist, 'index.html')), 'Missing web/dist/index.html; run `cd web && npm run build` first.');

  // Ensure checked-in atlas.json matches live repository sources and verified qualification.
  const expectedAtlas = JSON.stringify(buildAtlas(root), null, 2) + '\n';
  requireCondition(
    readFileSync(atlasData, 'utf8') === expectedAtlas,
    'web/src/data/atlas.json differs from current sources/evidence; run `cd web && npm run data` and inspect before publishing.',
  );
  const atlas = JSON.parse(expectedAtlas);
  requireCondition(atlas.source.allSourceMatches === true, 'Refusing to assemble Pages bundle: production RTL hashes do not match active qualification.');
  requireCondition(atlas.source.evidenceIntegrity === true, 'Refusing to assemble Pages bundle: active qualification integrity check failed.');

  // Verify web/dist uses relative asset paths so it runs cleanly under /atlas/.
  const atlasHtml = readFileSync(resolve(atlasDist, 'index.html'), 'utf8');
  requireCondition(!/(?:src|href)=["']\/assets\//.test(atlasHtml), 'web/dist/index.html contains root-absolute /assets/ links; expected base: "./".');
  requireCondition(/(?:src|href)=["']\.\/assets\//.test(atlasHtml), 'web/dist/index.html is missing relative ./assets/ links.');

  rmSync(output, { recursive: true, force: true });
  mkdirSync(dirname(output), { recursive: true });
  cpSync(site, output, { recursive: true });
  cpSync(atlasDist, resolve(output, 'atlas'), { recursive: true });
  writeFileSync(resolve(output, '.nojekyll'), '');

  // Verify every local relative asset referenced in site/index.html exists in the output.
  const landingHtml = readFileSync(resolve(output, 'index.html'), 'utf8');
  for (const match of landingHtml.matchAll(/(?:href|src)=["'](\.\/[^"'#?]+)["']/g)) {
    const rel = match[1];
    const target = resolve(output, rel);
    const resolvedFile = rel.endsWith('/') ? resolve(target, 'index.html') : target;
    requireCondition(existsSync(resolvedFile), `Broken local Pages reference in index.html: ${rel}`);
  }

  return { output, qualification: atlas.source.qualification, matchCount: atlas.source.matchCount };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const result = assemblePages({ root: repoRoot, output: outDir, site: siteDir, atlasDist: atlasDistDir, atlasData: atlasDataPath });
  console.log(`PASS: assembled GitHub Pages bundle at ${result.output} (${result.matchCount}/5 source hashes match ${result.qualification})`);
}
