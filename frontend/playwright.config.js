import { fileURLToPath } from 'node:url';
import { defineConfig } from '@playwright/test';

const fixtureOrigin = process.env.ARTICLEGAP_BROWSER_ORIGIN;
if (fixtureOrigin) {
  const parsed = new URL(fixtureOrigin);
  if (parsed.protocol !== 'http:' || !['127.0.0.1', 'localhost'].includes(parsed.hostname)) {
    throw new Error('The browser fixture must use a loopback HTTP address.');
  }
}

export default defineConfig({
  testDir: './browser',
  reporter: 'line',
  workers: 1,
  use: {
    actionTimeout: 30_000,
    browserName: 'chromium',
    channel: process.env.ARTICLEGAP_BROWSER_CHANNEL || undefined,
    baseURL: fixtureOrigin || 'http://127.0.0.1:8768',
  },
  webServer: fixtureOrigin ? undefined : {
    command: 'uv run --locked --no-build python frontend/browser/server.py',
    cwd: fileURLToPath(new URL('../', import.meta.url)),
    url: 'http://127.0.0.1:8768',
    timeout: 60000,
  },
});
