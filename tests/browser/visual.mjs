// Exercise real HTTP routes on fresh loopback ports. Never reuse a running API.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { chromium } from 'playwright-core';
import fs from 'node:fs';

const root = fileURLToPath(new URL('../../', import.meta.url));
const python = process.env.CLIPPER_TEST_PYTHON || 'python';
const start = [
  'from backend.sandbox import configure_sandbox',
  'from pathlib import Path',
  'configure_sandbox(Path.cwd())',
  'import uvicorn',
  "uvicorn.run('backend.main:app', host='127.0.0.1', port=0, access_log=False)",
].join('\n');
const api = spawn(python, ['-c', start], { cwd: root, windowsHide: true });
let browser;
try {
  const target = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Sandbox startup timed out')), 30000);
    api.stderr.on('data', (chunk) => {
      const match = chunk.toString().match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/);
      if (match) {
        clearTimeout(timer);
        resolve(match[1]);
      }
    });
    api.once('error', (error) => {
      clearTimeout(timer);
      reject(error);
    });
    api.once('exit', (code) => {
      clearTimeout(timer);
      reject(new Error('Sandbox exited with ' + code));
    });
  });
  const dir = fs.mkdtempSync(path.join(root, '.tmp', 'visual-'));
  console.log(dir);
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const context = await browser.newContext({ viewport: { width: 1366, height: 850 } });
  const page = await context.newPage();
  const errors = [],
    sizes = [320, 375, 390, 430, 768, 1024, 1280, 1366, 1440, 1920, 2560];
  const report = {};
  page.setDefaultTimeout(6500);
  await page.route('**/*', (route) =>
    new URL(route.request().url()).origin === target ? route.continue() : route.abort(),
  );
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (msg) => {
    if (msg.type() === 'error' || msg.text().includes('GL_INVALID')) errors.push(msg.text().slice(0, 130));
  });
  await page.addInitScript(() => {
    window.samples = { layout: 0, paint: 0, events: [] };
    for (const type of ['largest-contentful-paint', 'layout-shift', 'event']) {
      new PerformanceObserver((list) => {
        for (const e of list.getEntries()) {
          if (e.entryType === 'layout-shift' && !e.hadRecentInput) window.samples.layout += e.value;
          if (e.entryType === 'largest-contentful-paint') window.samples.paint = e.startTime;
          if (e.interactionId) window.samples.events.push(e.duration);
        }
      }).observe({ type, buffered: true, durationThreshold: 16 });
    }
  });
  const shot = async (name) => {
    await page.screenshot({ path: path.join(dir, name + '.jpg'), quality: 86 });
  };
  const buttons = (name) => page.getByRole('button', { name, exact: true });
  const widths = async (name) => {
    const overflow = [];
    for (const width of sizes) {
      await page.setViewportSize({ width, height: 850 });
      await page.waitForTimeout(95);
      const actual = await page.evaluate(() => document.documentElement.scrollWidth);
      if (actual > width + 1) overflow.push([width, actual]);
      if (width === 390 || width === 1440) await shot(name + width);
    }
    report[name] = { overflow, metrics: await page.evaluate(() => window.samples) };
    await page.setViewportSize({ width: 1366, height: 850 });
  };
  await page.goto(target);
  await page.locator('.opening video').waitFor();
  await page.waitForTimeout(1100);
  report.frames = await page.evaluate(async () => {
    const start = performance.now();
    let count = 0;
    while (performance.now() - start < 1500) {
      await new Promise((r) => requestAnimationFrame(r));
      count++;
    }
    return {
      fps: (1000 * count) / (performance.now() - start),
      webgl: !document.querySelector('canvas').hidden,
      initial: window.samples,
    };
  });
  await context.tracing.start({ screenshots: true, snapshots: true });
  await widths('public');
  const hero = page.locator('.opening');
  await hero.getByLabel('Pause preview').click();
  await hero.getByLabel('Playhead').fill('2.3');
  assert(Math.abs((await hero.locator('video').evaluate((v) => v.currentTime)) - 2.3) < 0.05);
  await page.locator('[title="Separate frames in depth"]').click();
  await page.waitForTimeout(950);
  await shot('depth');
  report.depth = await page.evaluate(() => {
    const canvas = document.querySelector('.opening canvas');
    if (canvas.hidden) return 'fallback';
    const test = canvas.getContext('webgl').getExtension('WEBGL_lose_context');
    if (!test) return 'rendered';
    test.loseContext();
    setTimeout(() => test.restoreContext(), 200);
    return 'lost';
  });
  if (process.env.CLIPPER_EXPECT_WEBGL === '1') assert.notEqual(report.depth, 'fallback');
  if (report.depth === 'lost') {
    await page.waitForFunction(() => document.querySelector('.opening canvas').hidden);
    await page.waitForFunction(
      () => !document.querySelector('.opening canvas').hidden,
      {},
      { timeout: 5000 },
    );
    report.depth = 'restored';
  }
  await hero.getByText('9:16', { exact: true }).click();
  await page.waitForTimeout(850);
  await shot('vertical');
  await buttons('Switch theme').click();
  await shot('light-site');
  await page.locator('#solutions').scrollIntoViewIfNeeded();
  await buttons('Gaming').click();
  assert.equal(await page.locator('.gallery button').count(), 1);
  await page.locator('.gallery button').hover();
  await page.locator('.gallery video').waitFor();
  await page.locator('.gallery button').click();
  await page.locator('dialog[open] video').waitFor();
  await page.keyboard.press('Escape');
  await page
    .locator('#editor input[type=text], #editor .caption-edit input:not([type])')
    .first()
    .fill('Light and sound');
  await page.getByLabel('Compare source and edit').fill('24');
  await page.locator('#editor').scrollIntoViewIfNeeded();
  await shot('compare');
  await buttons('Run simulation').click();
  await buttons('Annual').click();
  await page.getByLabel('Assumed cost per hour (USD)').fill('2');
  assert.match(await page.locator('output').innerText(), /240.00/);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto(target + '/?reduced');
  await hero.getByLabel('Play preview').waitFor();
  await page.setViewportSize({ width: 375, height: 812 });
  await buttons('Toggle menu').click();
  await page.getByRole('link', { name: 'Pricing' }).click();
  assert.equal(await page.locator('nav').isVisible(), false);
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.goto(target + '/studio');
  await page.locator('.studio-lead').waitFor();
  await widths('dashboard');
  await buttons('Collapse sidebar').click();
  await shot('collapsed');
  await page.keyboard.press('Control+k');
  await page.getByLabel('Find a page or source').fill('shorts');
  await page.locator('dialog').getByRole('button', { name: 'Shorts Studio' }).click();
  await page
    .getByLabel('Preview local video')
    .setInputFiles(path.join(root, 'frontend/src/showcase/media/orbit0.mp4'));
  await page.waitForFunction(() => document.querySelector('.cut-monitor video')?.duration > 4);
  await buttons('Safe area').click();
  await page.getByLabel('Seek cut').fill('1.5');
  await buttons('Next step').click();
  assert(await page.locator('.screen video').evaluate((v) => v.currentTime > 1.52));
  await buttons('Play or pause cut').click();
  await page.waitForTimeout(280);
  await buttons('Play or pause cut').click();
  assert(await page.locator('.screen video').evaluate((v) => v.currentTime > 1.6));
  await widths('editor');
  await buttons('Studio theme').click();
  await shot('light-cut');
  await buttons('Background jobs').click();
  await page.locator('.resources').waitFor();
  await page.keyboard.press('Escape');
  await buttons('Notifications').click();
  await page.keyboard.press('Escape');
  await buttons('Dashboard').click();
  await page.locator('.studio-lead').waitFor();
  await shot('light-dash');
  await buttons('Upload Videos').click();
  await buttons('Upload media').click();
  await page.getByLabel('Auto-run AI Analysis').uncheck();
  await page
    .locator('main input[type=file]')
    .setInputFiles(path.join(root, 'frontend/src/showcase/media/orbit0.mp4'));
  await page.locator('.v-item').first().waitFor({ state: 'attached', timeout: 16000 });
  await page.keyboard.press('Escape');
  await buttons('Grid view').click();
  await page.locator('.library-grid button').first().waitFor();
  await page.locator('.library-grid .v-poster').hover();
  await page.waitForFunction(() => document.querySelector('.library-grid video')?.currentTime > 0);
  await shot('library');
  await page.locator('.library-grid .v-item').click();
  await buttons('Open analyzer').click();
  await page.waitForFunction(() => document.querySelector('.analysis-view video')?.duration > 4);
  await shot('analysis');
  // Exercise draft operations on an independent browser-only fixture.
  const original = await page.locator('.analysis-view video').getAttribute('src');
  await buttons('Shorts Studio').click();
  await page.waitForFunction(() => document.querySelector('.ed-plane video')?.readyState >= 2);
  await buttons('Play or pause cut').click();
  await page.waitForFunction(() => document.querySelector('.ed-plane video')?.currentTime > 0.2);
  await buttons('Play or pause cut').click();
  await page.getByLabel('Seek cut').fill('1000');
  await buttons('Split video').click();
  await page.locator('.ed-tabs').getByRole('button', { name: 'Captions' }).click();
  await buttons('Add caption').click();
  const selected = page.getByLabel('Selected text');
  await selected.fill('पहली उड़ान');
  await page.getByLabel('Seek cut').fill('1800');
  await buttons('Split cue').click();
  assert.equal(await selected.inputValue(), 'उड़ान');
  await buttons('Undo').click();
  assert.equal(await selected.inputValue(), 'पहली उड़ान');
  await selected.fill('उड़ान');
  await buttons('Save').click();
  await page.getByText('Version 1', { exact: true }).waitFor();
  await page.goto(target + '/studio?persisted=1#shorts');
  await page.locator('.ed-tabs').getByRole('button', { name: 'Captions' }).click();
  assert.equal(await page.getByLabel('Selected text').inputValue(), 'उड़ान');
  await widths('composition');
  assert.deepEqual(report.composition.overflow, []);
  await page.route(target + '/api/clips', (route) =>
    route.fulfill({
      json: [
        {
          id: 'local-preview',
          preview_url: original,
          title: 'Test cut',
          status: 'ready',
          clip_index: 1,
          purpose: 'test',
          start_time: 0,
          end_time: 5,
          duration: 5,
          language: 'en',
          description: '',
          cover_text: '',
          caption: '',
          hashtags: [],
          title_alternatives: [],
          editing_style: 'clean',
          subtitle_preset: 'clean',
          subtitle_cues: [{ id: 1, start: 0, end: 5, text: 'First light over the water' }],
          shot_plan: [{ clip_start: 0, clip_end: 5, shot_index: 1 }],
        },
      ],
    }),
  );
  await page.goto(target + '/studio?sample=1#shorts');
  await page.getByRole('button', { name: /Generated shorts/ }).click();
  await page.waitForFunction(() => document.querySelector('.cut-monitor video')?.duration > 4);
  await page.getByLabel('Seek cut').fill('2');
  await buttons('Split cue').click();
  const cues = page.locator('.track.subtitles button');
  assert.equal(await cues.count(), 2);
  await buttons('Undo cue edit').click();
  assert.equal(await cues.count(), 1);
  await buttons('Redo').click();
  assert.equal(await cues.count(), 2);
  await cues.first().click();
  await buttons('Merge next cue').click();
  assert.equal(await cues.count(), 1);
  await shot('timeline');
  await context.tracing.stop({ path: path.join(dir, 'interaction.zip') });
  report.errors = errors;
  console.log(JSON.stringify(report));
  fs.writeFileSync(path.join(dir, 'report.json'), JSON.stringify(report, null, 2));
  assert.deepEqual(errors, []);
  for (const name of ['public', 'dashboard', 'editor']) assert.deepEqual(report[name].overflow, []);
} finally {
  await browser?.close();
  api.kill();
}
