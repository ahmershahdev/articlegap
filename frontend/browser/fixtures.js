import { test as base } from '@playwright/test';

export const results = '/runs/42000000-0000-4000-8000-000000000001/';
export const workList = '/work-lists/42000000-0000-4000-8000-000000000002/';

export const test = base.extend({
  page: async ({ page, baseURL }, use) => {
    const origin = new URL(baseURL).origin;
    await page.route('**/*', (route) => {
      if (new URL(route.request().url()).origin === origin) return route.continue();
      return route.abort();
    });
    await use(page);
  },
});
