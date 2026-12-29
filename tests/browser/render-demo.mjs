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
      if (type >= 6) {
        const grad = c.createLinearGradient(0, 0, 1152, 648);
        const palette = [
          ['#182343', '#594582'],
          ['#f7e3af', '#dda589'],
          ['#121623', '#465164'],
          ['#411860', '#0c1339'],
          ['#20354b', '#326e72'],
          ['#032b3c', '#087f85'],
        ][type - 6];
        grad.addColorStop(0, palette[0]);
        grad.addColorStop(1, palette[1]);
        c.fillStyle = grad;
        c.fillRect(0, 0, 1152, 648);
        const rect = (x, y, w, h, r, color) => {
          c.fillStyle = color;
          c.beginPath();
          c.roundRect(x, y, w, h, r);
          c.fill();
        };
        const text = (s, x, y, size, color = '#fff') => {
          c.fillStyle = color;
          c.font = 'bold ' + size + 'px Arial';
          c.fillText(s, x, y);
        };
        if (type === 6 || type === 10) {
          const interview = type === 10;
          for (let i = 0; i < 2; i++) {
            const x = interview ? 230 + i * 660 : 308 + i * 540,
              y = interview ? 278 : 310;
            const active = sin(a) * (1 - 2 * i);
            c.save();
            c.translate(x, y);
            c.scale(i ? -1 : 1, 1);
            circle(0, 0, 200 + active * 9, '#ffffff0b');
            circle(0, 0, 166, '#ffffff0a');
            const skin = i ? '#df916b' : '#f8bd88',
              hair = i ? '#230f28' : '#382032';
            rect(-110, -153, 206, 303, 94, hair);
            rect(-154, 98, 321, 385, 130, i ? '#f08752' : '#8c8dea');
            rect(-25, 33, 65, 97, 25, skin);
            rect(-74, -112, 177, 202, 76, skin);
            circle(-42, -95, 75, hair);
            circle(33, -117, 55, hair);
            circle(-69, 10, 29, skin);
            circle(51, -22, 7, '#20132c');
            rect(66, 26, 28, Math.max(3, active * 15), 4, '#6f2630');
            if (!interview) {
              rect(-110, -58, 78, 115, 36, '#171224');
              circle(-71, -1, 25, '#a18dcc');
              line(171, 68, 186, 348, '#141422', 26);
              rect(128, 8, 90, 156, 42, '#211e35');
              for (let j = 0; j < 6; j++) line(144, 41 + j * 12, 197, 41 + j * 12, '#9184bc', 4);
            } else {
              rect(-130, 207, 282, 80, 8, '#13233f');
              c.scale(i ? -1 : 1, 1);
              text(i ? 'FOUNDER' : 'HOST', -80, 255, 29);
            }
            c.restore();
          }
          if (interview) {
            text('THE NEXT', 443, 165, 48);
            text('CHAPTER', 443, 218, 48, '#f4cf83');
            for (let i = 0; i < 7; i++)
              rect(
                456 + 35 * i,
                438 - 18 * i - 16 * sin(a + i),
                21,
                100 + i * 18 + 16 * sin(a + i),
                5,
                '#b7e7d8',
              );
          } else
            for (let j = 0; j < 25; j++) {
              const h = 8 + 37 * abs(sin(j * 5 + a * 4));
              rect(435 + j * 11, 81 - h / 2, 7, h, 3, '#ffc984');
            }
          const words =
            sin(a) > 0
              ? interview
                ? 'What changed?'
                : 'Where do we begin?'
              : interview
                ? 'We built it together.'
                : 'With a great question.';
          rect(360, 550, 432, 66, 16, '#130d20dd');
          text(words, 409, 594, 32, '#fff');
        } else if (type === 7) {
          text('01   /   FIELD NOTES', 82, 100, 24, '#752d30');
          text('Orbit', 70, 284, 130, '#382034');
          text('in motion', 77, 360, 61, '#92392f');
          c.save();
          c.translate(775, 320);
          c.rotate(-0.4);
          for (let i = 0; i < 3; i++) {
            c.strokeStyle = '#70323466';
            c.lineWidth = 3;
            c.beginPath();
            c.ellipse(0, 0, 150 + i * 61, 95 + i * 54, 0, 0, tau);
            c.stroke();
          }
          circle(0, 0, 70, '#bf3f25');
          circle(211 * cos(a), 149 * sin(a), 29, '#3e2857');
          circle(272 * cos(a * 2), 203 * sin(a * 2), 16, '#166b78');
          c.restore();
          line(78, 528, 1060, 528, '#28173544', 5);
          line(78, 528, 78 + 982 * t, 528, '#8e302d', 5);
        } else if (type === 8) {
          c.save();
          c.translate(576, 314 + 18 * sin(a));
          c.rotate(-0.21 + sin(a) * 0.13);
          for (let j = 43; j >= 0; j--)
            rect(-255 + j, -139 + j * 0.6, 508, 290, 50, j ? '#1b2030' : '#b6bac7');
          rect(-255, -103, 508, 210, 18, '#282d39');
          rect(-207, -176, 125, 38, 11, '#8e95a3');
          for (let j = 120; j > 0; j -= 5) circle(32, 4, j, j % 10 ? '#1b1d2c' : '#41465b');
          circle(32, 4, 84, '#0d1931');
          circle(32, 4, 60, '#192f50');
          circle(32, 4, 41, '#070e1d');
          circle(20 + 21 * sin(a), -18, 15, '#7dd6fd88');
          circle(-182, -32, 11, '#fe884b');
          c.restore();
          line(621, 305, 851, 155, '#b2ecfe', 2);
          line(851, 155, 1022, 155, '#b2ecfe', 2);
          text('35 MM', 867, 132, 28);
          text('FOCUS    /    01', 72, 587, 28, '#bdd6eb');
        } else if (type === 9) {
          for (let j = 0; j < 48; j++) {
            c.save();
            c.translate(576 + cos(a + j * 0.13) * 132, 326 + sin(a + j * 0.12) * 90);
            c.rotate(j * 0.068 + a);
            c.strokeStyle = 'hsl(' + (168 + 3 * j) + ',85%,69%)';
            c.lineWidth = 4;
            c.beginPath();
            c.roundRect(-170 - j * 1.4, -172, 340 + j * 2.8, 344, 32);
            c.stroke();
            c.restore();
          }
          text('PHASE    /    ' + String(Math.round(t * 119)).padStart(3, '0'), 48, 603, 26);
        } else {
          for (let j = 0; j < 220; j++)
            circle(rand() * 1152, (rand() * 648 - 150 * t + 648) % 648, rand() * 4, '#bef5f52e');
          for (let j = 0; j < 7; j++)
            polygon(
              [
                [180 + j * 74, 0],
                [240 + j * 74, 0],
                [600 + j * 81, 648],
                [512 + j * 64, 648],
              ],
              '#78fdef09',
            );
          for (let i = 0; i < 12; i++) {
            let x = ((i * 172 + 420 * t) % 1430) - 135,
              y = 132 + rand() * 353 + sin(a + i) * 22;
            c.save();
            c.translate(x, y);
            c.scale(0.46 + rand() * 0.9, 0.5 + rand() * 0.67);
            polygon(
              [
                [-90, 0],
                [-146, -45 + 12 * cos(a * 3)],
                [-146, 40 + 12 * cos(a * 3)],
              ],
              '#df9550',
            );
            c.fillStyle = i % 3 ? '#ffbd53' : '#a1efcb';
            c.beginPath();
            c.ellipse(0, 0, 96, 43, 0, 0, tau);
            c.fill();
            circle(54, -7, 9, '#06243c');
            c.restore();
          }
          text('BELOW THE SURFACE', 68, 565, 41);
          text('THE REEF    /    CHAPTER 02', 70, 606, 20, '#9ef6ce');
        }
        c.drawImage(grain, 0, 0);
        return canvas.toDataURL('image/jpeg', 0.88).split(',')[1];
      }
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
  for (let i = Number(process.env.FIRST_STUDY || 0); i < 12; i++) {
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
