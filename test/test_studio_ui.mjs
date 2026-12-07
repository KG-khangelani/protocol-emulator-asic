/* SPDX-License-Identifier: Apache-2.0 */
/**
 * End-to-end Playwright Chromium functional & visual verification of the React 19 Silicon Studio (site/studio/).
 * Uses the repository's preinstalled Playwright + Chromium under web/node_modules and build/atlas-browsers.
 */
import assert from 'node:assert/strict';
import http from 'node:http';
import { createRequire } from 'node:module';
import { existsSync, mkdirSync, readFileSync, statSync } from 'node:fs';
import { extname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(fileURLToPath(new URL('..', import.meta.url)));
const SITE_DIR = resolve(ROOT, 'site');
const SHOTS_DIR = resolve(ROOT, 'build/studio_screenshots');
mkdirSync(SHOTS_DIR, { recursive: true });

if (!process.env.PLAYWRIGHT_BROWSERS_PATH) {
  process.env.PLAYWRIGHT_BROWSERS_PATH = resolve(ROOT, 'build/atlas-browsers');
}
const require = createRequire(resolve(ROOT, 'web/package.json'));
const { chromium } = require('playwright');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
};

function startStaticServer(rootDir) {
  const server = http.createServer((req, res) => {
    const cleanUrl = (req.url || '/').split('?')[0];
    let filePath = resolve(rootDir, '.' + cleanUrl);
    if (existsSync(filePath) && statSync(filePath).isDirectory()) {
      filePath = resolve(filePath, 'index.html');
    }
    if (!existsSync(filePath)) {
      res.writeHead(404);
      res.end('Not Found');
      return;
    }
    const ext = extname(filePath);
    res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
    res.end(readFileSync(filePath));
  });
  return new Promise((ok) => {
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      ok({ server, url: `http://127.0.0.1:${addr.port}/studio/` });
    });
  });
}

