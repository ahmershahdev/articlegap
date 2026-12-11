import { test as base } from '@playwright/test';

export const results = '/runs/42000000-0000-4000-8000-000000000001/';
export const workList = '/work-lists/42000000-0000-4000-8000-000000000002/';

export async function signInAs(page, role, label) {
  await page.context().addCookies([
    { name: 'fixture_oauth_role', value: role, url: new URL(page.url()).origin },
  ]);
  await page.getByRole('button', { name: label }).click();
}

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
