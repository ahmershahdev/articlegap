import { copyFile } from 'node:fs/promises';
import { output } from './vite.config.js';

for (const [source, dest] of [['codex.style.css', 'ui.css'], ['codex.style-rtl.css', 'ui-rtl.css']]) {
  await copyFile(
    new URL(`./node_modules/@wikimedia/codex/dist/${source}`, import.meta.url),
    new URL(dest, output),
  );
}
