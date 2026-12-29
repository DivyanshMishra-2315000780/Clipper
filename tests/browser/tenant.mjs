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
  await page.route('**/*', (request) =>
    new URL(request.request().url()).origin === origin ? request.continue() : request.abort(),
  );
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.name));
  const button = (name) => page.getByRole('button', { name });
  const login = async () => {
    await button('Continue to sign in').click();
    await page.getByRole('heading', { name: 'Destinations' }).waitFor();
    assert.equal(await page.locator('button.row').count(), 3);
    assert.equal(await page.evaluate(() => document.cookie.includes('clipper')), false);
  };
  await page.goto(origin + '/workspaces/' + wid);
  await login();
  await page.keyboard.press('Control+k');
  await page.getByLabel('Filter loaded channels').fill('Channel 2');
  assert.equal(await page.locator('button.row').count(), 1);
  await page.keyboard.press('Enter');
  await button(/Channel 2/).click();
  await page.getByRole('heading', { name: 'Channel 2' }).waitFor();
  const timings = [];
  for (let n = 0; n < 15; n++) {
    const start = performance.now();
    assert.equal(
      (await page.request.get(origin + '/api/v1/workspaces/' + wid + '/operations')).status(),
      200,
    );
    timings.push(performance.now() - start);
  }
  console.error('Operations GET timings (ms)', JSON.stringify(timings));
  await button('Resume workspace').click();
  await button('Emergency stop').waitFor();
  assert.equal(await page.locator('.lane').count(), 3);
  await button('Rules').click();
  await page.locator('input[name="niches"]').fill('tutorial');
  await button('Save rules').click();
  await page.getByText('Rules saved.').waitFor();
  await button('Schedule').click();
  await page.getByLabel('Verified render').selectOption({ label: 'Studio fixture' });
  await button('Check eligibility').click();
  await page.getByText('Eligible for a private queue entry.').waitFor();
  await button('Queue private').click();
  await button('Approve private').waitFor();
  await button('Approve private').click();
  await page.getByText('scheduled', { exact: true }).waitFor();
  for (const period of ['Day', 'Week', 'Month', 'Queue']) {
    await page.getByRole('button', { name: period, exact: true }).click();
    assert.equal(await page.locator('.delivery').count(), 1);
  }
  await button('Pause account').click();
  await button('Resume account').waitFor();
  await button('Emergency stop').click();
  await button('Resume workspace').waitFor();
  await button('Performance').click();
  await page.getByText('No observations for this account yet.').waitFor();
  await page.getByText('Revenue unavailable. No statements imported.').waitFor();
  await button('Monitoring').click();
  await page.getByText('Oldest due (s)').waitFor();
  await button('Calendar').click();
  const review = page.locator('summary').filter({ hasText: 'Migration rehearsal' });
  await review.click();
  const receipt = await page.request.get(origin + '/api/v1/workspaces/' + wid + '/rehearsal');
  assert.equal(receipt.status(), 200);
  const report = await receipt.json();
  assert.deepEqual(Object.keys(report).sort(), [
    'assets',
    'missing_assets',
    'paused_accounts',
    'projects',
    'recorded_at',
    'skipped_slots',
    'sources',
    'unassigned_posts',
  ]);
  assert.equal(report.missing_assets, 1);
  assert.equal(
    await page.locator('.rehearsal dl div').filter({ hasText: 'Missing assets' }).locator('dd').innerText(),
    '1',
  );
  assert.match(await review.innerText(), /Review required/);
  await page.screenshot({ path: path.join(dir, 'accounts.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await button('Switch color theme').click();
  await page.screenshot({ path: path.join(dir, 'mobile.png'), fullPage: true });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  const picker = page.getByRole('combobox', { name: 'Workspace' });
  await button('Cancel').click();
  await button('History').click();
  await page.getByText('cancelled', { exact: true }).waitFor();
  await button('Resume workspace').click();
  await button('Emergency stop').waitFor();
  await button('Resume account').click();
  await button('Pause account').waitFor();
  await button('Batch').click();
  const renders = page.locator('.batch select');
  for (let i = 0; i < 3; i++) await renders.nth(i).selectOption({ label: 'Studio fixture' });
  await button('Preview routing').click();
  await page.getByText('Choose a distinct render for each destination.').waitFor();
  await renders.nth(1).selectOption({ label: 'Second' });
  await renders.nth(2).selectOption({ label: 'Third' });
  await button('Preview routing').click();
  await button('Queue 3 private deliveries').click();
  await button('New batch').waitFor();
  assert.equal(await page.getByText('Recorded in queue', { exact: true }).count(), 3);
  await page.screenshot({ path: path.join(dir, 'batch.png'), fullPage: true });
  // Exercise the actual drop target and check the server record, including channel isolation.
  await page.setViewportSize({ width: 1440, height: 980 });
  await button('Rules').click();
  await page.locator('input[name="slots"]').fill('12:34');
  await button('Save rules').click();
  await page.getByText('Rules saved.').waitFor();
  await button('Calendar').click();
  await page.getByRole('button', { name: 'Week', exact: true }).click();
  const board = page.locator('.cal-week');
  const cells = board.locator('div:has(.drop-slot)');
  await cells.first().waitFor();
  const tasks = board.locator('span[draggable=true]');
  assert.equal(await tasks.count(), 3);
  const operations = async () => {
    const response = await page.request.get(origin + '/api/v1/workspaces/' + wid + '/operations');
    assert.ok(response.ok());
    return response.json();
  };
  const beforeMove = await operations();
  const channelIndex = beforeMove.accounts.findIndex((a) => a.rules.slots.length > 0);
  assert.ok(channelIndex >= 0);
  const target = cells.nth(1).locator('.drop-slot');
  const attempts = [];
  const observe = (r) => {
    if (r.url().endsWith('/commands') && r.method() === 'POST') attempts.push(r.postDataJSON());
  };
  page.on('request', observe);
  await tasks.nth((channelIndex + 1) % 3).dragTo(target);
  assert.equal(attempts.length, 0);
  const preview = page.getByRole('dialog', { name: 'Move publication' });
  assert.equal(await preview.isVisible(), false);
  const moveButton = tasks.nth(channelIndex).locator('.cal-move');
  await moveButton.focus();
  await page.keyboard.press('Enter');
  await preview.waitFor();
  const submit = preview.getByRole('button', { name: 'Request approval' });
  assert(await submit.isDisabled());
  const slot = preview.getByLabel('New channel slot');
  await slot.focus();
  await page.keyboard.press('ArrowDown');
  await page.setViewportSize({ width: 390, height: 844 });
  assert(
    await preview.evaluate(
      (d) => d.scrollWidth <= d.clientWidth + 1 && d.getBoundingClientRect().right <= innerWidth,
    ),
  );
  assert(await submit.isEnabled());
  await page.keyboard.press('Escape');
  await preview.waitFor({ state: 'hidden' });
  assert.equal(attempts.length, 0);
  await page.setViewportSize({ width: 1440, height: 980 });
  const moved = page.waitForResponse((r) => r.url().endsWith('/commands') && r.request().method() === 'POST');
  await tasks.nth(channelIndex).dragTo(target);
  await preview.waitFor();
  assert.equal(attempts.length, 0);
  const time = await slot.inputValue();
  assert(time && beforeMove.accounts[channelIndex].week.includes(time));
  await submit.press('Enter');
  assert.ok((await moved).ok());
  assert.equal(Date.parse(time), Date.parse(attempts[0].due_at));
  page.off('request', observe);
  assert.equal(attempts.length, 1);
  assert.equal(attempts[0].action, 'reschedule');
  const afterMove = await operations();
  const changed = afterMove.jobs.filter(
    (j) => j.due_at !== beforeMove.jobs.find((k) => k.id === j.id)?.due_at,
  );
  assert.equal(changed.length, 1);
  assert.equal(changed[0].account_id, beforeMove.accounts[channelIndex].id);
  assert.equal(changed[0].status, 'awaiting_approval');
  assert.equal(Date.parse(changed[0].due_at), Date.parse(attempts[0].due_at));
  await page.setViewportSize({ width: 390, height: 844 });
  await picker.selectOption(other);
  await page.getByText(/No destinations/).waitFor();
  assert.equal(await review.count(), 0);
  assert.equal(await page.locator('.delivery').count(), 0);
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
  assert.equal(await review.count(), 0);
  assert.equal(await page.locator('.delivery').count(), 0);
  await button('Sign out').click();
  await button('Continue to sign in').waitFor();
  assert.equal((await page.request.get(origin + '/api/v1/workspaces')).status(), 401);
  assert.deepEqual(errors, []);
} finally {
  commands.close();
  await browser.close();
}
