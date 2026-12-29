import React, { useState, useRef, useEffect } from 'react';
import {
  Play,
  Pause,
  Undo2,
  Redo2,
  StepBack,
  StepForward,
  Maximize,
  Scan,
  Columns2,
  Film,
  Type,
  Subtitles,
  Layers,
  Download,
  Volume2,
  History,
  Sparkles,
  Plus,
  Save,
} from 'lucide-react';
import { api as studio } from '../api';
import {
  Edit,
  Track,
  Cue,
  Layer,
  TextStyle,
  Version,
  active,
  api,
  initial,
  lengthOf,
  media,
  poster,
  locate,
  clock,
  clamp,
  layer,
  presets,
  span,
} from './model';
import { Timeline } from './Timeline';
import type { VideoItem, JobItem } from '../types';
import './editor.css';

const tracks: [Track, string, typeof Film][] = [
  ['video', 'Media', Film],
  ['captions', 'Captions', Subtitles],
  ['title', 'Text', Type],
  ['overlay', 'B-roll', Layers],
];
const keys = ['video', 'overlay', 'title', 'captions'] as const;
function adjust(ev: React.PointerEvent, onDrag: (x: number, y: number) => void, done = () => {}) {
  ev.preventDefault();
  ev.stopPropagation();
  const target = ev.currentTarget;
  target.setPointerCapture(ev.pointerId);
  const move = (e: Event) => {
    const p = e as PointerEvent;
    onDrag(p.clientX - ev.clientX, p.clientY - ev.clientY);
  };
  function end() {
    target.removeEventListener('pointermove', move);
    target.removeEventListener('lostpointercapture', end);
    done();
  }
  target.addEventListener('pointermove', move);
  target.addEventListener('lostpointercapture', end);
}
function control(
  name: string,
  value: number,
  a: number,
  b: number,
  step: number,
  change: (n: number) => void,
) {
  return (
    <label key={name} className="ed-range">
      {name}
      <input
        type="range"
        aria-label={name}
        value={value}
        min={a}
        max={b}
        step={step}
        onChange={(ev) => change(+ev.target.value)}
      />
      <samp>{+value.toFixed(2)}</samp>
    </label>
  );
}
type Props = {
  source: VideoItem;
  videos: VideoItem[];
  jobs: JobItem[];
  pick: (s: VideoItem) => void;
  refresh: () => void;
};
export function Editor({ source, videos, jobs, pick, refresh }: Props) {
  const [e, set] = useState(() => initial(source)),
    [saved, remember] = useState<Edit>(),
    [history, versions] = useState<Version[]>([]),
    [past, back] = useState<Edit[]>([]),
    [future, forward] = useState<Edit[]>([]);
  const [track, select] = useState<Track>('video'),
    [lastSelection, choose] = useState(0),
    [time, tick] = useState(0),
    [playing, play] = useState(false),
    [guide, show] = useState(false),
    [compare, before] = useState(false);
  const [assetWidth, width] = useState(230),
    [height, resize] = useState(288),
    [zoom, scale] = useState(1),
    [query, search] = useState(''),
    [detail, load] = useState<any>(),
    [pending, busy] = useState(false),
    [problem, warn] = useState(''),
    [ready, init] = useState(false),
    [panel, open] = useState(''),
    [customStyle, custom] = useState<TextStyle>(),
    [job, rendering] = useState('');
  const ref = useRef<HTMLVideoElement>(null),
    extra = useRef<HTMLVideoElement>(null),
    canvas = useRef<HTMLDivElement>(null),
    stage = useRef<HTMLDivElement>(null);
  const [bounds, size] = useState([640, 360]),
    [moving, dragging] = useState(false);
  const total = lengthOf(e),
    at = locate(e, time),
    current = e.cues.findIndex((c) => active(c, time)),
    cursor = current >= 0 ? current : Math.min(lastSelection, e.cues.length - 1),
    cue = e.cues[cursor],
    l = e[track],
    text = track === 'title' ? e.graphic : track === 'captions' ? cue : null,
    secondary = videos.find((s) => s.id === e.overlay?.source);
  const base = history[0]?.revision || 0,
    dirty = !!saved && e !== saved,
    render = jobs.find((j) => j.id === job);
  const ratio = e.ratio === '16:9' ? 16 / 9 : e.ratio === '1:1' ? 1 : 9 / 16;
  const W = Math.min(bounds[0], bounds[1] * ratio) * zoom,
    H = W / ratio,
    k = W / (ratio > 1 ? 1920 : 1080);
  const progress = time / total;
  const validText = (v: string) => !!v.trim() && !/[{}\\\x00-\x1f]/.test(v);
  function push() {
    back((a) => [...a.slice(-49), e]);
    forward([]);
  }
  function update(patch: Partial<Edit>) {
    push();
    set({ ...e, ...patch });
    warn('');
  }
  function change(patch: object) {
    if (!l || l.locked) return;
    update({ [track]: { ...l, ...patch } });
  }
  function editCue(v: Partial<Cue>) {
    if (l?.locked || !text) return;
    if (track === 'title') update({ graphic: { ...text, ...v } });
    else update({ cues: e.cues.map((c, i) => (i === cursor ? { ...c, ...v } : c)) });
  }
  function undo() {
    if (!past.length) return;
    forward((a) => [e, ...a]);
    set(past[past.length - 1]);
    back(past.slice(0, -1));
  }
  function redo() {
    if (!future.length) return;
    back([...past, e]);
    set(future[0]);
    forward(future.slice(1));
  }
  function seek(ms: number) {
    const t = clamp(Math.round(ms), 0, total);
    if (ref.current) ref.current.currentTime = locate(e, t).ms / 1000;
    tick(t);
  }
  function playback() {
    const v = ref.current;
    if (!v) return;
    if (v.paused) {
      if (time >= total - 10) seek(0);
      v.play().catch((err) => {
        if (err.name !== 'AbortError') warn('Video cannot play. Check the source format.');
      });
    } else v.pause();
  }
  function jump(s: Track) {
    select(s);
    open('');
    if (s === 'captions' && current !== -1) choose(current);
    if (innerWidth < 1000) open(s === 'video' || (s === 'overlay' && !e.overlay) ? 'assets' : 'inspector');
  }
  useEffect(() => {
    if (panel === 'inspector' && innerWidth < 1000)
      stage.current?.closest('.ed-center')?.scrollIntoView({ block: 'start', behavior: 'instant' });
  }, [panel, track]);
  useEffect(() => {
    let live = true;
    api<{ edit: Edit | null; history: Version[] }>(source.id)
      .then((result) => {
        if (!live) return;
        const d = result.edit || initial(source);
        set(d);
        remember(d);
        versions(result.history);
        init(true);
      })
      .catch((err) => {
        if (live) warn(err.message);
      });
    studio
      .getVideoDetail(source.id)
      .then((v) => {
        if (live) load(v);
      })
      .catch(() => {
        if (live) warn('Source analysis unavailable.');
      });
    try {
      const p = localStorage.getItem('clipper-lettering');
      if (p) custom(JSON.parse(p));
    } catch {}
    return () => {
      live = false;
    };
  }, [source.id]);
  useEffect(() => {
    if (!stage.current) return;
    const ro = new ResizeObserver(([entry]) =>
      size([Math.max(100, entry.contentRect.width - 30), Math.max(100, entry.contentRect.height - 30)]),
    );
    ro.observe(stage.current);
    return () => ro.disconnect();
  }, [ready]);
  useEffect(() => {
    if (!ref.current) return;
    ref.current.volume = e.gain;
    ref.current.muted = e.mute;
    seek(Math.min(total, time));
  }, [ready, e.segments, e.gain, e.mute]);
  useEffect(() => {
    const v = ref.current;
    if (!v || !playing) return;
    let id = 0,
      idx = at.index,
      offset = at.offset;
    function frame() {
      if (!v) return;
      const cut = e.segments[idx];
      if (v.currentTime * 1000 >= cut.end - 1 || v.ended) {
        if (idx + 1 >= e.segments.length) {
          v.pause();
          play(false);
          tick(total);
          return;
        }
        offset += span(cut);
        idx++;
        v.currentTime = e.segments[idx].start / 1000;
        if (v.ended || v.paused) v.play().catch(() => play(false));
      }
      tick(clamp(Math.round(offset + v.currentTime * 1000 - e.segments[idx].start), 0, total));
      id = requestAnimationFrame(frame);
    }
    id = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(id);
  }, [playing, e.segments, at.index]);
  const inset = e.overlay;
  useEffect(() => {
    const v = extra.current;
    if (!v || !inset) return;
    const t = (time - inset.start) / 1000;
    if (!active(inset, time) || !inset.visible) {
      v.pause();
      return;
    }
    if (Math.abs(v.currentTime - t) > (playing ? 0.09 : 0.002)) v.currentTime = t;
    if (playing && v.paused) v.play().catch(() => {});
    else if (!playing) v.pause();
  }, [time, playing, inset]);
  useEffect(() => {
    if (!dirty) return;
    const protect = (ev: BeforeUnloadEvent) => {
      ev.preventDefault();
      ev.returnValue = '';
    };
    window.addEventListener('beforeunload', protect);
    return () => window.removeEventListener('beforeunload', protect);
  }, [dirty]);
  useEffect(() => {
    if (!job) return;
    if (render?.status === 'completed') {
      api<{ history: Version[] }>(source.id)
        .then((r) => versions(r.history))
        .catch((err) => warn(err.message));
      rendering('');
    }
    if (render?.status === 'failed' || render?.status === 'cancelled') {
      warn('Export stopped. Check the jobs panel.');
      rendering('');
    }
  }, [render?.status, job]);
  useEffect(() => {
    const listen = (ev: KeyboardEvent) => {
      if (
        (ev.target as HTMLElement).closest(
          'input,textarea,select,[contenteditable],dialog,[role=separator]',
        ) ||
        !ready
      )
        return;
      if ((ev.ctrlKey || ev.metaKey) && ev.key === 'z') {
        ev.preventDefault();
        ev.shiftKey ? redo() : undo();
      }
      if (ev.code === 'Space' && !(ev.target as HTMLElement).closest('button')) {
        ev.preventDefault();
        playback();
      }
      if (ev.key === 'Escape') open('');
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') {
        ev.preventDefault();
        seek(time + ((ev.key === 'ArrowRight' ? 1 : -1) * 1000) / (source.fps || 30));
      }
    };
    document.addEventListener('keydown', listen);
    return () => document.removeEventListener('keydown', listen);
  });
  async function save(exporting = false) {
    if (pending) return;
    busy(true);
    warn('');
    try {
      const { revision } = await api<{ revision: number }>(source.id, '?base=' + base, e);
      remember(e);
      const r = await api<{ history: Version[] }>(source.id);
      if (r.history[0]?.revision !== revision)
        throw Error('A newer edit exists. Reload before saving again.');
      versions(r.history);
      if (exporting) {
        const result = await api<{ job?: string; status: string }>(
          source.id,
          '/' + revision + '/render',
          undefined,
          true,
        );
        rendering(result.job || '');
        refresh();
      }
    } catch (err) {
      warn((err as Error).message);
    } finally {
      busy(false);
    }
  }
  async function restore(rev: number) {
    try {
      const v = await api<{ edit: Edit }>(source.id, '?revision=' + rev);
      update(v.edit);
      choose(0);
      select('video');
      open('');
    } catch (err) {
      warn((err as Error).message);
    }
  }
  function position(kind: Track, layer: Layer): React.CSSProperties {
    const p = layer.finish || layer,
      src = compare && kind === 'video';
    return {
      left: (src ? 50 : layer.x + (p.x - layer.x) * progress) + '%',
      top: (src ? 50 : layer.y + (p.y - layer.y) * progress) + '%',
      opacity: src ? 1 : layer.opacity,
      visibility: src || (layer.visible && !compare) ? 'visible' : 'hidden',
      transform:
        'translate(-50%,-50%) rotate(' +
        (src ? 0 : layer.angle) +
        'deg) scale(' +
        (src ? 1 : layer.scale) +
        ')',
      touchAction: 'none',
    };
  }
  function framing(layer: Edit['video']): React.CSSProperties {
    if (compare || !layer.fill) return {};
    return {
      objectFit: 'cover',
      objectPosition: (layer.anchor?.x ?? 50) + '% ' + (layer.anchor?.y ?? 50) + '%',
    };
  }
  const footage = track === 'video' ? e.video : track === 'overlay' ? e.overlay : null;
  const anchor = footage?.anchor ?? { x: 50, y: 50 };
  function drag(ev: React.PointerEvent, kind: Track, action = 'move') {
    const value = e[kind];
    if (!value || value.locked || compare) return;
    select(kind);
    dragging(true);
    let started = false;
    adjust(
      ev,
      (x, y) => {
        if (!started) {
          push();
          started = true;
        }
        const coord = (n: number) => (Math.abs(n - 50) < 1 ? 50 : +clamp(n, 0, 100).toFixed(2));
        const patch =
          action === 'rotate'
            ? { angle: Math.round(clamp(value.angle + x, -180, 180)) }
            : action === 'scale'
              ? { scale: +clamp(value.scale + (x / W) * 2, 0.1, 3).toFixed(2) }
              : { x: coord(value.x + (x / W) * 100), y: coord(value.y + (y / H) * 100) };
        set({ ...e, [kind]: { ...value, ...patch } });
      },
      () => dragging(false),
    );
  }
  function handles(kind: Track) {
    return track === kind && !compare && !e[kind]?.locked ? (
      <>
        <i
          className="rotate-handle"
          title="Drag to rotate"
          onPointerDown={(ev) => drag(ev, kind, 'rotate')}
        />
        <i className="scale-handle" title="Drag to resize" onPointerDown={(ev) => drag(ev, kind, 'scale')} />
      </>
    ) : null;
  }
  function lettering(kind: 'title' | 'captions', cue?: Cue | null) {
    if (!cue || !active(cue, time)) return null;
    const style = e[kind],
      t = clamp((time - cue.start) / 150, 0, 1);
    return (
      <div
        className={'ed-words ' + (track === kind ? 'selected' : '')}
        style={{
          ...position(kind, style),
          fontFamily: style.font,
          fontSize: style.size * k * (style.animation === 'pop' ? 0.75 + 0.25 * t : 1),
          color: style.color,
          opacity: style.opacity * (style.animation === 'fade' ? t : 1),
        }}
        onDoubleClick={() => {
          ref.current?.pause();
          select(kind);
          if (kind === 'captions') choose(current);
          open('inline');
        }}
        onPointerDown={(ev) => {
          if (kind === 'captions') choose(current);
          drag(ev, kind);
        }}
      >
        {panel === 'inline' && track === kind && !style.locked ? (
          <input
            autoFocus
            aria-label="Edit canvas text"
            value={cue.text}
            onPointerDown={(ev) => ev.stopPropagation()}
            maxLength={240}
            onChange={(ev) => editCue({ text: ev.target.value })}
            onBlur={() => open('')}
            onKeyDown={(ev) => {
              if (ev.key === 'Enter' || ev.key === 'Escape') open('');
            }}
          />
        ) : (
          cue.text
        )}
        {handles(kind)}
      </div>
    );
  }
  function add() {
    if (track === 'title') {
      update({ graphic: { start: 0, end: Math.min(3000, total), text: 'New title' } });
      seek(0);
      return;
    }
    const start = clamp(time, 0, total - 80),
      end = Math.min(total, start + 2200, e.cues.find((c) => c.start > start)?.start ?? total);
    if (end - start < 80 || e.cues.some((c) => active(c, start)))
      return warn('Move the playhead into a gap to add a caption.');
    const next = { start, end, text: 'New caption' };
    const cues = [...e.cues, next].sort((a, b) => a.start - b.start);
    update({ cues });
    choose(cues.indexOf(next));
    seek(start);
  }
  const split = () => {
    if (!cue) return;
    const words = cue.text.trim().split(/\s+/);
    const at = clamp(Math.round((words.length * (time - cue.start)) / span(cue)), 1, words.length - 1);
    const cues = e.cues.slice();
    cues.splice(
      cursor,
      1,
      { ...cue, end: time, text: words.slice(0, at).join(' ') },
      { ...cue, start: time, text: words.slice(at).join(' ') },
    );
    update({ cues });
    choose(cursor + 1);
  };
  const merge = () => {
    const a = e.cues.slice(),
      b = a[cursor + 1];
    a.splice(cursor, 2, { start: cue.start, end: b.end, text: cue.text + ' ' + b.text });
    update({ cues: a });
  };
  const setWindow = (start: number, end: number) => {
    if ([e.video, e.title, e.overlay, e.captions].some((v) => v?.locked))
      return warn('Unlock tracks before replacing the source range.');
    if (
      (dirty || e.cues.length || e.overlay || e.graphic) &&
      !confirm('Replace this edit with the selected source range? You can undo.')
    )
      return;
    const cues: Cue[] = (
      detail?.transcript?.engine_used === 'audio-energy-fallback' ? [] : detail?.transcript?.segments || []
    )
      .map((s: any) => ({
        start: Math.max(0, Math.round(s.start * 1000) - start),
        end: Math.min(end - start, Math.round(s.end * 1000) - start),
        text: s.text.trim(),
      }))
      .filter((c: Cue) => span(c) >= 80 && validText(c.text));
    update({ ...initial(source), segments: [{ start, end }], cues });
    choose(0);
    tick(0);
  };
  const style = track === 'captions' || track === 'title' ? e[track] : null;
  if (!ready) return <p role="status">{problem || 'Loading project…'}</p>;
  return (
    <div
      className="edit-space"
      data-unsaved={dirty}
      style={{ '--rail': assetWidth + 'px', '--roll': height + 'px' } as React.CSSProperties}
    >
      <div className="ed-top">
        <strong title={source.title}>{source.title}</strong>
        <small>{dirty ? 'Unsaved' : base ? 'Version ' + base : 'Original'}</small>
        <button aria-label="Undo" onClick={undo} disabled={!past.length}>
          <Undo2 />
        </button>
        <button aria-label="Redo" disabled={!future.length} onClick={redo}>
          <Redo2 />
        </button>
        <button onClick={() => open(panel === 'history' ? '' : 'history')}>
          <History />
          Versions
        </button>
        <button onClick={() => save()} disabled={pending}>
          <Save />
          Save
        </button>
        {history[0]?.ready && !dirty ? (
          <a className="v-primary" href={'/api/edit/' + source.id + '/' + base + '/export'}>
            <Download />
            MP4
          </a>
        ) : (
          <button className="v-primary" disabled={!!job || pending} onClick={() => save(true)}>
            <Download />
            {job ? 'Rendering ' + Math.round(render?.progress || 0) + '%' : 'Export'}
          </button>
        )}
      </div>
      {problem && (
        <button role="alert" className="ed-warning" onClick={() => warn('')}>
          {problem} ×
        </button>
      )}
      <div className="ed-body">
        <section className={'ed-assets ' + (panel === 'assets' || panel === 'history' ? 'reveal' : '')}>
          <div className="ed-tabs">
            {tracks.map(([id, name, Icon]) => (
              <button
                aria-pressed={id === track}
                key={id}
                onClick={() => {
                  jump(id);
                  open(innerWidth < 1000 ? 'assets' : '');
                }}
              >
                <Icon />
                {name}
              </button>
            ))}
          </div>
          <div className="ed-pad">
            {panel === 'history' ? (
              <>
                <h3>Restore as draft</h3>
                {!base && <p>Save an edit to start its history.</p>}
                {history.map((r) => (
                  <div key={r.revision}>
                    <button onClick={() => restore(r.revision)}>
                      v{r.revision} · {new Date(r.created).toLocaleString()}
                    </button>
                    {!!r.ready && (
                      <a href={'/api/edit/' + source.id + '/' + r.revision + '/export'}>Download MP4</a>
                    )}
                  </div>
                ))}
              </>
            ) : track === 'video' || track === 'overlay' ? (
              <>
                <h3>{track === 'video' ? 'Source media' : 'Insert at playhead'}</h3>
                {videos.map((v) => (
                  <button
                    key={v.id}
                    className="ed-file"
                    aria-pressed={(track === 'video' ? source.id : inset?.source) === v.id}
                    disabled={track === 'overlay' && inset?.locked}
                    onClick={() => {
                      if (track === 'video') {
                        if (source.id !== v.id && (!dirty || confirm('Leave unsaved edits?'))) pick(v);
                      } else {
                        const start = Math.min(time, total - 80);
                        update({
                          overlay: {
                            ...layer,
                            x: 73,
                            y: 30,
                            scale: 0.4,
                            source: v.id,
                            start,
                            end: Math.min(total, start + Math.round(v.duration_seconds * 1000)),
                          },
                        });
                        open('');
                      }
                    }}
                  >
                    <img src={poster(v)} loading="lazy" alt="" />
                    <span>
                      {v.title}
                      <small>{clock(v.duration_seconds * 1000)}</small>
                    </span>
                  </button>
                ))}
                <h3>
                  <Sparkles /> AI suggestions
                </h3>
                {!detail?.highlights?.length && <p>Run source analysis to see suggested moments.</p>}
                {detail?.highlights
                  ?.filter((h: any) => !h.hard_rejected)
                  .map((h: any) => (
                    <button
                      key={h.id}
                      onClick={() =>
                        setWindow(
                          Math.round(h.start_time * 1000),
                          Math.round(Math.min(h.end_time, h.start_time + 120) * 1000),
                        )
                      }
                    >
                      {h.suggested_title || h.transcript}
                    </button>
                  ))}
              </>
            ) : (
              <>
                <h3>{track === 'title' ? 'Graphic title' : 'Transcript'}</h3>
                {track === 'captions' && (
                  <>
                    <input
                      placeholder="Search captions"
                      value={query}
                      onChange={(ev) => search(ev.target.value)}
                    />
                    {e.cues.map(
                      (c, i) =>
                        c.text.toLowerCase().includes(query.toLowerCase()) && (
                          <button
                            className="ed-phrase"
                            aria-pressed={i === cursor}
                            key={i}
                            onClick={() => {
                              choose(i);
                              seek(c.start);
                              if (innerWidth < 1000) open('inspector');
                            }}
                          >
                            <samp>{clock(c.start)}</samp>
                            {c.text.split(/\s+/).map((w, j, words) => (
                              <span
                                key={j}
                                className={
                                  i === current &&
                                  Math.floor(((time - c.start) * words.length) / span(c)) === j
                                    ? 'hot'
                                    : ''
                                }
                              >
                                {w}{' '}
                              </span>
                            ))}
                          </button>
                        ),
                    )}
                    {!!e.cues.length && <small>Word emphasis follows estimated cue timing.</small>}
                  </>
                )}
                <button disabled={l?.locked || (track === 'title' && !!e.graphic)} onClick={add}>
                  <Plus />
                  Add {track === 'title' ? 'title' : 'caption'}
                </button>
                <h3>Style presets</h3>
                {Object.entries(presets).map(([name, p]) => (
                  <button
                    key={name}
                    className="ed-preset"
                    disabled={l?.locked}
                    style={{ fontFamily: p.font, color: p.color }}
                    onClick={() => change(p)}
                  >
                    {name === 'Hindi' ? 'हिन्दी' : name}
                  </button>
                ))}
              </>
            )}
          </div>
        </section>
        <div
          className="ed-width"
          role="separator"
          aria-label="Media width"
          tabIndex={0}
          aria-orientation="vertical"
          aria-valuemin={174}
          aria-valuemax={360}
          aria-valuenow={assetWidth}
          onKeyDown={(ev) => {
            if (['ArrowLeft', 'ArrowRight'].includes(ev.key)) {
              ev.preventDefault();
              width(clamp(assetWidth + (ev.key === 'ArrowRight' ? 12 : -12), 174, 360));
            }
          }}
          onPointerDown={(ev) => adjust(ev, (dx) => width(clamp(assetWidth + dx, 174, 360)))}
        />
        <section className="ed-center">
          <div className="ed-tools">
            <select
              aria-label="Composition size"
              value={e.ratio}
              onChange={(ev) => update({ ratio: ev.target.value as Edit['ratio'] })}
            >
              {['16:9', '9:16', '1:1'].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
            <select aria-label="Canvas zoom" value={zoom} onChange={(ev) => scale(+ev.target.value)}>
              {[0.5, 0.75, 1, 1.5, 2].map((v) => (
                <option key={v} value={v}>
                  {v === 1 ? 'Fit' : v * 100 + '%'}
                </option>
              ))}
            </select>
            <button aria-label="Safe area" aria-pressed={guide} onClick={() => show(!guide)}>
              <Scan />
            </button>
            <button aria-label="Compare original" aria-pressed={compare} onClick={() => before(!compare)}>
              <Columns2 />
            </button>
            <button
              aria-label="Full screen"
              onClick={() =>
                document.fullscreenElement
                  ? document.exitFullscreen()
                  : canvas.current?.parentElement?.parentElement?.requestFullscreen()
              }
            >
              <Maximize />
            </button>
          </div>
          <div className="ed-stage" ref={stage}>
            <div
              ref={canvas}
              className={'ed-canvas ' + (guide ? 'guides ' : '') + (moving ? 'align' : '')}
              style={{ width: W, height: H }}
            >
              <div
                className={'ed-plane ' + (track === 'video' ? 'selected' : '')}
                style={position('video', e.video)}
                onPointerDown={(ev) => drag(ev, 'video')}
              >
                <video
                  ref={ref}
                  src={media(source)}
                  poster={poster(source, e.segments[0].start)}
                  playsInline
                  preload="auto"
                  style={{ ...framing(e.video), filter: 'saturate(' + (compare ? 1 : e.saturation) + ')' }}
                  onPlay={() => play(true)}
                  onPause={(ev) => {
                    if (!ev.currentTarget.ended) play(false);
                  }}
                  onLoadedMetadata={() => seek(time)}
                  onError={() => warn('Preview unavailable. Check the original codec.')}
                />
                {handles('video')}
              </div>
              {inset && secondary && (
                <div
                  className={'ed-plane ' + (track === 'overlay' ? 'selected' : '')}
                  style={{ ...position('overlay', inset), display: active(inset, time) ? 'block' : 'none' }}
                  onPointerDown={(ev) => drag(ev, 'overlay')}
                >
                  <video
                    muted
                    playsInline
                    ref={extra}
                    style={framing(inset)}
                    src={media(secondary)}
                    onLoadedMetadata={(ev) =>
                      (ev.currentTarget.currentTime = Math.max(0, (time - inset.start) / 1000))
                    }
                  />
                  {handles('overlay')}
                </div>
              )}
              {lettering('title', e.graphic)}
              {lettering('captions', e.cues[current])}
            </div>
          </div>
          <div className="ed-transport">
            <button aria-label="Previous step" onClick={() => seek(time - 1000 / (source.fps || 30))}>
              <StepBack />
            </button>
            <button className="ed-play" aria-label="Play or pause cut" onClick={playback}>
              {playing ? <Pause /> : <Play />}
            </button>
            <button aria-label="Next step" onClick={() => seek(time + 1000 / (source.fps || 30))}>
              <StepForward />
            </button>
            <samp>
              {clock(time)} / {clock(total)}
            </samp>
          </div>
        </section>
        <section className={'ed-inspector ed-pad ' + (panel === 'inspector' ? 'reveal' : '')} key={track}>
          <h3>{tracks.find((t) => t[0] === track)?.[1]} properties</h3>
          {style && (
            <>
              {text ? (
                <>
                  <input
                    aria-label="Selected text"
                    onFocus={() => ref.current?.pause()}
                    disabled={l?.locked}
                    value={text.text}
                    maxLength={240}
                    onChange={(ev) => editCue({ text: ev.target.value })}
                  />
                  <div className="ed-controls">
                    {track === 'captions' && (
                      <>
                        <button
                          disabled={
                            l?.locked ||
                            !cue ||
                            time - cue.start < 80 ||
                            cue.end - time < 80 ||
                            !cue.text.trim().includes(' ')
                          }
                          onClick={split}
                        >
                          Split cue
                        </button>
                        <button disabled={l?.locked || !e.cues[cursor + 1]} onClick={merge}>
                          Merge next cue
                        </button>
                      </>
                    )}
                    <button
                      disabled={l?.locked}
                      onClick={() =>
                        track === 'title'
                          ? update({ graphic: null })
                          : update({ cues: e.cues.filter((_, i) => i !== cursor) })
                      }
                    >
                      Remove
                    </button>
                  </div>
                </>
              ) : (
                <button disabled={l?.locked} onClick={add}>
                  Add at playhead
                </button>
              )}
              <select
                aria-label="Font"
                value={style.font}
                disabled={l?.locked}
                onChange={(ev) => change({ font: ev.target.value })}
              >
                {['Arial', 'Georgia', 'Nirmala UI'].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
              {control('Size', style.size, 20, 140, 1, (n) => change({ size: n }))}
              <div className="ed-tools">
                {['#ffffff', '#ffdd51', '#aaffed', '#cdadff', '#ff8991'].map((color) => (
                  <button
                    key={color}
                    style={{ background: color }}
                    aria-label={'Use ' + color}
                    onClick={() => change({ color })}
                  />
                ))}
                <input
                  type="color"
                  aria-label="Text color"
                  value={style.color}
                  onChange={(ev) => change({ color: ev.target.value })}
                />
              </div>
              <select
                aria-label="Entrance"
                value={style.animation}
                onChange={(ev) => change({ animation: ev.target.value })}
              >
                <option value="none">No animation</option>
                <option value="fade">Fade in</option>
                <option value="pop">Pop in</option>
              </select>
              <button
                onClick={() => {
                  localStorage.setItem('clipper-lettering', JSON.stringify(style));
                  custom(style);
                }}
              >
                Save my style
              </button>
              {customStyle && (
                <button onClick={() => change({ ...customStyle, locked: false })}>Use my style</button>
              )}
            </>
          )}
          {track === 'overlay' && inset && (
            <button disabled={l?.locked} onClick={() => update({ overlay: null })}>
              Remove B-roll
            </button>
          )}
          {l ? (
            <>
              <h3>Transform {l.locked ? '· Locked' : ''}</h3>
              <fieldset disabled={l.locked}>
                {footage && (
                  <>
                    <button aria-pressed={!!footage.fill} onClick={() => change({ fill: !footage.fill })}>
                      Crop to fill
                    </button>
                    {footage.fill && (
                      <>
                        {control('Crop X', anchor.x, 0, 100, 1, (x) => change({ anchor: { ...anchor, x } }))}
                        {control('Crop Y', anchor.y, 0, 100, 1, (y) => change({ anchor: { ...anchor, y } }))}
                      </>
                    )}
                  </>
                )}
                {control('X', l.x, 0, 100, 0.1, (x) => change({ x }))}
                {control('Y', l.y, 0, 100, 0.1, (y) => change({ y }))}
                {control('Scale', l.scale, 0.1, 3, 0.01, (scale) => change({ scale }))}
                {control('Angle', l.angle, -180, 180, 1, (angle) => change({ angle }))}
                {control('Opacity', l.opacity, 0, 1, 0.01, (opacity) => change({ opacity }))}
                <button
                  aria-pressed={!!l.finish}
                  onClick={() => change({ finish: l.finish ? null : { x: l.x, y: l.y } })}
                >
                  ◇ End keyframe
                </button>
                {l.finish && (
                  <>
                    {control('End X', l.finish.x, 0, 100, 0.1, (x) => change({ finish: { ...l.finish, x } }))}
                    {control('End Y', l.finish.y, 0, 100, 0.1, (y) => change({ finish: { ...l.finish, y } }))}
                  </>
                )}
              </fieldset>
            </>
          ) : (
            <p>Choose a source from the media rail.</p>
          )}
          {track === 'video' && (
            <>
              <h3>Color and sound</h3>
              {control('Chroma', e.saturation, 0, 2, 0.05, (saturation) => {
                if (!l?.locked) update({ saturation });
              })}
              {control('Volume', e.gain, 0, 1, 0.01, (gain) => update({ gain }))}
              <details>
                <summary>Source range</summary>
                <form
                  onSubmit={(ev) => {
                    ev.preventDefault();
                    const f = new FormData(ev.currentTarget);
                    const a = Math.round(Number(f.get('start')) * 1000),
                      b = Math.round(Number(f.get('end')) * 1000);
                    if (b - a < 80 || b - a > 120000) return warn('Choose 0.08 to 120 seconds.');
                    setWindow(a, b);
                  }}
                >
                  {['start', 'end'].map((name, i) => (
                    <label key={name}>
                      {name} (s)
                      <input
                        name={name}
                        required
                        type="number"
                        step=".001"
                        min={0}
                        max={source.duration_seconds}
                        defaultValue={
                          i ? e.segments[e.segments.length - 1].end / 1000 : e.segments[0].start / 1000
                        }
                      />
                    </label>
                  ))}
                  <button>Load range and transcript</button>
                </form>
              </details>
            </>
          )}
        </section>
      </div>
      <div
        className="ed-height"
        role="separator"
        aria-label="Timeline height"
        tabIndex={0}
        aria-valuemin={190}
        aria-valuemax={Math.max(260, innerHeight - 490, height)}
        aria-valuenow={height}
        onKeyDown={(ev) => {
          if (['ArrowUp', 'ArrowDown'].includes(ev.key)) {
            ev.preventDefault();
            resize(clamp(height + (ev.key === 'ArrowUp' ? 12 : -12), 190, Math.max(260, innerHeight - 490)));
          }
        }}
        onPointerDown={(ev) =>
          adjust(ev, (_, dy) => resize(clamp(height - dy, 190, Math.max(260, innerHeight - 490))))
        }
      />
      <Timeline
        {...{ source, time, total, seek, update, track, select: jump, choose }}
        edit={e}
        selected={cursor}
      />
      <div className="ed-mobile">
        <button onClick={() => open('assets')}>Assets</button>
        {tracks.map(([id, label]) => (
          <button key={id} aria-pressed={track === id} onClick={() => jump(id)}>
            {label}
          </button>
        ))}
        <button onClick={() => open('inspector')}>Edit</button>
      </div>
      {panel && panel !== 'inline' && (
        <button className="ed-close" onClick={() => open('')}>
          Done
        </button>
      )}
    </div>
  );
}