async function main() {
  const { server, url } = await startStaticServer(SITE_DIR);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 940 } });
  const errors = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') errors.push(`console.error: ${msg.text()}`);
  });
  page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`));
  page.on('requestfailed', (req) => errors.push(`requestfailed: ${req.url()}`));

  try {
    await page.addInitScript(() => localStorage.setItem('protocol-atlas-theme', 'dark'));
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.waitForSelector('#run-badge.badge-ok');

    // Verify React 19 mounted inside #root
    const brandSub = await page.textContent('.brand-sub');
    assert.match(brandSub, /React 19/, `Expected React 19 subtitle, got ${brandSub}`);

    // 1. WS2812B 50 MHz passes, breaks at 12.5 MHz, and Z3 12.5 MHz fix restores TIMING PASS
    await page.getByText('TIMING PASS').waitFor();
    await page.screenshot({ path: resolve(SHOTS_DIR, '01-react-lab-ws2812b-dark.png') });

    await page.getByRole('button', { name: /Test 50MHz code @ 12\.5MHz/ }).click();
    await page.getByText('TIMING VIOLATION').waitFor();

    await page.getByRole('button', { name: /Load Z3 12\.5MHz Fix/ }).click();
    await page.getByText('TIMING PASS').waitFor();

    // 2. Manchester CDR RX: locks at +16% drift, trips FRAME_ERR on coding violation
    await page.selectOption('#preset-select', 'manchester_rx_cdr');
    await page.locator('#man-drift').fill('16');
    await page.getByText(/CDR LOCKED/).waitFor();
    await page.screenshot({ path: resolve(SHOTS_DIR, '02-react-lab-manchester-cdr.png') });

    await page.getByLabel(/Inject Mid-Frame Coding Violation/).check();
    await page.getByText(/FRAME_ERR TRIPPED/).waitFor();

    // 3. JTAG 16-state TAP FSM renders SVG nodes
    await page.selectOption('#preset-select', 'jtag_tap_scan');
    const jtagNodes = await page.locator('.jtag-node.visited, .jtag-node.current').count();
    assert.ok(jtagNodes >= 6, `Expected >=6 visited JTAG TAP states, got ${jtagNodes}`);

    // 4. PS/2 Keyboard interactive keycap
    await page.selectOption('#preset-select', 'ps2_rx');
    await page.getByRole('button', { name: /SPACE \(0x29\)/ }).click();
    await page.getByText(/KEY SPACE \(0x29\)/).waitFor();

    // 4b. E0082 Philips I2S Stereo Audio & ANSI E1.11 DMX512-A Stage Lighting live peers
    await page.selectOption('#preset-select', 'i2s_stereo_audio');
    await page.getByText(/I²S LOCKED · L=0xA5 · R=0x3C/).waitFor();
    await page.selectOption('#preset-select', 'dmx512_stage_lighting');
    await page.getByText(/DMX512 VALID · SC=0x00 · CH1=200 · CH2=64/).waitFor();

    // 5. 130 nm CMOS5L Die X-Ray & Real Metal2-4 Routing + PDN/CTS/CMP Overlays tab
    await page.getByRole('tab', { name: /130 nm Die X-Ray/ }).click();
    await page.waitForTimeout(250);
    const dieOptCount = await page.locator('#die-variant-select option').count();
    assert.equal(dieOptCount, 3, `Expected 3 routed 130nm dies, got ${dieOptCount}`);
    await page.getByRole('button', { name: 'All Metal2–4 On' }).click();
    await page.waitForTimeout(200);
    await page.screenshot({ path: resolve(SHOTS_DIR, '03-react-die-metal2-4-dark.png') });

    // Enable PDNSim 100% Surge IR-drop heatmap + 144 Custom Metal4 SRAM bridges + CTS Clock Tree
    await page.getByLabel('Physical die heatmap overlay').selectOption('ir_surge');
    await page.getByLabel(/CTS Clock Tree/).check();
    await page.getByLabel(/144 Custom Metal4 SRAM Bridges/).check();
    await page.waitForTimeout(250);
    await page.screenshot({ path: resolve(SHOTS_DIR, '07-react-die-pdn-cts-overlay.png') });
    await page.getByLabel('Physical die heatmap overlay').selectOption('none');
    await page.getByLabel(/CTS Clock Tree/).uncheck();
    await page.getByLabel(/144 Custom Metal4 SRAM Bridges/).uncheck();

    await page.click('#theme-toggle');
    await page.waitForTimeout(150);
    await page.screenshot({ path: resolve(SHOTS_DIR, '04-react-die-metal2-4-light.png') });
    await page.click('#theme-toggle');

    // 6. PVT Fmax, Power & Z3 Bounds tab
    await page.getByRole('tab', { name: /PVT Fmax/ }).click();
    await page.waitForTimeout(250);
    const z3Rows = await page.locator('table.data-table tbody tr').count();
    assert.ok(z3Rows >= 10, `Expected >=10 Z3 synthesized rows, got ${z3Rows}`);
    await page.screenshot({ path: resolve(SHOTS_DIR, '05-react-physics-z3-dark.png') });

    // 7. Brand-new Tab 4: Lower Levels — EQY, SDF, SPICE & GDSII
    await page.getByRole('tab', { name: /Lower Levels/ }).click();
    await page.waitForTimeout(250);
    await page.getByText('3/3 Chips Proven').waitFor();
    await page.getByText('265,850').waitFor();
    await page.getByText('560.39 mm').waitFor();
    await page.getByText('38.76 pF').waitFor();
    await page.getByText('MUTANT_CAUGHT_UNPROVEN').waitFor();
    await page.getByText('125M ✗').waitFor();
    await page.getByRole('button', { name: 'By Elmore RC (ps)' }).click();
    await page.waitForTimeout(150);
    await page.screenshot({ path: resolve(SHOTS_DIR, '06-react-lower-levels-dark.png'), fullPage: true });

    // 7b. Brand-new Tab 5: Tape-Out Signoff (E0079 PDN/IR/EM, E0080 CTS/OCV/SI, E0081 CMP/DRC/Critpath SDF)
    await page.getByRole('tab', { name: /Tape-Out Signoff/ }).click();
    await page.waitForTimeout(250);
    await page.getByText('1.499 mV').waitFor();
    await page.getByText('186.1 ps').waitFor();
    await page.getByText('104/104 SRAM Pins').waitFor();
    await page.getByText('3/3 Chips · 0 err').waitFor();
    await page.getByText('0 Overfill').waitFor();
    await page.getByText(/7 → 0 Viol/).waitFor();
    await page.screenshot({ path: resolve(SHOTS_DIR, '08-react-tapeout-signoff-dark.png'), fullPage: true });

    // 7c. Brand-new Tab 6: Unified React 19 Protocol Atlas inside Silicon Studio
    await page.getByRole('tab', { name: 'Protocol Atlas' }).click();
    await page.waitForTimeout(250);
    await page.getByRole('heading', { name: 'Chip architecture' }).waitFor();
    await page.locator('.atlas-embed .outline [data-relation="sync-engine"]').click();
    await page.locator('.atlas-embed .trace-summary').getByText(/Pinned relationship/).waitFor();
    await page.screenshot({ path: resolve(SHOTS_DIR, '09-react-studio-embedded-atlas.png'), fullPage: true });

    await page.locator('.atlas-subbar').getByRole('tab', { name: 'Cycles' }).click();
    await page.getByRole('heading', { name: 'Reference cycles' }).waitFor();
    await page.getByRole('button', { name: 'Step clock edge' }).click();
    await page.locator('.atlas-embed .cycle-table tbody tr').nth(1).waitFor();

    await page.locator('.atlas-subbar').getByRole('tab', { name: 'Evidence' }).click();
    await page.getByRole('heading', { name: /Evidence index/ }).waitFor();

    await page.locator('.atlas-subbar').getByRole('tab', { name: 'Progress' }).click();
    await page.getByRole('heading', { name: 'Progress without a percentage' }).waitFor();

    // 8. Round-trip "Open in Lab" from Z3 table back to Live Lab
    await page.getByRole('tab', { name: /PVT Fmax/ }).click();
    await page.getByRole('button', { name: 'Open in Lab' }).first().click();
    await page.waitForSelector('#run-badge');
    const labBadge = await page.textContent('#run-badge');
    assert.match(labBadge, /HALTED/, `Expected HALTED after loading Z3 program, got ${labBadge}`);

    assert.deepEqual(errors, [], `Browser errors encountered:\n${errors.join('\n')}`);
    console.log(
      `PASS_REACT19_STUDIO_PLAYWRIGHT_UI (${dieOptCount} routed dies w/ Metal2-4 + PDN/CTS/CMP overlays, ${z3Rows} Z3 programs, E0077-E0081 verified, 0 console errors, 8 screenshots saved)`,
    );
  } finally {
    await browser.close();
    server.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
