import { fileURLToPath } from 'node:url';
import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './browser',
  reporter: 'line',
  workers: 1,
  use: {
    actionTimeout: 30_000,
    browserName: 'chromium',
    channel: process.env.ARTICLEGAP_BROWSER_CHANNEL || undefined,
    baseURL: 'http://127.0.0.1:8768',
  },
  webServer: {
    command: 'uv run --locked --no-build python frontend/browser/server.py',
    cwd: fileURLToPath(new URL('../', import.meta.url)),
    url: 'http://127.0.0.1:8768',
    timeout: 60000,
  },
});
