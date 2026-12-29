// Run from the repository root after a production build. Only the loopback sandbox is used.
import { chromium } from 'playwright-core';
import { spawn, execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

import assert from 'node:assert/strict';
const python = process.env.CLIPPER_TEST_PYTHON || 'python',
  root = process.cwd();

const api = spawn(
  python,
  [
    '-c',
    `from backend.sandbox import configure_sandbox
from pathlib import Path
import os,uvicorn
configure_sandbox(Path.cwd())
print(os.getpid(),flush=True)
uvicorn.run("backend.main:app",host="127.0.0.1",port=0,access_log=False)`,
  ],
  { cwd: process.env.LOAD_ROOT || root, windowsHide: true },
);

const endpoint = new Promise((resolve) =>
  api.stderr.on('data', (s) => {
    const m = s.toString().match(/http:\/\/127.0.0.1:\d+/);
    if (m) resolve(m[0]);
  }),
);
let browser;
try {
  const target = await endpoint;
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  await page.route('**/*', (r) => (new URL(r.request().url()).origin === target ? r.continue() : r.abort()));

  const where = path.join(root, '.tmp', 'parity');
  fs.mkdirSync(where, { recursive: true });
  page.setDefaultTimeout(15000);
  page.on('pageerror', (e) => console.log(e.message));
  const add = async (name, file) => {
    const res = await page.request.post(target + '/api/videos/upload', {
      multipart: {
        files: { name, mimeType: 'video/mp4', buffer: fs.readFileSync(file) },
        auto_analyze: 'false',
      },
    });
    assert(res.ok());
    return (await (await page.request.get(target + '/api/videos')).json())[0].id;
  };
  const film = path.join(root, 'frontend/src/showcase/media');
  const alt = await add('Ocean.mp4', path.join(film, 'orbit11.mp4'));
  const source = path.join(where, 'original-signal.mp4');
  execFileSync(process.env.FFMPEG || 'ffmpeg', [
    '-loglevel',
    'error',
    '-y',
    '-i',
    path.join(film, 'orbit0.mp4'),
    '-f',
    'lavfi',
    '-i',
    'anoisesrc=color=pink:sample_rate=48000:duration=5:amplitude=0.65:seed=67',
    '-c:v',
    'copy',
    '-c:a',
    'aac',
    '-shortest',
    source,
  ]);
  const main = await add('Afterglow.mp4', source);
  const row = (id, kind, clip, flags = {}) => ({
    id,
    name: id,
    kind,
    clips: [{ id: id + '1', start: 0, length: 2500, ...clip }],
    ...flags,
  });
  const edit = {
    version: 2,
    ratio: '16:9',
    normalize: true,
    saturation: 1.1,
    tracks: [
      row('Flight', 'video', { source: main, offset: 500, values: { saturation: 0.86 } }, { mute: true }),
      row(
        'Ocean',
        'video',
        {
          source: alt,
          offset: 250,
          start: 250,
          length: 2000,
          transition: 'reveal',
          fadeIn: 750,
          fadeOut: 300,
          values: { scale: 0.32, angle: 6, y: 31, opacity: 0.93 },
          keys: {
            x: [
              { at: 0, value: 25, ease: 'bezier' },
              { at: 1650, value: 77 },
            ],
          },
        },
        { mute: true },
      ),
      row('Marker', 'graphic', { shape: 'circle', color: '#17fb6a', values: { x: 12, y: 68, scale: 0.34 } }),
      row('Super', 'text', {
        text: 'पहली उड़ान',
        font: 'Nirmala UI',
        spacing: 2,
        size: 95,
        start: 500,
        length: 1500,
        values: { y: 81 },
        words: [
          { text: 'पहली', start: 0, end: 670 },
          { text: 'उड़ान', start: 710, end: 1500 },
        ],
      }),
      row(
        'Dialogue',
        'audio',
        { source: main, offset: 500, fadeIn: 120, fadeOut: 200 },
        { dialogue: true, compress: true, bass: 1, denoise: 4 },
      ),
      row(
        'Atmosphere',
        'audio',
        {
          source: main,
          speed: 1.1,
          keys: {
            gain: [
              { at: 0, value: 0.1 },
              { at: 1800, value: 0.65 },
            ],
          },
        },
        { duck: true },
      ),
    ],
  };
  const url = target + '/api/assembly/' + main;
  const save = await page.request.post(url + '?base=0', { data: edit });
  assert(save.ok(), await save.text());
  const btn = (name) => page.getByRole('button', { name, exact: true });
  const open = async () => {
    const address = target + '/studio#shorts';
    if (page.url() === address) await page.reload();
    else await page.goto(address);
    await btn('Multitrack').click();
    await page.locator('.as-picture img').waitFor();
  };
  await open();
  await page.getByLabel('Playhead', { exact: true }).fill('750');
  await page.waitForTimeout(210);
  await page.locator('.as-picture img').waitFor();
  await page.screenshot({ path: path.join(where, 'editor.png') });
  await btn('Render MP4').click();
  const seek = page.getByLabel('Playhead', { exact: true });
  const times = [0, 500, 750, 1250, 2000, 2250];
  const heap = [];
  for (const t of [...times, ...times]) {
    const response = page.waitForResponse((r) => r.url().endsWith('/still?ms=' + t));
    await seek.fill(String(t));
    assert((await response).ok());
    await page.waitForTimeout(110);
    const img = page.locator('.as-picture img');
    await img.evaluate((el) => el.decode());
    await img
      .evaluate((el, t) => {
        const ctx = document.createElement('canvas');
        ctx.width = el.naturalWidth;
        ctx.height = el.naturalHeight;
        ctx.getContext('2d').drawImage(el, 0, 0);
        return ctx.toDataURL();
      }, t)
      .then((data) =>
        fs.writeFileSync(path.join(where, 'preview' + t + '.png'), Buffer.from(data.split(',')[1], 'base64')),
      );
    heap.push(await page.evaluate(() => performance.memory.usedJSHeapSize / 1e6));
  }
  await btn('Play render').waitFor({ timeout: 90000 });
  const data = await (await page.request.get(url)).json();
  assert.equal(data.history.length, 1);
  assert.equal(data.edit.tracks[3].clips[0].text, edit.tracks[3].clips[0].text);
  assert.equal(data.edit.tracks[3].clips[0].start, 500);
  assert.equal(data.edit.tracks[1].clips[0].keys.x[0].ease, 'bezier');
  console.log(data.qc, heap);
  assert(data.qc.lufs > -30 && data.qc.peak_dbtp < 0);
  fs.writeFileSync(path.join(where, 'qc.json'), JSON.stringify({ times, qc: data.qc, heap }, null, 2));
  fs.writeFileSync(path.join(where, 'export.mp4'), await (await page.request.get(url + '/1/film')).body());
  await open();
  await btn('Play render').click();
  const playback = page.locator('.as-picture video');
  await playback.evaluate(async (v) => {
    await v.play();
    v.pause();
  });
  for (const t of times) {
    const uri = await playback.evaluate(async (v, t) => {
      const wait = new Promise((ok) => v.addEventListener('seeked', ok, { once: true }));
      v.currentTime = (t + 2) / 1000;
      await wait;
      const ctx = document.createElement('canvas');
      ctx.width = v.videoWidth;
      ctx.height = v.videoHeight;
      ctx.getContext('2d').drawImage(v, 0, 0);
      return ctx.toDataURL();
    }, t);
    fs.writeFileSync(path.join(where, 'export' + t + '.png'), Buffer.from(uri.split(',')[1], 'base64'));
  }
  for (const width of [320, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 844 });
    if (width <= 880) {
      await btn('Monitor').click();
      await page.screenshot({ path: path.join(where, 'mobile' + width + '.png') });
      await btn('Properties').click();
    }
    assert(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
      'overflow ' + width,
    );
  }
  const manifest = await page.request.get(url + '/1/lineage');
  assert(manifest.ok());
  const evidence = await manifest.json();
  assert.equal(evidence.checks.sha256, data.qc.sha256);
  assert.equal(Object.keys(evidence.checks.source_sha256).length, 2);
  const second = { ...edit, saturation: 0, tracks: [row('Flight', 'video', { source: main, length: 1500 })] };
  const draft = await page.request.post(url + '?base=1', { data: second });
  assert(draft.ok(), await draft.text());
  assert((await page.request.post(url + '/2/render', { data: {} })).ok());
  const deadline = Date.now() + 90000;
  while (!(await (await page.request.get(url)).json()).history[0].ready) {
    assert(Date.now() < deadline, 'second revision did not render');
    await page.waitForTimeout(400);
  }
  await open();
  const review = page.getByRole('dialog', { name: 'Compare versions' });
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    if (width < 880) await btn('Monitor').click();
    await btn('Compare versions').click();
    await review.waitFor();
    const slider = review.getByLabel('Compare playhead');
    await page.waitForFunction(() => document.querySelector('.as-review input')?.max === '1500');
    assert.equal(await review.getByLabel('Version A').inputValue(), '2');
    assert.equal(await review.getByLabel('Version B').inputValue(), '1');
    await slider.fill('510');
    await page.waitForFunction(() =>
      [...document.querySelectorAll('.as-versions video')].every(
        (v) => v.readyState >= 2 && !v.seeking && Math.abs(v.currentTime - 0.51) < 0.01,
      ),
    );
    await btn('Audio B').click();
    assert.deepEqual(await review.locator('video').evaluateAll((videos) => videos.map((v) => v.muted)), [
      true,
      false,
    ]);
    await page.screenshot({ path: path.join(where, 'versions' + width + '.png') });
    const metrics = await review.evaluate((d) => [
      d.scrollWidth,
      d.clientWidth,
      d.getBoundingClientRect().right,
      innerWidth,
    ]);
    assert(metrics[0] <= metrics[1] + 1 && metrics[2] <= metrics[3], JSON.stringify(metrics));
    await btn('Play both').click();
    await btn('Pause both').waitFor();
    await page.waitForFunction(() =>
      [...document.querySelectorAll('.as-versions video')].every((v) => v.currentTime > 0.75 && !v.paused),
    );
    await btn('Pause both').click();
    assert(await review.locator('video').evaluateAll((videos) => videos.every((v) => v.paused)));
    await slider.fill('1240');
    await btn('Play both').click();
    await page.waitForFunction(() => document.querySelector('.as-review input').value === '1500');
    await btn('Play both').click();
    await page.waitForFunction(() =>
      [...document.querySelectorAll('.as-versions video')].every((v) => v.currentTime < 0.8 && !v.paused),
    );
    if (width === 390) await btn('Close comparison').click();
    else await page.keyboard.press('Escape');
    await review.waitFor({ state: 'hidden' });
    assert.equal(await page.locator('.as-versions video').count(), 0);
  }
  assert.equal((await (await page.request.get(url)).json()).history.length, 2);
  console.log('PASS');
} finally {
  await browser?.close();
  api.kill();
}
