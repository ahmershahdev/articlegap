import AxeBuilder from '@axe-core/playwright';
import { expect } from '@playwright/test';
import { results, test, workList } from './fixtures.js';

for (const [locale, skip] of [['en', 'Skip to main content'], ['ur', 'اصل مواد پر جائیں']]) {
  test.describe(`accessibility in ${locale}`, () => {
    test.use({ locale });

    test('the search page fits mobile screens and keeps form text selectable', async ({ page }) => {
      await page.setViewportSize({ width: 375, height: 812 });
      await page.goto('/');
      const main = page.getByRole('main');
      await expect(main.getByRole('heading', { level: 1 })).toHaveCSS('user-select', 'none');
      await expect(main.getByRole('heading', { level: 2 })).toHaveCSS('user-select', 'none');
      await expect(main.getByRole('textbox').first()).not.toHaveCSS('user-select', 'none');
      await expect(page.getByRole('link', { name: 'ArticleGap' })).toBeVisible();
      const iconUrl = await page.locator('link[rel="icon"]').getAttribute('href');
      expect((await page.request.get(iconUrl)).ok()).toBe(true);
      expect(await page.locator('html').evaluate(({ scrollWidth, clientWidth }) => scrollWidth <= clientWidth)).toBe(true);
    });

    test('keyboard users can skip navigation and sort results', async ({ page }) => {
      await page.goto(results);
      await page.keyboard.press('Tab');
      await expect(page.getByRole('link', { name: skip })).toBeFocused();
      await page.keyboard.press('Enter');
      await expect(page.getByRole('main')).toBeFocused();

      const table = page.locator('.cdx-table table');
      const rank = table.getByRole('button', { name: locale === 'en' ? 'Rank' : 'درجہ', exact: true });
      await rank.focus();
      await page.keyboard.press('Enter');
      await page.keyboard.press('Enter');
      await expect(table.locator('tbody tr').first().getByRole('cell').first()).toHaveText('51');
      await expect(rank.locator('..')).toHaveAttribute('aria-sort', 'descending');
      await expect(rank).not.toHaveAttribute('aria-selected');
    });

    test('primary pages provide landmarks and pass automated accessibility checks', async ({ page }) => {
      test.setTimeout(90_000);
      for (const url of ['/', results, workList, `${workList}items/1/`, `${workList}progress/`]) {
        await page.goto(url);
        await expect(page.getByRole('banner')).toBeVisible();
        await expect(page.getByRole('main')).toBeVisible();
        if (url === results || url === workList) {
          await expect(page.locator('.cdx-table table')).toBeVisible();
          const snapshot = await page.getByRole('table').ariaSnapshot();
          expect(snapshot).toContain('columnheader');
          expect(snapshot).toContain('Example article 1');
        }
        const scan = await new AxeBuilder({ page })
          .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
          .analyze();
        expect(scan.violations.map(({ id, nodes }) => ({ id, nodes: nodes.map((node) => node.target) }))).toEqual([]);
      }
    });
  });
}
