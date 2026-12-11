import { expect, test } from '@playwright/test';
import { results, signInAs } from './fixtures.js';

test.skip(process.env.ARTICLEGAP_TEST_CONCURRENCY !== '1', 'Requires a fresh MariaDB Compose fixture.');
test.setTimeout(90_000);

async function formToken(page) {
  return page.locator('input[name=csrfmiddlewaretoken]').first().inputValue();
}

async function signIn(page, role) {
  await page.goto('/');
  await signInAs(page, role, 'Sign in with Wikimedia');
  await expect(page.getByRole('banner')).toContainText(`Fixture ${role}`);
}

function submit(page, path, form) {
  return page.request.post(path, { form, maxRedirects: 0 });
}

test('organiser and editor race for one claim and only the claimant can update it', async ({ browser, baseURL }) => {
  const organiser = await browser.newPage({ baseURL });
  const editor = await browser.newPage({ baseURL });
  try {
    await signIn(organiser, 'organiser');
    await organiser.goto(`${results}?importance=Low`);
    await organiser.getByRole('link', { name: 'Create a work list' }).click();
    await organiser.getByRole('textbox', { name: 'Work list name' }).fill('Concurrent workshop');
    await organiser.getByRole('button', { name: 'Create work list' }).click();
    await expect(organiser.getByRole('heading', { name: 'Concurrent workshop' })).toBeVisible();
    const listUrl = organiser.url();
    await organiser.getByRole('link', { name: 'View work item for Example article 51' }).click();
    const itemUrl = organiser.url();
    const organiserToken = await formToken(organiser);

    await signIn(editor, 'editor');
    await editor.goto(itemUrl);
    const editorToken = await formToken(editor);
    expect((await submit(editor, itemUrl, { action: 'claim', revision: 0, csrfmiddlewaretoken: editorToken })).status()).toBe(403);
    expect((await submit(organiser, itemUrl, { action: 'claim', revision: 0 })).status()).toBe(403);
    await editor.goto(listUrl);
    await editor.getByRole('button', { name: 'Join as an editor' }).click();
    await editor.goto(itemUrl);

    const users = [organiser, editor];
    const tokens = [organiserToken, await formToken(editor)];
    const attempts = await Promise.all(users.map((page, index) => submit(page, itemUrl, {
      action: 'claim', revision: 0, csrfmiddlewaretoken: tokens[index],
    })));
    expect(attempts.map((reply) => reply.status()).sort()).toEqual([302, 409]);
    const winner = attempts.findIndex((response) => response.status() === 302);
    const loser = 1 - winner;
    const note = { action: 'note', revision: 1, note: 'Verify the lead sources.' };
    expect((await submit(users[loser], itemUrl, { ...note, csrfmiddlewaretoken: tokens[loser] })).status()).toBe(409);
    expect((await submit(users[winner], itemUrl, { ...note, csrfmiddlewaretoken: tokens[winner] })).status()).toBe(302);
    const release = { action: 'release', csrfmiddlewaretoken: tokens[winner] };
    expect((await submit(users[winner], itemUrl, { ...release, revision: 1 })).status()).toBe(409);
    expect((await submit(users[winner], itemUrl, { ...release, revision: 2 })).status()).toBe(302);
    await editor.goto(itemUrl);
    await expect(editor.getByRole('region', { name: 'Saved note' })).toContainText(note.note);
    await editor.goto(listUrl);
    await editor.getByRole('link', { name: 'View progress' }).click();
    await expect(editor.getByText('0 currently claimed', { exact: true })).toBeVisible();
  } finally {
    await Promise.all([organiser.close(), editor.close()]);
  }
});

test('concurrent submissions respect one anonymous limit and two independent account limits', async ({ browser, baseURL }) => {
  const anonymous = await browser.newPage({ baseURL });
  const organiser = await browser.newPage({ baseURL });
  const editor = await browser.newPage({ baseURL });
  try {
    await anonymous.goto('/');
    await signIn(organiser, 'organiser');
    await signIn(editor, 'editor');
    const cases = [[anonymous, 3, 12], [organiser, 12, 15], [editor, 12, 15]];
    for (const [page, quota, requests] of cases) {
      const token = await formToken(page);
      const replies = await Promise.all(Array.from({ length: requests }, (_, index) => submit(page, '/', {
        project: `Rate limit fixture ${index + 1}`, language: 'ur', csrfmiddlewaretoken: token,
      })));
      const queued = replies.filter((reply) => reply.status() === 302);
      const limited = replies.filter((reply) => reply.status() === 429);
      expect(queued).toHaveLength(quota);
      expect(new Set(queued.map((reply) => reply.headers().location)).size).toBe(quota);
      expect(limited).toHaveLength(requests - quota);
      for (const response of limited) {
        expect(Number(response.headers()['retry-after'])).toBeGreaterThan(0);
        expect(response.headers()['cache-control']).toBe('no-store');
      }
    }
    const api = `/api/v1${results}?page=2&page_size=1`;
    for (let burst = 0; burst < 4; burst += 1) {
      const reads = await Promise.all(Array.from({ length: 20 }, () => anonymous.request.get(api)));
      for (const reply of reads) {
        expect(reply.status()).toBe(200);
        expect((await reply.json()).results[0].rank).toBe(2);
      }
    }
  } finally {
    await Promise.all([anonymous.close(), organiser.close(), editor.close()]);
  }
});
