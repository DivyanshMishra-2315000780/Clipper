// Run from the repository root after a production build. Only the loopback sandbox is used.
import { chromium } from 'playwright-core';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import readline from 'node:readline';
import assert from 'node:assert/strict';
const python = process.env.CLIPPER_TEST_PYTHON || 'python',
  root = process.cwd();
const [name, ...modes] = process.argv.slice(2);
const dest = path.join(root, '.tmp', name + '.json');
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
const pid = new Promise((resolve) => api.stdout.once('data', (v) => resolve(v.toString().trim())));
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
  const page = await browser.newPage({ viewport: { width: 1366, height: 850 } });
  await page.route('**/*', (r) => (new URL(r.request().url()).origin === target ? r.continue() : r.abort()));
  const file = path.join(root, 'frontend/src/showcase/media/orbit0.mp4');
  const upload = await page.request.post(target + '/api/videos/upload', {
    multipart: {
      files: { name: 'Film.mp4', mimeType: 'video/mp4', buffer: fs.readFileSync(file) },
      auto_analyze: 'false',
    },
  });
  assert(upload.ok());
  await page.goto(target + '/studio#shorts');
  const v = page.locator('.ed-plane video').first();
  await v.waitFor();
  await page.waitForFunction(() => document.querySelector('.ed-plane video').readyState >= 2);
  await v.evaluate((v) => {
    v.loop = true;
    v.muted = true;
  });
  await page.waitForTimeout(1500);
  const results = [];
  for (let trial = 0; trial < 5; trial++)
    for (let offset = 0; offset < modes.length; offset++) {
      const mode = modes[(offset + trial) % modes.length];
      await page.getByLabel('Seek cut').fill('150');
      await v.evaluate((v) => v.play());
      const child = spawn(python, ['tests/perf_load.py', mode, await pid], {
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'inherit'],
      });
      const lines = readline.createInterface({ input: child.stdout })[Symbol.asyncIterator]();
      assert.equal((await lines.next()).value, 'ready');
      const measure = page.evaluate(async () => {
        const v = document.querySelector('.ed-plane video'),
          q = v.getVideoPlaybackQuality(),
          then = performance.now(),
          frames = [],
          long = [],
          latency = [];
        const observer = new PerformanceObserver((l) => long.push(...l.getEntries().map((e) => e.duration)));
        observer.observe({ type: 'longtask' });
        let last = then,
          id,
          delivered = 0;
        function frame() {
          delivered++;
          id = v.requestVideoFrameCallback(frame);
        }
        id = v.requestVideoFrameCallback(frame);
        function read(e) {
          latency.push(performance.now() - e.timeStamp);
        }
        addEventListener('pointermove', read);
        do {
          await new Promise((r) => requestAnimationFrame(r));
          const t = performance.now();
          frames.push(t - last);
          last = t;
        } while (performance.now() - then < 2800);
        removeEventListener('pointermove', read);
        v.cancelVideoFrameCallback(id);
        observer.disconnect();
        const end = v.getVideoPlaybackQuality(),
          elapsed = (last - then) / 1000;
        const p95 = (x) => x.sort((a, b) => a - b)[Math.ceil(0.95 * x.length) - 1] ?? null;
        return {
          raf: frames.length / elapsed,
          interval95: p95(frames),
          video: delivered / elapsed,
          decoded: end.totalVideoFrames - q.totalVideoFrames,
          dropped: end.droppedVideoFrames - q.droppedVideoFrames,
          heap: performance.memory.usedJSHeapSize / 1e6,
          input95: p95(latency),
          blocked: long.reduce((a, b) => a + b, 0),
          webgl: !!document.querySelector('canvas'),
        };
      });
      for (let i = 0; i < 18; i++) {
        await page.mouse.move(490 + i * 6, 390);
        await page.waitForTimeout(110);
      }
      const data = await measure;
      await v.evaluate((v) => v.pause());
      const row = { trial, mode, ...data, ...JSON.parse((await lines.next()).value) };
      results.push(row);
      fs.writeFileSync(dest, JSON.stringify(results, null, 2));
      console.log(mode, trial, row.raf.toFixed(1), row.video.toFixed(1), row.ffThreads);
    }
} finally {
  await browser?.close();
  api.kill();
}
