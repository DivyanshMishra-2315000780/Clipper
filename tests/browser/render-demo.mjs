// Original films for the public demo. No network or user library input.
import { chromium } from 'playwright-core';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
const out = fileURLToPath(new URL('../../frontend/src/showcase/media/', import.meta.url));
fs.mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: 'chrome', headless: true });
try {
  const page = await browser.newPage();
  await page.setContent('<canvas width="1152" height="648"></canvas>');
  await page.evaluate(() => {
    const canvas = document.querySelector('canvas'),
      c = canvas.getContext('2d', { alpha: false });
    const { PI, sin, cos, abs, pow } = Math,
      tau = 2 * PI;
    function polygon(points, color) {
      c.fillStyle = color;
      c.beginPath();
      for (const p of points) c.lineTo(...p);
      c.closePath();
      c.fill();
    }
    function line(x, y, u, v, col, w = 1) {
      c.strokeStyle = col;
      c.lineWidth = w;
      c.beginPath();
      c.moveTo(x, y);
      c.lineTo(u, v);
      c.stroke();
    }
    function circle(x, y, r, col) {
      c.beginPath();
      c.arc(x, y, r, 0, tau);
      c.fillStyle = col;
      c.fill();
    }
    const grain = document.createElement('canvas');
    grain.width = 1152;
    grain.height = 648;
    const g = grain.getContext('2d'),
      pix = g.createImageData(1152, 648);
    let seed = 753;
    const rand = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296;
    for (let i = 0; i < pix.data.length; i += 4) {
      pix.data[i] = pix.data[i + 1] = pix.data[i + 2] = rand() * 255;
      pix.data[i + 3] = 15;
    }
    g.putImageData(pix, 0, 0);
    window.frame = (type, t) => {
      seed = 430;
      const a = t * tau,
        night = type === 1,
        ice = type === 2;
      const sky = c.createLinearGradient(0, 0, 0, 490);
      (night
        ? ['#06082d', '#452373', '#ff648e', '#ffa696']
        : ice
          ? ['#082e48', '#328893', '#ffeeae', '#fa936b']
          : ['#381b57', '#c1425a', '#ff853a', '#ffcd69']
      ).forEach((v, i) => sky.addColorStop([0, 0.41, 0.73, 1][i], v));
      c.fillStyle = sky;
      c.fillRect(0, 0, 1152, 648);
      const x = 576 + sin(a) * 70,
        y = 275 + cos(a) * 16;
      for (let i = 0; i < 540; i++) circle(rand() * 1152, rand() * 274, rand() ** 4 * 1.5, '#fffcdd95');
      c.shadowColor = night ? '#aeadff' : '#ffde69';
      c.shadowBlur = 54;
      circle(x, y, 139, night ? '#c8c7ff' : '#fff1b1');
      c.shadowBlur = 0;
      if (ice) {
        c.save();
        c.translate(x, y);
        c.rotate(-0.36);
        for (let j = 0; j < 15; j++) {
          c.beginPath();
          c.ellipse(0, 0, 225 + j * 6, 22 + j, 0, -0.43, 3.62);
          c.strokeStyle = '#fffcec9a';
          c.lineWidth = 2;
          c.stroke();
        }
        c.restore();
        circle(785, 120, 36, '#eadbb8');
        circle(382, 292, 19, '#fff8ee');
      }
      if (night) circle(x + 44, y - 35, 131, '#482870');
      for (let i = 0; i < 190; i++) {
        const v = rand() * 420,
          u = rand() * 1500 - 220 + sin(a + i) * 18;
        polygon(
          [
            [u, v],
            [u + rand() * 240, v - 5],
            [u + rand() * 96, v + rand() * 6],
          ],
          '#ffecd415',
        );
      }
      const colors = night
        ? ['#8b457d', '#602865', '#421d53', '#2e1948', '#170f32', '#080a1d']
        : ice
          ? ['#649ca0', '#386878', '#254659', '#182942', '#0b1d2d', '#02101a']
          : ['#e57642', '#bc4743', '#852744', '#441c3c', '#1e1330', '#100d20'];
      function ridge(i, base) {
        const points = [];
        for (let j = -60; j <= 1212; j += 3) {
          let u = j + sin(a) * i * 6;
          const shape = abs(u - 576) / 576;
          let h =
            base -
            pow(shape, 1.25) * (150 + i * 24) +
            35 * sin(u / 62 + 2 * i) +
            19 * sin(u / 31 + 5 * i) +
            8 * sin(u / 12 + i) +
            5 * sin(u / 4) +
            8 * rand();
          points.push([j, h]);
        }
        polygon([[0, 680], ...points, [1152, 680]], colors[i]);
        for (let j = 1; j < points.length; j++) {
          const [u, v] = points[j],
            [p, q] = points[j - 1];
          if ((v - q) * (u - 576) < 0)
            polygon(
              [
                [u, v],
                [p, q],
                [u + (u - 576) * rand() * 0.18, v + rand() * 80],
              ],
              ice ? '#98ffef22' : '#ff9f621b',
            );
        }
      }
      if (night) {
        for (let j = 0; j < 3; j++)
          for (let u = -50; u < 1200; ) {
            const w = 20 + rand() * 62,
              v = 388 - abs(u - 576) * 0.49 * rand() + 65 * rand(),
              px = u + j * sin(a) * 13;
            c.fillStyle = colors[2 + j];
            c.fillRect(px, v, w, 510 - v);
            line(px + 6, v, px + 6, v - 40 * rand(), colors[2 + j], 2);
            for (let k = 0; k < w - 8; k += 8)
              for (let h = v + 10; h < 455; h += 9)
                if (rand() < 0.22) {
                  c.fillStyle = rand() < 0.6 ? '#f59ddd' : '#8688fa';
                  c.fillRect(px + 4 + k, h, 4, 3);
                }
            u += w + rand() * 10;
          }
      } else for (let i = 0; i < 4; i++) ridge(i, 404 + i * 43);
      const lake = c.createLinearGradient(0, 456, 0, 648);
      lake.addColorStop(0, night ? '#eb6aab' : ice ? '#ffc163' : '#f98541');
      lake.addColorStop(1, colors[4]);
      c.fillStyle = lake;
      c.fillRect(0, 456, 1152, 200);
      for (let i = 0; i < 1580; i++) {
        const u = rand() * 1152,
          v = 456 + rand() * 195;
        const n = sin(a * 2 + i) * 10;
        line(
          u + n,
          v,
          u + rand() * 55 + n,
          v,
          abs(u - x) < rand() * (v - 410) ? '#fff7ba9f' : '#24053739',
          rand() * 2,
        );
      }
      ridge(4, 680);
      ridge(5, 774);
      // Tracking subject with two vapor trails
      const sx = x + 18,
        sy = 280 + sin(2 * a) * 26;
      c.save();
      c.translate(sx, sy);
      c.rotate(-0.13 + sin(a) * 0.09);
      const plume = c.createLinearGradient(-540, 0, 0, 0);
      plume.addColorStop(0, '#fffcda00');
      plume.addColorStop(1, '#fffce1');
      for (const v of [-6, 7])
        polygon(
          [
            [-15, v],
            [-655, v - 8],
            [-670, v + 6],
          ],
          plume,
        );
      polygon(
        [
          [-43, -12],
          [66, 0],
          [-42, 13],
          [-25, 1],
        ],
        '#140e24',
      );
      polygon(
        [
          [-21, -3],
          [-48, -24],
          [21, 0],
          [-48, 24],
        ],
        '#1e112e',
      );
      polygon(
        [
          [-48, -24],
          [32, 0],
          [-17, -5],
        ],
        '#fff3dd',
      );
      polygon(
        [
          [-38, 18],
          [22, 0],
          [58, 0],
        ],
        '#853950',
      );
      circle(-27, 0, 3, 'white');
      c.restore();
      if (type >= 3) {
        const color = ['#ffc393', '#c2faff', '#befbdd'][type - 3];
        const bg = c.createRadialGradient(576, 320, 0, 576, 320, 660);
        bg.addColorStop(0, ['#b54a2b', '#006683', '#117363'][type - 3]);
        bg.addColorStop(1, '#0c0920');
        c.fillStyle = bg;
        c.fillRect(0, 0, 1152, 648);
        for (let u = 0; u <= 1152; u += 48) for (let v = 0; v <= 648; v += 48) circle(u, v, 1, '#ffffff44');
        c.save();
        c.translate(576, 324);
        c.lineWidth = 8;
        c.strokeStyle = color;
        c.lineCap = 'round';
        if (type === 3) {
          for (let u = -560; u < 560; u += 12)
            if (abs(u) > 120) {
              let h = 8 + rand() * 100 * abs(sin(a * 2 + u * 0.01));
              line(u, -h, u, h, color, 6);
            }
          c.beginPath();
          c.roundRect(-56, -152, 112, 212, 56);
          c.fillStyle = color;
          c.fill();
          c.beginPath();
          c.arc(0, 0, 96, 0, Math.PI);
          c.stroke();
          line(0, 96, 0, 156, color, 8);
          line(-55, 156, 55, 156, color, 8);
        } else if (type === 4) {
          for (let j = 0; j < 4; j++) {
            for (let k = -110; k < 120; k += 22) {
              line(k, 133, k, 575, color + '6a', 2);
              circle(k, 133 + ((t * 350 + k + 110) % 350), 4, color);
            }
            c.rotate(1.5707963268);
          }
          c.strokeRect(-127, -127, 254, 254);
          c.fillStyle = color;
          c.fillRect(-106, -106, 212, 212);
          c.fillStyle = '#02344a';
          c.font = 'bold 105px Arial';
          c.fillText('AI', -53, 38);
        } else {
          for (let j = -3; j <= 3; j++) {
            const h = 175 + j * 34 + 40 * sin(a + j);
            c.fillStyle = color;
            c.fillRect(j * 57 - 21, 168 - h, 42, h);
          }
        }
        c.restore();
      }
      c.drawImage(grain, 0, 0);
      return canvas.toDataURL('image/jpeg', 0.83).split(',')[1];
    };
  });
  for (let i = 0; i < 6; i++) {
    const ff = spawn(
      process.env.FFMPEG,
      [
        '-v',
        'error',
        '-f',
        'image2pipe',
        '-framerate',
        '24',
        '-i',
        'pipe:0',
        '-c:v',
        'libx264',
        '-preset',
        'fast',
        '-threads',
        '2',
        '-crf',
        '25',
        '-pix_fmt',
        'yuv420p',
        '-movflags',
        '+faststart',
        '-n',
        out + 'orbit' + i + '.mp4',
      ],
      { stdio: ['pipe', 'inherit', 'inherit'], windowsHide: true },
    );
    const complete = once(ff, 'exit');
    for (let j = 0; j < 120; j++) {
      const buf = Buffer.from(await page.evaluate(([i, j]) => window.frame(i, j / 120), [i, j]), 'base64');
      if (j === 0) fs.writeFileSync(out + 'orbit' + i + '.jpg', buf, { flag: 'wx' });
      if (!ff.stdin.write(buf)) await once(ff.stdin, 'drain');
    }
    ff.stdin.end();
    if ((await complete)[0]) throw Error('Encoding failed');
    console.log('Rendered shot', i);
  }
} finally {
  await browser.close();
}
