import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';

export const output = new URL('../gaps/static/articlegap/', import.meta.url);

export default defineConfig({
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    outDir: fileURLToPath(output),
    emptyOutDir: true,
    lib: {
      entry: 'src/main.js',
      formats: ['es'],
      fileName: () => 'ui.js',
    },
  },
});
