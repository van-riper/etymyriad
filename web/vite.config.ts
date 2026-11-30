import { sveltekit } from '@sveltejs/kit/vite';
import svelteKitConfig from './sveltekit.config.js';
import { svelteTesting } from '@testing-library/svelte/vite';
import { defaultExclude, defineConfig } from 'vitest/config';
import { builtinModules } from 'node:module';
import { fileURLToPath } from 'node:url';
import type { Plugin } from 'vite';

const postgresNodeEntry = fileURLToPath(
  new URL('./node_modules/postgres/src/index.js', import.meta.url),
);

// Dev and vitest run in Node but resolve with the adapter's workerd
// conditions and builtins, which pick postgres's cloudflare:sockets
// build and reject its bare Node imports.
const postgresInNode: Plugin = {
  name: 'postgres-in-node',
  apply: 'serve',
  enforce: 'pre',
  configEnvironment: (name) =>
    name === 'ssr' ? { resolve: { builtins: [...builtinModules] } } : undefined,
  resolveId: (id) => (id === 'postgres' ? postgresNodeEntry : null),
};

export default defineConfig({
  plugins: [postgresInNode, sveltekit(svelteKitConfig)],
  test: {
    projects: [
      {
        extends: true,
        test: {
          name: 'server',
          environment: 'node',
          alias: {
            'cloudflare:workers': new URL(
              './src/vitest-stub-cloudflare-workers.ts',
              import.meta.url,
            ).pathname,
          },
          exclude: [
            ...defaultExclude,
            'src/**/*.svelte.test.ts',
            'src/**/*.db.test.ts',
            'e2e/**',
          ],
        },
      },
      {
        extends: true,
        test: {
          name: 'db',
          environment: 'node',
          include: ['src/**/*.db.test.ts'],
          // Each test seeds and deletes its own rows in the
          // multi-million-row local dataset, which takes over a second
          // and can near vitest's 5s default under concurrent load.
          testTimeout: 15000,
        },
      },
      {
        extends: true,
        plugins: [svelteTesting()],
        test: {
          name: 'client',
          environment: 'jsdom',
          include: ['src/**/*.svelte.test.ts'],
          setupFiles: ['./src/vitest-setup-client.ts'],
        },
      },
    ],
  },
});
