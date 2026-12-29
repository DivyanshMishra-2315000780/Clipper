// Exercise real HTTP routes on fresh loopback ports. Never reuse a running API.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { chromium } from 'playwright-core';
import { createServer } from '../../frontend/node_modules/vite/dist/node/index.js';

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
let vite, browser;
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
  process.chdir(path.join(root, 'frontend'));
  vite = await createServer({
    root: path.join(root, 'frontend'),
    server: { host: '127.0.0.1', port: 0, proxy: { '/api': { target } } },
  });
  await vite.listen();
  const origin = 'http://127.0.0.1:' + vite.httpServer.address().port;
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('response', (r) => {
    if (r.status() >= 400) errors.push([r.status(), new URL(r.url()).pathname]);
  });
  await page.route('**/*', (route) =>
    new URL(route.request().url()).origin === origin ? route.continue() : route.abort(),
  );
  await page.goto(origin + '/studio');
  const health = await (await page.request.get(origin + '/api/health')).json();
  assert.equal(health.ffmpeg_available, true);
  const nav = page.locator('nav button');
  await nav.first().waitFor();
  assert.equal(await nav.count(), 10);
  assert.equal(await page.locator('nav').evaluate((el) => getComputedStyle(el).display), 'flex');
  for (const button of await nav.all()) {
    await button.click();
    const name = await button.innerText();
    if (name === 'Publishing Queue') await page.getByText(/External posts stay/).waitFor();
    if (name === 'Upload Videos') {
      await page.getByRole('button', { name: 'Upload media' }).click();
      await page
        .getByText(/Upload an authorized master/)
        .last()
        .waitFor();
      await page.keyboard.press('Escape');
    }
    if (name === 'Analytics') {
      const form = page.locator('form');
      await form.locator('[placeholder="clip_..."]').fill('local-test');
      for (const views of [100, 125]) {
        await form.locator('input[type=number]').first().fill(String(views));
        const result = page.waitForResponse((response) => response.request().method() === 'POST');
        await form.locator('button[type=submit]').click();
        assert.ok((await result).ok(), 'Local metric submission should succeed through the Vite proxy');
        await page.getByText(views + ' views', { exact: true }).waitFor();
      }
      await page.getByText('+25', { exact: true }).waitFor();
    }
    console.log('Visited', name);
  }
  assert.deepEqual(errors, []);
  console.log('Passed browser smoke. FFprobe available:', health.ffprobe_available);
} finally {
  api.kill();
  await browser?.close();
  await vite?.close();
}
