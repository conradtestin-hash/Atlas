import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { copyFileSync, existsSync, mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

const rootAssets = [
  'manifest.webmanifest',
  'apple-touch-icon.png',
  'favicon-32.png',
  'atlas-icon-512.png',
  'atlas-icon-1024.png',
];

function copyRootPwaAssets() {
  return {
    name: 'copy-root-pwa-assets',
    apply: 'build' as const,
    closeBundle() {
      const outputDir = resolve(process.cwd(), 'dist');
      mkdirSync(outputDir, { recursive: true });
      for (const asset of rootAssets) {
        const source = resolve(process.cwd(), asset);
        if (existsSync(source)) copyFileSync(source, resolve(outputDir, asset));
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), copyRootPwaAssets()],
});
