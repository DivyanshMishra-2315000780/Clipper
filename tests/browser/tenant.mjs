import assert from 'node:assert/strict';
import { createInterface } from 'node:readline';
import path from 'node:path';
import { chromium } from 'playwright-core';

const [origin, wid, other, dir] = process.argv.slice(2);
assert.match(origin, /^https:\/\/127\.0\.0\.1:\d+$/);
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const commands = createInterface({ input: process.stdin });
const replies = commands[Symbol.asyncIterator]();

async function change(step) {
  console.log(step);
  assert.equal((await replies.next()).value, 'ok');
}

try {
  const page = await browser.newPage({ ignoreHTTPSErrors: true, viewport: { width: 1280, height: 800 } });
  page.setDefaultTimeout(8000);
  await page.route('**/*', request => new URL(request.request().url()).origin === origin
    ? request.continue() : request.abort());
  const errors = [];
  page.on('pageerror', e => errors.push(e.name));
  const button = name => page.getByRole('button', { name });
  const login = async () => {
    await button('Continue to sign in').click();
    await page.getByRole('heading', { name: 'Destinations' }).waitFor();
    assert.equal(await page.locator('button.row').count(), 3);
    assert.equal(await page.evaluate(() => document.cookie.includes('clipper')), false);
  };
  await page.goto(origin + '/workspaces/' + wid);
  await login();
  await button(/Channel 2/).click();
  await page.getByRole('heading', { name: 'Channel 2' }).waitFor();
  await page.screenshot({ path: path.join(dir, 'accounts.png') });
  await page.setViewportSize({ width: 390, height: 844 });
  await button('Switch color theme').click();
  await page.screenshot({ path: path.join(dir, 'mobile.png'), fullPage: true });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  const picker = page.getByRole('combobox', { name: 'Workspace' });
  await picker.selectOption(other);
  await page.getByText(/No destinations/).waitFor();
  assert.equal(await page.locator('button.row').count(), 0);
  await picker.selectOption(wid);
  await button(/Channel 0/).waitFor();
  await change('expire');
  await button('Refresh accounts').click();
  await button('Continue to sign in').waitFor();
  assert.equal(await page.locator('button.row').count(), 0);
  await login();
  await change('billing');
  await button('Refresh accounts').click();
  await page.getByText('Account access denied').waitFor();
  assert.equal(await page.locator('button.row').count(), 0);
  await button('Sign out').click();
  await button('Continue to sign in').waitFor();
  assert.equal((await page.request.get(origin + '/api/v1/workspaces')).status(), 401);
  assert.deepEqual(errors, []);
} finally {
  commands.close();
  await browser.close();
}
