// SPDX-License-Identifier: Apache-2.0
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';

const webDir = fileURLToPath(new URL('.', import.meta.url));

export default defineConfig({
  root: resolve(webDir, 'studio'),
  publicDir: resolve(webDir, 'studio/public'),
  base: './',
  resolve: {
    alias: {
      '/src/studio': resolve(webDir, 'src/studio'),
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5180,
    strictPort: true,
    fs: {
      allow: [webDir],
    },
  },
  build: {
    target: 'es2022',
    outDir: resolve(webDir, '../site/studio'),
    emptyOutDir: true,
  },
});
