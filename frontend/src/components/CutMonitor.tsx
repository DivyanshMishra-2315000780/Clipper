import { useEffect, useRef, useState } from 'react';
import { Pause, Play, Scan, SkipBack, SkipForward, AudioLines } from 'lucide-react';
import type { ClipItem, SubtitleCue } from '../types';

export function CutMonitor({
  src,
  cues = [],
  shots = [],
  fps,
  update,
}: {
  src: string;
  cues?: SubtitleCue[];
  shots?: ClipItem['shot_plan'];
  fps?: number;
  update?: (cues: SubtitleCue[]) => void;
}) {
  const player = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0),
    [length, duration] = useState(0),
    [run, playing] = useState(false);
  const [guides, toggle] = useState(false),
    [zoom, scale] = useState(1),
    [peaks, draw] = useState<number[]>([]),
    [message, warn] = useState('');
  const [past, undo] = useState<SubtitleCue[][]>([]),
    [future, redo] = useState<SubtitleCue[][]>([]);
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = player.current!;
    const io = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) el.pause();
    });
    io.observe(el);
    let frame = 0;
    function tick() {
      setTime(el.currentTime);
      frame = requestAnimationFrame(tick);
    }
    if (run) tick();
    return () => {
      io.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [run]);
  function jump(t: number) {
    if (length) {
      player.current!.currentTime = Math.min(length, Math.max(0, t));
      setTime(player.current!.currentTime);
    }
  }
  async function wave() {
    const el = player.current!;
    warn('Reading audio...');
    let context: AudioContext | undefined;
    try {
      const result = await fetch(src);
      const size = Number(result.headers.get('content-length'));
      if (!result.ok || !size || size > 32000000 || length > 180) {
        await result.body?.cancel();
        throw Error();
      }
      context = new AudioContext({ sampleRate: 16000 });
      const audio = await context.decodeAudioData(await result.arrayBuffer());
      if (el !== player.current) return;
      const data = audio.getChannelData(0);
      draw(
        Array.from({ length: 420 }, (_, i) => {
          let max = 0;
          for (let j = Math.floor((i * data.length) / 420); j < ((i + 1) * data.length) / 420; j++)
            max = Math.max(max, Math.abs(data[j]));
          return max;
        }),
      );
      warn('');
    } catch {
      warn('No decodable audio, or preview exceeds 32 MB / 180 seconds.');
    } finally {
      await context?.close();
    }
  }
  const cue = cues.findIndex((c) => c.start <= time && c.end > time);
  function change(split: boolean) {
    if (!update || cue < 0) return;
    const out = cues.slice(),
      current = out[cue];
    if (split) {
      const words = current.text.trim().split(/\s+/);
      const n = Math.max(
        1,
        Math.min(
          words.length - 1,
          Math.round((words.length * (time - current.start)) / (current.end - current.start)),
        ),
      );
      out.splice(
        cue,
        1,
        { ...current, end: time, text: words.slice(0, n).join(' ') },
        { ...current, start: time, text: words.slice(n).join(' ') },
      );
    } else
      out.splice(cue, 2, { ...current, end: out[cue + 1].end, text: current.text + ' ' + out[cue + 1].text });
    undo([...past.slice(-19), cues]);
    redo([]);
    update(out.map((v, i) => ({ ...v, id: i + 1 })));
  }
  const span = (a: number, b: number) => ({
    left: (a / length) * 100 + '%',
    width: ((b - a) / length) * 100 + '%',
  });
  return (
    <div className="cut-monitor">
      <div className={'screen' + (guides ? ' guides' : '')}>
        <video
          playsInline
          ref={player}
          src={src}
          preload="metadata"
          onLoadedMetadata={(e) => duration(e.currentTarget.duration)}
          onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
          onPlay={() => playing(true)}
          onPause={() => playing(false)}
          onError={() => warn('Preview unavailable. Check render status.')}
          controls
        />
      </div>
      <div className="cut-tools">
        <button aria-label="Previous step" onClick={() => jump(time - 1 / (fps || 30))}>
          <SkipBack />
        </button>
        <button
          aria-label="Play or pause cut"
          onClick={() =>
            run ? player.current!.pause() : player.current!.play().catch(() => warn('Playback unavailable'))
          }
        >
          {run ? <Pause /> : <Play />}
        </button>
        <button aria-label="Next step" onClick={() => jump(time + 1 / (fps || 30))}>
          <SkipForward />
        </button>
        <samp>
          {time.toFixed(2)} / {length.toFixed(2)} s
        </samp>
        <button aria-label="Safe area" aria-pressed={guides} onClick={() => toggle(!guides)}>
          <Scan />
        </button>
        <button title="Read waveform" aria-label="Read waveform" onClick={wave}>
          <AudioLines />
        </button>
        <label>
          Zoom <input type="range" value={zoom} min="1" max="6" onChange={(e) => scale(+e.target.value)} />
        </label>
      </div>
      <div className="cut-scroll" ref={panel}>
        <div className="tracks" style={{ width: zoom * 100 + '%' }}>
          <input
            type="range"
            aria-label="Seek cut"
            min={0}
            max={length}
            step={0.001}
            value={time}
            onChange={(e) => jump(+e.target.value)}
          />
          {length > 0 && (
            <>
              <div className="track">
                {shots.length ? (
                  shots.map((s, i) => (
                    <button key={i} style={span(s.clip_start, s.clip_end)} onClick={() => jump(s.clip_start)}>
                      Shot {i + 1}
                    </button>
                  ))
                ) : (
                  <button style={span(0, length)} onClick={() => jump(0)}>
                    Video
                  </button>
                )}
              </div>
              {!!cues.length && (
                <div className="track subtitles">
                  {cues.map((s, i) => (
                    <button
                      key={i}
                      aria-pressed={cue === i}
                      style={span(s.start, s.end)}
                      onClick={() => jump(s.start)}
                    >
                      {s.text}
                    </button>
                  ))}
                </div>
              )}
              {!!peaks.length && (
                <div className="wave">
                  {peaks.map((p, i) => (
                    <i key={i} style={{ height: p * 100 + '%' }} />
                  ))}
                </div>
              )}
              <b style={{ left: (time / length) * 100 + '%' }} />
            </>
          )}
        </div>
      </div>
      <small>
        {fps ? fps + ' fps' : 'Step 1/30 s'} ·{' '}
        {update ? 'Saved render / draft cue track' : 'Local preview only'}
      </small>
      {update && (
        <div className="cut-tools">
          <button
            disabled={
              cue < 0 ||
              time - cues[cue].start < 0.12 ||
              cues[cue].end - time < 0.12 ||
              !cues[cue].text.trim().includes(' ')
            }
            onClick={() => change(true)}
          >
            Split cue
          </button>
          <button disabled={cue < 0 || !cues[cue + 1]} onClick={() => change(false)}>
            Merge next cue
          </button>
          <button
            disabled={!past.length}
            onClick={() => {
              redo([...future, cues]);
              update(past[past.length - 1]);
              undo(past.slice(0, -1));
            }}
          >
            Undo cue edit
          </button>
          <button
            disabled={!future.length}
            onClick={() => {
              undo([...past, cues]);
              update(future[future.length - 1]);
              redo(future.slice(0, -1));
            }}
          >
            Redo
          </button>
        </div>
      )}
      {message && <p role="status">{message}</p>}
    </div>
  );
}

export function LocalPreview() {
  const [file, choose] = useState<File>(),
    [url, set] = useState('');
  useEffect(() => {
    if (file) {
      const value = URL.createObjectURL(file);
      set(value);
      return () => URL.revokeObjectURL(value);
    }
  }, [file]);
  return (
    <section className="local-preview">
      <div>
        <h2>Preview a source</h2>
        <p>Inspect framing and playback before importing. This preview stays in the browser.</p>
        <input
          type="file"
          accept="video/*"
          aria-label="Preview local video"
          onChange={(e) => choose(e.target.files?.[0])}
        />
      </div>
      {file && url ? (
        <CutMonitor key={url} src={url} />
      ) : (
        <div className="preview-empty">
          <Scan />
          <span>No source loaded</span>
          <div />
        </div>
      )}
    </section>
  );
}
