import { expect } from '@playwright/test';
import { results, signInAs, test } from './fixtures.js';

const labels = {
  project: { en: 'WikiProject', ur: 'ویکی منصوبہ' },
  target: { en: 'Target language', ur: 'ہدف کی زبان' },
  start: { en: 'Start run', ur: 'تلاش شروع کریں' },
  queued: { en: 'Queued', ur: 'قطار میں' },
  cancel: { en: 'Cancel run', ur: 'تلاش منسوخ کریں' },
  canceled: { en: 'Canceled', ur: 'منسوخ' },
  resume: { en: 'Resume run', ur: 'تلاش جاری رکھیں' },
  next: { en: 'Next page', ur: 'اگلا صفحہ' },
  importance: { en: 'Importance', ur: 'اہمیت' },
  apply: { en: 'Apply filters', ur: 'فلٹر لگائیں' },
  csv: { en: 'Download CSV', ur: 'CSV ڈاؤن لوڈ کریں' },
  create: { en: 'Create a work list', ur: 'کام کی فہرست بنائیں' },
  submitList: { en: 'Create work list', ur: 'کام کی فہرست بنائیں' },
  listName: { en: 'Work list name', ur: 'کام کی فہرست کا نام' },
  signIn: { en: 'Sign in with Wikimedia', ur: 'ویکی میڈیا سے داخل ہوں' },
  signOut: { en: 'Sign out', ur: 'خروج' },
  share: { en: 'Share link', ur: 'اشتراک کا لنک' },
  join: { en: 'Join as an editor', ur: 'مدیر کے طور پر شامل ہوں' },
  viewItem: { en: 'View work item for Example article 51', ur: 'Example article 51 کا کام دیکھیں' },
  claim: { en: 'Claim item', ur: 'کام اپنے ذمے لیں' },
  note: { en: 'Shared note', ur: 'مشترکہ نوٹ' },
  save: { en: 'Save note', ur: 'نوٹ محفوظ کریں' },
  savedNote: { en: 'Saved note', ur: 'محفوظ نوٹ' },
  progress: { en: 'View progress', ur: 'پیش رفت دیکھیں' },
  claimed: { en: '1 currently claimed', ur: '1 اس وقت کسی کے ذمے' },
  release: { en: 'Release item', ur: 'کام چھوڑیں' },
  available: { en: 'Available', ur: 'دستیاب' },
  microTasks: { en: 'Download micro-tasks (CSV)', ur: 'مختصر کام ڈاؤن لوڈ کریں (CSV)' },
};

const lastArticle = 'Example article 51';
const filteredResults = `${results}?importance=Low`;

async function downloadCsv(page, label) {
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: label, exact: true }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/\.csv$/);
  const chunks = [];
  for await (const chunk of await download.createReadStream()) chunks.push(chunk);
  return Buffer.concat(chunks).toString('utf8');
}

