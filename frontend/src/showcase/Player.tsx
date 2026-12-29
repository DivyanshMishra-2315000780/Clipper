import { useEffect, useRef, useState } from 'react';
import { Maximize, Pause, Play, Scissors, Scan, RotateCcw, Captions } from 'lucide-react';
import { films } from './media';

export function useVisible(ref: React.RefObject<HTMLElement>) {
  const [visible, set] = useState(false);
  useEffect(() => {
    const element = ref.current!;
    let inView = false;
    const change = () => set(inView && !document.hidden);
    const io = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      change();
    });
    io.observe(element);
    document.addEventListener('visibilitychange', change);
    return () => {
      io.disconnect();
      document.removeEventListener('visibilitychange', change);
    };
  }, [ref]);
  return visible;
}
export function Player({ compare = false, quiet = false }: { compare?: boolean; quiet?: boolean }) {
  const stage = useRef<HTMLDivElement>(null),
    media = useRef<HTMLVideoElement>(null),
    surface = useRef<HTMLCanvasElement>(null);
  const visible = useVisible(stage);
  const [index, select] = useState(0),
    [portrait, crop] = useState(false),
    [divider, wipe] = useState(48);
  const [running, play] = useState(!quiet && !compare),
    [clock, seek] = useState(0),
    [tracking, track] = useState(true);
  const [caption, write] = useState('Chase the light'),
    [grade, gradeOn] = useState(true),
    [cc, captions] = useState(compare);
  const [generation, restore] = useState(0);
  const [wide, resize] = useState(innerWidth >= 900);
  const film = films[index];
  const [phase, advance] = useState(0);
  useEffect(() => {
    const node = stage.current;
    if (!node || compare || quiet || !visible) {
      advance(0);
      return;
    }
    let pending = 0;
    const update = () => {
      if (pending) return;
      pending = requestAnimationFrame(() => {
        pending = 0;
        const parent = node.parentElement!;
        const pos = parent.getBoundingClientRect();
        const distance = Math.max(1, pos.height - node.offsetHeight);
        const progress = Math.min(1, Math.max(0, (innerHeight * 0.19 - pos.top) / distance));
        advance(Math.round(progress * 100));
      });
    };
    update();
    window.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', update);
    return () => {
      cancelAnimationFrame(pending);
      window.removeEventListener('scroll', update);
      window.removeEventListener('resize', update);
    };
  }, [visible, compare, quiet]);
  useEffect(() => {
    if (compare || quiet || !visible || !wide || !running || navigator.hardwareConcurrency < 4) return;
    const tile = document.createElement('canvas');
    tile.width = 4;
    tile.height = 2;
    const pen = tile.getContext('2d', { willReadFrequently: true });
    if (!pen) return;
    const sample = () => {
      const v = media.current;
      if (!v || v.readyState < 2 || v.paused) return;
      pen.drawImage(v, 0, 0, 4, 2);
      const data = pen.getImageData(0, 0, 4, 2).data;
      for (const i of [0, 3]) {
        const [r, g, b] = data.slice(i * 4, i * 4 + 3);
        stage.current?.style.setProperty(
          i ? '--right-light' : '--left-light',
          'rgba(' + [r, g, b, 0.42].join(',') + ')',
        );
      }
    };
    const timer = setInterval(sample, 500);
    return () => clearInterval(timer);
  }, [compare, quiet, visible, wide, running, index]);
  const lifted = phase >= 52 && phase < 70 && !portrait;
  const finished = phase >= 70;
  const [split, fan] = useState(false),
    [fallback, software] = useState(false);

  useEffect(() => {
    const change = () => resize(innerWidth >= 900);
    window.addEventListener('resize', change);
    return () => window.removeEventListener('resize', change);
  }, []);

  useEffect(() => {
    const el = media.current!;
    if (visible && running)
      el.play().catch((e) => {
        if (e.name !== 'AbortError') play(false);
      });
    else el.pause();
  }, [visible, running, index]);
  useEffect(() => {
    if (quiet) {
      play(false);
      fan(false);
    }
  }, [quiet]);
  useEffect(() => {
    const canvas = surface.current,
      video = media.current!;
    if (
      !canvas ||
      !visible ||
      quiet ||
      portrait ||
      !wide ||
      (!split && !lifted && navigator.hardwareConcurrency < 6) ||
      !('requestVideoFrameCallback' in video)
    )
      return;
    let closed = false,
      dispose: (() => void) | undefined;
    const renew = () => restore((n) => n + 1);
    canvas.addEventListener('webglcontextrestored', renew);
    import('./plane')
      .then((mod) => {
        if (!closed) {
          dispose = mod.mount(canvas, video, split);
          software(!dispose);
        }
      })
      .catch(() => {
        canvas.hidden = true;
        software(true);
      });
    return () => {
      closed = true;
      dispose?.();
      canvas.removeEventListener('webglcontextrestored', renew);
    };
  }, [visible, quiet, portrait, generation, wide, split, lifted]);
  function switchTo(n: number) {
    select(n);
    fan(false);
    captions(true);
    seek(0);
    if (!compare) crop(true);
  }
  const subject = 50 + Math.sin((clock / 5) * Math.PI * 2) * 8;
  const pos = portrait && tracking ? subject : 50;
  return (
    <div
      className={
        'deck' +
        (compare ? ' compare' : '') +
        (portrait || finished ? ' vertical' : '') +
        (finished ? ' delivering' : '')
      }
      style={
        {
          '--flight': Math.max(0, 1 - Math.abs(phase - 56) / 24),
          '--scan': Math.min(100, phase * 2.05) + '%',
          '--glow': index === 0 ? '#f996432a' : index === 1 ? '#b75eff35' : '#14a6ba30',
        } as React.CSSProperties
      }
      ref={stage}
      onPointerMove={(e) => {
        if (quiet || e.pointerType !== 'mouse') return;
        const box = e.currentTarget.getBoundingClientRect();
        const dx = (2 * (e.clientX - box.left)) / box.width - 1,
          dy = (2 * (e.clientY - box.top)) / box.height - 1;
        e.currentTarget.style.setProperty('--yaw', dx * 5 + 'deg');
        e.currentTarget.style.setProperty('--pitch', dy * -4 + 'deg');
        if (surface.current) {
          surface.current.dataset.x = String(dx);
          surface.current.dataset.y = String(dy);
        }
      }}
      onPointerLeave={(e) => {
        e.currentTarget.style.setProperty('--yaw', '0deg');
        e.currentTarget.style.setProperty('--pitch', '0deg');
      }}
    >
      <div className={'reel' + (split || lifted ? ' spread' : '')}>
        {!compare &&
          [1, 2].map((k) => {
            const num = (index + k) % 3;
            return (
              <button
                key={k}
                className={'side-shot shot' + k}
                onClick={() => switchTo(num)}
                aria-label={'Preview ' + films[num].title}
              >
                <img alt="" src={films[num].poster} />
                <span>0{num + 1} / 9:16</span>
                <b>{films[num].title}</b>
              </button>
            );
          })}
        <div className="monitor">
          <video
            ref={media}
            src={film.video}
            poster={film.poster}
            muted
            playsInline
            loop
            preload={compare ? 'none' : 'metadata'}
            style={{ objectPosition: pos + '% center' }}
            onTimeUpdate={(e) => seek(e.currentTarget.currentTime)}
          />
          {!compare && <canvas data-split={split || lifted} ref={surface} width="960" height="540" hidden />}
          {compare && (
            <div
              className="before"
              style={{ width: divider + '%', backdropFilter: grade ? 'saturate(.25) contrast(.8)' : 'none' }}
            />
          )}
          <div className="monitor-top">
            <span>{compare ? 'Source' : portrait || finished ? '9:16 / CUT' : '16:9 / MASTER'}</span>
            <span>{compare ? 'Edit' : 'DEMO  •  24 FPS'}</span>
          </div>
          {tracking && !split && !lifted && !finished && (
            <div
              className="reticle"
              style={{
                left: (portrait ? 51 : subject + 1) + '%',
                top: 43 + 4 * Math.sin((clock / 5) * Math.PI * 4) + '%',
              }}
            />
          )}
          {!quiet && !compare && !portrait && !split && phase >= 17 && phase < 52 && (
            <div className="story-lines">
              <samp>DEMO SCRIPT / 0{index + 1}</samp>
              {['Into the dusk', 'Chase the light', 'One last turn'].map((line, i) => (
                <button
                  key={line}
                  onClick={() => {
                    media.current!.currentTime = 0.3 + i * 1.65;
                    seek(0.3 + i * 1.65);
                    play(false);
                  }}
                  aria-pressed={Math.floor(clock / 1.67) === i}
                >
                  {line}
                </button>
              ))}
            </div>
          )}
          {(cc || phase >= 76) && (
            <div className="subline" style={{ opacity: compare && divider > 85 ? 0 : 1 }}>
              <strong key={index}>
                {compare
                  ? caption
                  : phase >= 76
                    ? ['Into the dusk', 'Chase the light', 'One last turn'][
                        Math.min(2, Math.floor(clock / 1.67))
                      ]
                        .split(' ')
                        .map((w, i) => (
                          <span
                            key={i}
                            className={i === Math.floor(((clock % 1.67) * 3) / 1.67) ? 'lit' : ''}
                          >
                            {w}{' '}
                          </span>
                        ))
                    : film.title}
              </strong>
            </div>
          )}
          {compare ? (
            <input
              aria-label="Compare source and edit"
              className="wipe"
              type="range"
              value={divider}
              onChange={(e) => wipe(+e.target.value)}
            />
          ) : (
            <button
              className="play-overlay"
              aria-label={running ? 'Pause film' : 'Play film'}
              onClick={() => play(!running)}
            >
              {!running && <Play fill="white" />}
            </button>
          )}
        </div>
      </div>
      <div className="transport">
        <button
          title={running ? 'Pause preview' : 'Play preview'}
          aria-label={running ? 'Pause preview' : 'Play preview'}
          onClick={() => play(!running)}
        >
          {running ? <Pause /> : <Play />}
        </button>
        <samp>00:0{clock.toFixed(2)}</samp>
        <div className="filmstrip" style={{ backgroundImage: 'url(' + film.poster + ')' }}>
          <input
            type="range"
            aria-label="Playhead"
            min="0"
            max="4.99"
            step=".01"
            value={clock}
            onChange={(e) => {
              media.current!.currentTime = +e.target.value;
              seek(+e.target.value);
            }}
          />
        </div>
        {!compare && wide && !quiet && !portrait && (
          <button
            className="cut-button"
            title="Separate frames in depth"
            aria-pressed={split}
            onClick={() => fan(!split)}
          >
            {fallback ? 'Frames' : '3D'}
          </button>
        )}
        <button
          title="Track aircraft"
          aria-label="Track aircraft"
          aria-pressed={tracking}
          onClick={() => track(!tracking)}
        >
          <Scan />
        </button>
        <button
          title="Show captions"
          aria-label="Show captions"
          aria-pressed={cc}
          onClick={() => captions(!cc)}
        >
          <Captions />
        </button>
        <button
          className="cut-button"
          onClick={() => {
            crop(!portrait);
            fan(false);
            captions(true);
          }}
        >
          {portrait ? <RotateCcw /> : <Scissors />}
          {portrait ? '16:9' : '9:16'}
        </button>
      </div>
      {!compare && !quiet && (
        <div className="route-story" data-done={phase >= 92} data-picks={phase >= 36} data-air={lifted}>
          <div className="story-trims" aria-label="Explore the three cuts">
            {['Source', 'Focus', 'Output'].map((label, i) => (
              <button key={label} onClick={() => switchTo(i)} aria-label={'Open ' + label + ' cut'}>
                <img src={films[i].poster} alt="" />
                <samp>
                  0{i + 1} / {label}
                </samp>
              </button>
            ))}
          </div>
          <div className="route-wave" style={{ opacity: Math.min(1, phase / 15) }}>
            {Array.from({ length: 96 }, (_, i) => (
              <i
                key={i}
                style={{ height: 10 + 80 * Math.abs(Math.sin(i * 0.31) * Math.cos(i * 2.5)) + '%' }}
              />
            ))}
            <b />
            <b />
            <b />
          </div>
          <div className="route-outputs">
            {['A', 'B', 'C'].map((name, i) => (
              <span key={name}>
                <img src={films[i].poster} alt="" />
                Channel {name}
              </span>
            ))}
          </div>
          <samp>
            {phase < 12
              ? 'Scroll to explore'
              : phase < 36
                ? '01 / Scan · illustrative waveform'
                : phase < 52
                  ? '02 / Select three moments'
                  : phase < 70
                    ? '03 / Separate the cuts'
                    : phase < 76
                      ? '04 / Reframe'
                      : phase < 84
                        ? '05 / Caption'
                        : phase < 92
                          ? '06 / Restyle'
                          : '07 / Independent queues · demo'}
          </samp>
        </div>
      )}
      {compare && (
        <div className="caption-edit">
          <label>
            Caption
            <input
              maxLength={36}
              value={caption}
              onChange={(e) => {
                write(e.target.value);
                captions(true);
              }}
            />
          </label>
          <label>
            <input type="checkbox" checked={grade} onChange={(e) => gradeOn(e.target.checked)} /> Color grade
          </label>
        </div>
      )}
    </div>
  );
}
