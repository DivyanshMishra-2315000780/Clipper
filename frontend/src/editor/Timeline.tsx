import { useState, useEffect, useRef } from 'react';
import { Eye, EyeOff, Lock, Unlock, Volume2, VolumeX, Magnet, Scissors, Trash2 } from 'lucide-react';
import {
  Edit,
  Track,
  Interval,
  clock,
  poster,
  segments,
  locate,
  span,
  clamp,
  media,
  active,
  ripple,
} from './model';
import type { VideoItem } from '../types';

export function Timeline({
  edit: e,
  time,
  total,
  source,
  seek,
  update,
  select,
  track,
  selected,
  choose,
}: {
  edit: Edit;
  time: number;
  total: number;
  source: VideoItem;
  seek: (ms: number) => void;
  update: (patch: Partial<Edit>) => void;
  select: (s: Track) => void;
  track: Track;
  selected: number;
  choose: (v: number) => void;
}) {
  const [zoom, scale] = useState(1),
    [snap, toggle] = useState(true),
    [peaks, draw] = useState<number[]>([]),
    [message, warn] = useState('Reading audio');
  const [drag, setDrag] = useState<{
    kind: Track;
    index: number;
    move: 'start' | 'end' | 'slide';
    x: number;
    range: Interval;
    current: Interval;
  }>();
  const line = useRef<HTMLDivElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const pos = locate(e, time);
  const cuts = segments(e);
  const protect = e.video.locked || e.captions.locked || e.title.locked || e.overlay?.locked;
  const percent = (t: number) => (t * 100) / total + '%';
  const blocks = (r: Interval) => ({ left: percent(r.start), width: percent(span(r)) });
  useEffect(() => {
    let closed = false;
    const ctrl = new AbortController();
    async function read() {
      let ctx: AudioContext | undefined;
      try {
        if (source.file_size_bytes > 32000000 || source.duration_seconds > 180)
          throw Error('Waveform limited to 32 MB / 180 s');
        const res = await fetch(media(source), { signal: ctrl.signal });
        if (!res.ok || Number(res.headers.get('content-length')) > 32000000) throw Error('Audio unavailable');
        ctx = new AudioContext({ sampleRate: 12000 });
        const a = await ctx.decodeAudioData(await res.arrayBuffer());
        if (closed) return;
        const data = a.getChannelData(0),
          size = Math.max(1, Math.floor(data.length / 1500));
        const array = Array.from({ length: 1500 }, (_, i) => {
          let top = 0;
          for (let j = i * size; j < (i + 1) * size && j < data.length; j++)
            top = Math.max(top, Math.abs(data[j]));
          return top;
        });
        const peak = Math.max(0.001, ...array);
        draw(array.map((v) => v / peak));
        warn(peak > 0.001 ? '' : 'Silent source');
      } catch (err) {
        if (!closed)
          warn(
            err instanceof Error && err.message.startsWith('Waveform') ? err.message : 'No audio waveform',
          );
      } finally {
        await ctx?.close();
      }
    }
    read();
    return () => {
      closed = true;
      ctrl.abort();
    };
  }, [source.id]);
  useEffect(() => {
    const box = scroll.current;
    if (!box || !line.current || drag) return;
    const x = (line.current.offsetWidth * time) / total;
    if (x - box.scrollLeft > box.clientWidth - 2 || x < box.scrollLeft)
      box.scrollLeft = Math.max(0, x - box.clientWidth * 0.25);
  }, [time, zoom]);
  function setLayer(k: Track, patch: object) {
    if (e[k]) update({ [k]: { ...e[k], ...patch } });
  }
  function split() {
    const s = e.segments[pos.index];
    const parts = e.segments.slice();
    parts.splice(pos.index, 1, { start: s.start, end: pos.ms }, { start: pos.ms, end: s.end });
    update({ segments: parts });
  }
  function remove() {
    const a = e.segments.slice();
    a.splice(pos.index, 1);
    update(ripple(e, pos.offset, pos.offset + span(pos), a));
    seek(Math.max(0, pos.offset - 1));
  }
  const row = (k: Track, label: string) => (
    <div key={k} className="row-name">
      <button onClick={() => select(k)} aria-pressed={track === k}>
        {label}
        {e[k]?.finish && <span title="Position changes across this cut"> ◇</span>}
      </button>
      {e[k] && (
        <>
          <button
            aria-label={'Toggle ' + label}
            aria-pressed={e[k]!.visible}
            onClick={() => setLayer(k, { visible: !e[k]!.visible })}
          >
            {e[k]!.visible ? <Eye /> : <EyeOff />}
          </button>
          <button
            aria-label={'Lock ' + label}
            aria-pressed={e[k]!.locked}
            onClick={() => setLayer(k, { locked: !e[k]!.locked })}
          >
            {e[k]!.locked ? <Lock /> : <Unlock />}
          </button>
        </>
      )}
    </div>
  );
  function block(kind: Track, index: number, r: Interval, label: string) {
    const b = drag?.kind === kind && drag.index === index ? drag.current : r;
    return (
      <button
        key={kind + index}
        style={blocks(b)}
        className="segment"
        aria-pressed={track === kind && (kind !== 'captions' || selected === index)}
        onClick={() => {
          select(kind);
          if (kind === 'captions') choose(index);
          seek(b.start);
        }}
        onPointerDown={(ev) => {
          if (e[kind]?.locked) return;
          const box = ev.currentTarget.getBoundingClientRect();
          ev.currentTarget.setPointerCapture(ev.pointerId);
          setDrag({
            kind,
            index,
            range: r,
            current: r,
            x: ev.clientX,
            move: ev.clientX - box.x < 8 ? 'start' : box.right - ev.clientX < 8 ? 'end' : 'slide',
          });
        }}
        onPointerMove={(ev) => {
          if (!drag || drag.kind !== kind || drag.index !== index) return;
          const min = kind === 'captions' && index ? e.cues[index - 1].end : 0,
            max = kind === 'captions' ? (e.cues[index + 1]?.start ?? total) : total;
          const original = drag.range,
            delta = ((ev.clientX - drag.x) * total) / line.current!.clientWidth;
          const round = (t: number) =>
            Math.round(
              snap
                ? ([0, time, total, ...cuts.map((c) => c.offset)].find(
                    (v) => Math.abs(v - t) < (total * 7) / line.current!.clientWidth,
                  ) ?? t)
                : t,
            );
          let { start, end } = original;
          if (drag.move === 'slide') {
            start = clamp(round(start + delta), min, max - span(original));
            end = start + span(original);
          } else if (drag.move === 'start') start = clamp(round(start + delta), min, end - 80);
          else end = clamp(round(end + delta), start + 80, max);
          setDrag({ ...drag, current: { start, end } });
        }}
        onPointerCancel={() => setDrag(undefined)}
        onPointerUp={() => {
          if (!drag) return;
          const { start, end } = drag.current;
          setDrag(undefined);
          if (start === r.start && end === r.end) return;
          if (kind === 'captions')
            update({ cues: e.cues.map((c, i) => (i === index ? { ...c, start, end } : c)) });
          if (kind === 'title' && e.graphic) update({ graphic: { ...e.graphic, start, end } });
          if (kind === 'overlay') setLayer(kind, { start, end });
        }}
      >
        {label}
      </button>
    );
  }
  const protectedTrim = protect || pos.ms - pos.start < 80 || pos.end - pos.ms < 80;
  function trim(from: boolean) {
    const a = e.segments.slice(),
      s = a[pos.index];
    a[pos.index] = from ? { ...s, start: pos.ms } : { ...s, end: pos.ms };
    update(ripple(e, from ? pos.offset : time, from ? time : pos.offset + span(s), a));
    seek(from ? pos.offset : time - 1);
  }
  return (
    <div className="ed-timeline">
      <div className="ed-controls">
        <strong>Timeline</strong>
        <button
          disabled={e.video.locked || pos.ms - pos.start < 80 || pos.end - pos.ms < 80 || cuts.length >= 24}
          onClick={split}
        >
          <Scissors />
          Split video
        </button>
        <button disabled={protectedTrim} onClick={() => trim(true)}>
          Trim left
        </button>
        <button disabled={protectedTrim} onClick={() => trim(false)}>
          Trim right
        </button>
        <button
          aria-label="Ripple delete shot"
          title="Ripple delete shot"
          disabled={!!protect || cuts.length < 2}
          onClick={remove}
        >
          <Trash2 />
        </button>
        <button aria-label="Snapping" aria-pressed={snap} onClick={() => toggle(!snap)}>
          <Magnet />
          Snap
        </button>
        <label>
          Zoom
          <input
            aria-label="Timeline zoom"
            type="range"
            min="1"
            max="8"
            step=".25"
            value={zoom}
            onChange={(v) => scale(+v.target.value)}
          />
        </label>
      </div>
      <div className="ed-grid">
        <div className="ed-row-labels">
          <samp>{clock(time)}</samp>
          {row('video', 'Video')}
          {row('overlay', 'B-roll')}
          {row('title', 'Text')}
          {row('captions', 'Captions')}
          <div className="row-name">
            <span>Audio</span>
            <button aria-label="Mute audio" aria-pressed={e.mute} onClick={() => update({ mute: !e.mute })}>
              {e.mute ? <VolumeX /> : <Volume2 />}
            </button>
          </div>
        </div>
        <div className="ed-lanes" ref={scroll}>
          <div ref={line} className="ed-lines" style={{ width: zoom * 100 + '%' }}>
            <div className="ruler">
              {Array.from({ length: Math.floor(zoom * 7) }, (_, i) => (
                <span key={i}>{((i * total) / Math.floor(zoom * 7) / 1000).toFixed(1)}s</span>
              ))}
            </div>
            <input
              type="range"
              aria-label="Seek cut"
              className="ed-seek"
              value={time}
              min={0}
              max={total}
              step={1}
              onChange={(ev) => seek(+ev.target.value)}
            />
            <div className="ed-track film">
              {cuts.map((s, i) => (
                <button
                  key={i}
                  aria-pressed={pos.index === i}
                  onClick={() => {
                    select('video');
                    seek(s.offset);
                  }}
                  style={blocks({ start: s.offset, end: s.offset + span(s) })}
                >
                  {Array.from({ length: Math.max(1, Math.ceil((12 * span(s)) / total)) }, (_, n) => (
                    <img alt="" loading="lazy" key={n} src={poster(source, s.start + (n * total) / 12)} />
                  ))}
                  <strong>{i + 1}</strong>
                </button>
              ))}
            </div>
            <div className="ed-track overlay">
              {e.overlay ? (
                block('overlay', 0, e.overlay, 'B-roll')
              ) : (
                <button onClick={() => select('overlay')}>＋ Add a second video</button>
              )}
            </div>
            <div className="ed-track titles">
              {e.graphic ? (
                block('title', 0, e.graphic, e.graphic.text)
              ) : (
                <button onClick={() => select('title')}>＋ Add title</button>
              )}
            </div>
            <div className="ed-track subtitles">
              {e.cues.length ? (
                e.cues.map((c, i) => block('captions', i, c, c.text))
              ) : (
                <button onClick={() => select('captions')}>＋ Add captions</button>
              )}
            </div>
            <div className="ed-track sound" style={{ opacity: e.mute ? 0.45 : 1 }}>
              {message ||
                Array.from({ length: 350 }, (_, i) => (
                  <i
                    key={i}
                    style={{
                      height:
                        Math.max(
                          3,
                          Math.min(
                            100,
                            180 *
                              e.gain *
                              (peaks[
                                Math.floor((locate(e, (total * i) / 350).ms * 1.5) / source.duration_seconds)
                              ] || 0),
                          ),
                        ) + '%',
                    }}
                  />
                ))}
            </div>
            <div className="playline" style={{ left: percent(time) }} />
          </div>
        </div>
      </div>
    </div>
  );
}