for (const locale of ['en', 'ur']) {
  const text = Object.fromEntries(Object.entries(labels).map(([key, value]) => [key, value[locale]]));
  test.describe(`main journeys in ${locale}`, () => {
    test.use({ locale });
    test.describe.configure({ timeout: 120_000 });

    test('create, cancel and resume a saved run', async ({ page }) => {
      await page.goto('/');
      await expect(page.locator('html')).toHaveAttribute('lang', locale);
      await page.getByRole('textbox', { name: text.project }).fill('Semantic Web');
      await page.getByRole('textbox', { name: text.target }).fill('fr');
      await page.getByRole('button', { name: text.start }).click();
      await expect(page).toHaveURL(/\/runs\/semantic-web-[a-f0-9-]{36}\/$/);
      await expect(page.getByRole('heading', { name: 'Semantic Web · fr' })).toBeVisible();
      const saved = page.url();
      const queued = page.getByText(text.queued, { exact: true });
      await expect(queued).toBeVisible();

      await page.getByRole('button', { name: text.cancel }).click();
      await expect(page.getByText(text.canceled, { exact: true })).toBeVisible();
      await page.getByRole('button', { name: text.resume }).click();
      await expect(queued).toBeVisible();
      await page.goto(saved);
      await expect(queued).toBeVisible();
    });

    test('page, filter and export saved results across a language switch', async ({ page }) => {
      await page.goto(results);
      await page.getByRole('button', { name: text.next, exact: true }).click();
      const table = page.getByRole('table');
      await expect(table.getByRole('link', { name: lastArticle, exact: true })).toBeVisible();

      await page.getByLabel(text.importance).selectOption('Low');
      await page.getByRole('button', { name: text.apply }).click();
      await expect(table.getByRole('row')).toHaveCount(2);
      await expect(table.getByRole('link', { name: lastArticle, exact: true })).toBeVisible();
      const filteredUrl = page.url();

      const switched = locale === 'en' ? 'ur' : 'en';
      await page.getByRole('button', { name: switched === 'en' ? 'English' : 'اردو' }).click();
      await expect(page.locator('html')).toHaveAttribute('dir', switched === 'en' ? 'ltr' : 'rtl');
      await expect(page).toHaveURL(filteredUrl);
      const csv = await downloadCsv(page, labels.csv[switched]);
      expect(csv).toContain(`"${lastArticle}"`);
      expect(csv).not.toContain('"Example article 1"');
    });

    test('share a filtered list and work through an item as an editor', async ({ page }) => {
      await page.goto(filteredResults);
      await page.getByRole('link', { name: text.create }).click();
      const createUrl = page.url();
      await signInAs(page, 'organiser', text.signIn);
      await expect(page).toHaveURL(createUrl);
      await expect(page.getByRole('banner')).toContainText('Fixture organiser');
      const name = `Workshop ${locale}`;
      await page.getByRole('textbox', { name: text.listName }).fill(name);
      await page.getByRole('button', { name: text.submitList }).click();
      await expect(page).toHaveURL(new RegExp(`/work-lists/workshop-${locale}-[a-f0-9-]{36}/$`));
      await expect(page.getByRole('heading', { name })).toBeVisible();
      const shareUrl = await page.getByRole('textbox', { name: text.share }).inputValue();

      await page.getByRole('button', { name: text.signOut }).click();
      await page.goto(shareUrl);
      await expect(page.getByRole('heading', { name })).toBeVisible();
      await signInAs(page, 'editor', text.signIn);
      await expect(page).toHaveURL(shareUrl);
      await expect(page.getByRole('banner')).toContainText('Fixture editor');
      await page.getByRole('button', { name: text.join }).click();
      await page.getByRole('link', { name: text.viewItem }).click();
      const itemUrl = page.url();
      await expect(page.getByRole('heading', { name: lastArticle })).toBeVisible();
      await page.getByRole('button', { name: text.claim }).click();
      const note = 'Check the lead against the article sources.';
      await page.getByRole('textbox', { name: text.note }).fill(note);
      await Promise.all([
        page.waitForEvent('framenavigated', (frame) => frame === page.mainFrame() && frame.url() === itemUrl),
        page.getByRole('button', { name: text.save }).click(),
      ]);
      await expect(page.getByRole('textbox', { name: text.note })).toHaveValue(note);

      await page.goto(shareUrl);
      await page.getByRole('link', { name: text.progress }).click();
      await expect(page.getByText(text.claimed, { exact: true })).toBeVisible();
      await page.goto(itemUrl);
      await page.getByRole('button', { name: text.release }).click();
      await expect(page.getByText(text.available, { exact: true })).toBeVisible();
      await expect(page.getByRole('region', { name: text.savedNote })).toContainText(note);

      await page.goto(shareUrl);
      const tasks = await downloadCsv(page, text.microTasks);
      expect(tasks).toContain(lastArticle);
      expect(tasks).toContain(',"available","lead",');
      expect(tasks).toContain(',"available","infobox",');
    });
  });
}
