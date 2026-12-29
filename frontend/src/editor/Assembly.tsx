import React, { useState, useRef, useEffect } from 'react';
import {
  Film,
  Music,
  Type,
  Shapes,
  Plus,
  Undo2,
  Redo2,
  Scissors,
  ArrowUp,
  ArrowDown,
  Lock,
  Unlock,
  Eye,
  EyeOff,
  VolumeX,
  Volume2,
  Copy,
  Trash2,
  Play,
  Download,
  Diamond,
  Save,
} from 'lucide-react';
import { VideoItem, JobItem } from '../types';
import { clock, poster, clamp, media } from './model';
import VersionReview from './VersionReview';
import './assembly.css';
type Kind = 'video' | 'audio' | 'text' | 'graphic';
type Word = { text: string; start: number; end: number; color?: string; origin?: string };
type Key = { at: number; value: number; ease: string; curve: number[] };
type Part = {
  id: string;
  source?: string;
  start: number;
  length: number;
  offset: number;
  speed: number;
  values: Record<string, number>;
  keys: Record<string, Key[]>;
  words: Word[];
  text: string;
  group: string;
  transition: string;
  fadeIn: number;
  fadeOut: number;
  [key: string]: any;
};
type Row = { kind: Kind; id: string; name: string; clips: Part[]; [key: string]: any };
type Doc = {
  version: 2;
  tracks: Row[];
  fps: number;
  ratio: string;
  normalize: boolean;
  limit: boolean;
  saturation: number;
};
const uid = () => crypto.randomUUID();
const empty = (source?: VideoItem): Part => ({
  id: uid(),
  start: 0,
  offset: 0,
  length: source ? Math.min(60000, Math.floor(source.duration_seconds * 1000)) : 2500,
  source: source?.id,
  speed: 1,
  values: {},
  keys: {},
  words: [],
  text: '',
  group: '',
  transition: 'cut',
  fadeIn: 0,
  fadeOut: 0,
});
const row = (kind: Kind, name: string, c: Part): Row => ({
  kind,
  name,
  id: uid(),
  volume: 1,
  visible: true,
  saturation: 1,
  clips: [c],
});
const init = (v: VideoItem): Doc => ({
  version: 2,
  ratio: v.width < v.height ? '9:16' : '16:9',
  fps: 24,
  tracks: [row('video', v.title.slice(0, 64), empty(v))],
  normalize: false,
  limit: true,
  saturation: 1,
});
const limits: Record<string, number[]> = {
  x: [-100, 200, 50],
  y: [-100, 200, 50],
  scale: [0.05, 5, 1],
  angle: [-360, 360, 0],
  opacity: [0, 1, 1],
  cropX: [0, 100, 50],
  cropY: [0, 100, 50],
  blur: [0, 24, 0],
  saturation: [0, 2, 1],
  gain: [0, 3, 1],
};
const icons = { video: Film, text: Type, audio: Music, graphic: Shapes };
const movements = {
  cut: 'Hard cut',
  dissolve: 'Cross dissolve',
  black: 'From black',
  white: 'From white',
  left: 'Slide left',
  right: 'Slide right',
  zoom: 'Smooth zoom',
  reveal: 'Mask reveal',
  blur: 'Defocus',
  whip: 'Whip pan',
};
function Wave({ src, c, begin, end }: { src: string; c: Part; begin: number; end: number }) {
  const visible = Math.min(c.length, end - begin) * c.speed;
  const width = [10000, 60000, 300000, 600000, 1200000].find((ms) => visible <= 6 * ms) ?? 1200000;
  const count = Math.ceil((c.length * c.speed) / width);
  const left = clamp(Math.floor(((begin - c.start) * c.speed) / width), 0, count - 1);
  const right = clamp(Math.ceil(((end - c.start) * c.speed) / width), left, count);
  return (
    <>
      {Array.from({ length: right - left }, (_, i) => (
        <Tile key={width + '-' + (left + i)} src={src} c={c} t={(left + i) * width} width={width} />
      ))}
    </>
  );
}
function Tile({ src, c, t, width }: { src: string; c: Part; t: number; width: number }) {
  const [data, set] = useState<number[]>([]);
  const span = Math.max(50, Math.min(width, Math.ceil(c.length * c.speed) - t));
  useEffect(() => {
    const abort = new AbortController();
    fetch('/api/assembly/' + src + '/peaks?start=' + (c.offset + t) + '&length=' + span + '&bins=260', {
      signal: abort.signal,
    })
      .then((r) => (r.ok ? r.json() : []))
      .then(set)
      .catch(() => {});
    return () => abort.abort();
  }, [src, c.offset, c.length, c.speed, t]);
  return data.length ? (
    <svg
      style={{
        left: (t * 100) / (c.length * c.speed) + '%',
        width: (span * 100) / (c.length * c.speed) + '%',
      }}
      viewBox="0 0 260 50"
      preserveAspectRatio="none"
      aria-label="Source waveform"
    >
      <path
        d={data.map((v, i) => 'M' + i + ' ' + (25 - v * 22) + 'v' + v * 44).join(' ')}
        stroke="currentColor"
      />
    </svg>
  ) : null;
}
export default function Assembly({
  source,
  videos,
  jobs,
  refresh,
}: {
  source: VideoItem;
  videos: VideoItem[];
  jobs: JobItem[];
  refresh: () => void;
}) {
  const url = '/api/assembly/' + source.id;
  const [doc, set] = useState(() => init(source)),
    [saved, remember] = useState<Doc>(),
    [past, back] = useState<Doc[]>([]),
    [future, ahead] = useState<Doc[]>([]),
    [history, revisions] = useState<any[]>([]),
    [at, tick] = useState(0),
    [selected, select] = useState(''),
    [message, notify] = useState(''),
    [pending, busy] = useState(false),
    [job, wait] = useState(''),
    [qc, report] = useState<any>(),
    [image, show] = useState(''),
    [proof, watch] = useState(false),
    [zoom, magnify] = useState(1),
    [snap, magnet] = useState(true),
    [ripple, close] = useState(false),
    [prop, pick] = useState('x'),
    [plans, direct] = useState<any[]>([]),
    [rail, side] = useState(innerWidth <= 880 ? 'Monitor' : 'Sources'),
    [sound, audition] = useState(false),
    [ready, load] = useState(false);
  const film = useRef<HTMLVideoElement>(null),
    scrub = useRef<HTMLAudioElement>(null);
  const clips = doc.tracks.flatMap((r) => r.clips),
    c = clips.find((p) => p.id === selected) || clips[0],
    tr = doc.tracks.find((t) => t.clips.includes(c))!,
    idx = doc.tracks.indexOf(tr);
  const duration = Math.max(...clips.map((p) => p.start + p.length)),
    base = history[0]?.revision || 0,
    dirty = !!saved && saved !== doc,
    playable = !!history[0]?.ready && !dirty;
  const percentage = (t: number) => (100 * t) / duration + '%',
    seconds = (ms: number) => Number((ms / 1000).toFixed(3));
  const jobState = jobs.find((j) => j.id === job);
  const modes =
    tr.kind === 'audio'
      ? ['gain']
      : Object.keys(limits).filter(
          (k) => tr.kind === 'video' || !['gain', 'cropX', 'cropY', 'saturation'].includes(k),
        );
  const attr = modes.includes(prop) ? prop : modes[0],
    [lo, hi, def] = limits[attr],
    keys = c.keys[attr] || [],
    local = clamp(at - c.start, 0, c.length);
  const [keyValue, input] = useState(def);
  const [match, suggest] = useState<{ clip: Part; offset: number; tested: number }>();
  async function compareFrames() {
    try {
      const v = await call('/match?part=' + c.id, doc);
      suggest({ ...v, clip: c });
    } catch (e) {
      notify((e as Error).message);
    }
  }
  useEffect(
    () => input(keys.find((k) => k.at === local)?.value ?? c.values[attr] ?? def),
    [attr, at, c.id, doc],
  );
  async function call(suffix = '', body?: object) {
    const res = await fetch(
      url + suffix,
      body
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : {},
    );
    const value = await res.json();
    if (!res.ok)
      throw Error(
        typeof value.detail === 'string'
          ? value.detail
          : value.detail?.[0]?.msg || 'Check this edit and try again.',
      );
    return value;
  }
  function loaded(data: any) {
    revisions(data.history);
    report(data.qc);
  }
  useEffect(() => {
    let live = true;
    call()
      .then((data) => {
        if (!live) return;
        const work = data.edit || init(source);
        set(work);
        remember(work);
        loaded(data);
        load(true);
      })
      .catch((e) => notify(e.message));
    call('/plans')
      .then((data) => {
        if (live) direct(data);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [url]);
  useEffect(() => {
    if (!dirty) return;
    function guard(e: BeforeUnloadEvent) {
      e.preventDefault();
      e.returnValue = '';
    }
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [dirty]);
  useEffect(() => {
    if (!ready || proof) return;
    const ctrl = new AbortController();
    let uri = '';
    show('');
    const timer = setTimeout(async () => {
      try {
        const response = await fetch(url + '/still?ms=' + Math.round(at), {
          signal: ctrl.signal,
          method: 'POST',
          body: JSON.stringify(doc),
          headers: { 'Content-Type': 'application/json' },
        });
        if (!response.ok) {
          const d = (await response.json()).detail;
          throw Error(typeof d === 'string' ? d : d?.[0]?.msg || 'Frame unavailable');
        }
        const blob = await response.blob();
        if (!ctrl.signal.aborted) {
          uri = URL.createObjectURL(blob);
          show(uri);
        }
      } catch (e) {
        if (!ctrl.signal.aborted) {
          notify((e as Error).message);
          show('');
        }
      }
    }, 145);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
      if (uri) URL.revokeObjectURL(uri);
    };
  }, [doc, at, ready, proof]);
  useEffect(() => {
    if (!job) return;
    const timer = setInterval(async () => {
      try {
        const data = await call();
        if (data.history[0]?.ready) {
          loaded(data);
          wait('');
          notify('MP4 checked and ready');
        } else if (['failed', 'cancelled'].includes(jobState?.status || '')) {
          wait('');
          notify('Render stopped. Review background jobs.');
        }
      } catch (e) {
        notify((e as Error).message);
      }
    }, 1600);
    return () => clearInterval(timer);
  }, [job, jobState?.status]);
  async function save(render = false) {
    if (pending || !ready) return;
    busy(true);
    try {
      const r = await call('?base=' + base, doc);
      const data = await call();
      if (data.history[0].revision !== r.revision) throw Error('Reload to review a concurrent edit.');
      loaded(data);
      remember(doc);
      notify('Version ' + r.revision + ' saved');
      if (render) {
        const result = await call('/' + r.revision + '/render', {});
        wait(result.job || '');
        refresh();
      }
    } catch (e) {
      notify((e as Error).message);
    } finally {
      busy(false);
    }
  }
  function apply(d: Doc) {
    if (!d.tracks.some((t) => t.clips.length)) return notify('Keep at least one clip.');
    watch(false);
    back([...past.slice(-39), doc]);
    ahead([]);
    set(d);
    notify('');
    tick((t) =>
      Math.min(t, Math.max(...d.tracks.flatMap((r) => r.clips.map((p) => p.start + p.length))) - 1),
    );
  }
  function alter(p: Partial<Doc>) {
    apply({ ...doc, ...p });
  }
  function track(p: Partial<Row>) {
    alter({ tracks: doc.tracks.map((r) => (r === tr ? { ...r, ...p } : r)) });
  }
  function patch(p: Partial<Part>) {
    if (!tr.locked) track({ clips: tr.clips.map((part) => (part === c ? { ...part, ...p } : part)) });
  }
  function jump(t: number) {
    tick(Math.round(clamp(t, 0, duration - 1)));
    if (proof && film.current) film.current.currentTime = t / 1000;
    if (sound && scrub.current && c.source && t >= c.start && t < c.start + c.length) {
      const a = scrub.current;
      a.currentTime = (c.offset + (t - c.start) * c.speed) / 1000;
      a.play().catch(() => {});
      setTimeout(() => a.pause(), 160);
    }
  }
  function choose(part: Part) {
    select(part.id);
    jump(part.start);
    if (innerWidth <= 880) side('Properties');
  }
  function add(kind: Kind, v?: VideoItem, extra: Partial<Part> = {}) {
    const part = {
      ...empty(v),
      start: at,
      ...(kind === 'text' ? { text: 'Add your words', values: { y: 78 } } : {}),
      ...extra,
    };
    if (kind === 'video' && !extra.length) {
      part.values = { x: 73, y: 28, scale: 0.39 };
      part.length = Math.min(part.length, Math.max(1500, duration - at));
    }
    const layer = row(kind, v?.title.slice(0, 64) || (kind === 'graphic' ? 'Shape' : 'Caption'), part);
    if (kind === 'video') layer.mute = true;
    alter({ tracks: [...doc.tracks, layer] });
    select(part.id);
    if (innerWidth <= 880) side('Properties');
  }
  function move(delta: number) {
    const order = doc.tracks.slice();
    order.splice(idx, 1);
    order.splice(idx + delta, 0, tr);
    alter({ tracks: order });
  }
  function slide(part: Part, start: number) {
    const group = (p: Part) => p === part || Boolean(part.group && p.group === part.group);
    if (doc.tracks.some((r) => r.locked && r.clips.some(group)))
      return notify('Unlock grouped tracks first.');
    const pts = clips.filter((p) => !group(p)).flatMap((p) => [p.start, p.start + p.length]);
    const target = snap
      ? [0, at, ...pts, ...pts.map((p) => p - part.length)].find(
          (t) => Math.abs(t - start) < (duration * 0.008) / zoom,
        )
      : undefined;
    const shift = Math.max(
      -Math.min(...clips.filter(group).map((p) => p.start)),
      Math.round(target ?? start) - part.start,
    );
    alter({
      tracks: doc.tracks.map((r) => ({
        ...r,
        clips: r.clips.map((p) => (group(p) ? { ...p, start: p.start + shift } : p)),
      })),
    });
  }
  function split() {
    if (tr.locked || local < 50 || c.length - local < 50) return;
    if (c.words.length || Object.keys(c.keys).length || c.fadeIn || c.fadeOut)
      return notify('Split plain clips before adding fades, timing or keys.');
    const right = {
      ...c,
      id: uid(),
      start: at,
      length: c.length - local,
      offset: c.offset + Math.round(local * c.speed),
    };
    track({ clips: tr.clips.flatMap((p) => (p === c ? [{ ...p, length: local }, right] : [p])) });
    select(right.id);
  }
  function merge() {
    const next = tr.clips.find((p) => p.start === c.start + c.length);
    if (
      !next ||
      next.source !== c.source ||
      next.speed !== c.speed ||
      (c.source && next.offset !== c.offset + Math.round(c.length * c.speed)) ||
      [c, next].some((p) => p.words.length || Object.keys(p.keys).length || p.fadeIn || p.fadeOut)
    )
      return notify('Choose adjacent plain parts with continuous source time.');
    track({
      clips: tr.clips
        .filter((p) => p !== next)
        .map((p) =>
          p === c
            ? {
                ...p,
                length: c.length + next.length,
                text: c.text === next.text ? c.text : c.text + ' ' + next.text,
              }
            : p,
        ),
    });
  }
  function remove() {
    if (ripple && doc.tracks.some((r) => r.locked && r.clips.some((p) => p.start >= c.start + c.length)))
      return notify('A locked track blocks ripple.');
    alter({
      tracks: doc.tracks
        .map((r) => ({
          ...r,
          clips: r.clips
            .filter((p) => p !== c)
            .map((p) => (ripple && p.start >= c.start + c.length ? { ...p, start: p.start - c.length } : p)),
        }))
        .filter((r) => r.clips.length),
    });
  }
  function changeKeys(arr: Key[]) {
    const next = { ...c.keys };
    if (arr.length) next[attr] = arr.sort((a, b) => a.at - b.at);
    else delete next[attr];
    patch({ keys: next });
  }
  async function restore(path: string) {
    try {
      const v = await call(path);
      apply(v.edit || v);
      select('');
      tick(0);
      side('Properties');
    } catch (e) {
      notify((e as Error).message);
    }
  }
  async function align() {
    try {
      const data = await call('/alignment');
      if (!data.length) return notify('No aligned speech. Analyze the original with a speech model first.');
      const phrases: Part[] = [];
      for (const part of doc.tracks.find(
        (t) => t.kind === 'video' && t.clips.some((p) => p.source === source.id),
      )?.clips || []) {
        if (part.source !== source.id) continue;
        for (const entry of data) {
          const words: Word[] = entry.words.filter(
            (w: Word) =>
              entry.start + w.start >= part.offset &&
              entry.start + w.end <= part.offset + part.length * part.speed,
          );
          if (!words.length) continue;
          const origin = words[0].start,
            start = part.start + Math.round((entry.start + origin - part.offset) / part.speed);
          const mapped = words.map((w) => ({
            ...w,
            start: Math.round((w.start - origin) / part.speed),
            end: Math.round((w.end - origin) / part.speed),
          }));
          if (mapped.some((w) => w.end <= w.start)) continue;
          phrases.push({
            ...empty(),
            start,
            length: Math.max(50, mapped[mapped.length - 1].end),
            text: mapped.map((w) => w.text).join(' '),
            words: mapped,
            values: { y: 78 },
            font: 'Nirmala UI',
          });
        }
      }
      if (!phrases.length || phrases.length > 1200)
        return notify('Choose a shorter source range with aligned speech.');
      const r = row('text', 'Aligned speech', phrases[0]);
      r.clips = phrases;
      alter({ tracks: [...doc.tracks, r] });
      select(phrases[0].id);
      tick(phrases[0].start);
    } catch (e) {
      notify((e as Error).message);
    }
  }
  function number(label: string, value: number, fn: (v: number) => void, min = 0, max = 3600, step = 0.001) {
    return (
      <label>
        {label}
        <input
          aria-label={label}
          type="number"
          min={min}
          max={max}
          step={step}
          key={label + value}
          defaultValue={value}
          onBlur={(ev) => {
            const n = +ev.target.value;
            if (Number.isFinite(n) && n !== value) fn(clamp(n, min, max));
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') e.currentTarget.blur();
          }}
        />
      </label>
    );
  }
  const [fraction, windowAt] = useState(0),
    windowStart = duration * Math.max(0, Math.min(fraction, 1 - 1 / zoom) - 0.1 / zoom),
    windowEnd = windowStart + (1.25 * duration) / zoom;
  if (!ready) return <p role="status">{message || 'Opening assembly…'}</p>;

  const audioSource = videos.find((v) => v.id === c.source);
  function word(i: number, p: Partial<Word>) {
    const words = c.words.map((w, j) => (i === j ? { ...w, ...p, origin: 'manual' } : w));
    patch({ words, text: words.map((w) => w.text).join(' ') });
  }
  const flag = (name: string, on: boolean, fn: () => void, icon?: React.ReactNode) => (
    <button type="button" aria-pressed={!!on} aria-label={name} title={name} onClick={fn}>
      {icon || name}
    </button>
  );
  const option = (label: string, value: string, entries: string[], fn: (s: string) => void) => (
    <label>
      {label}
      <select value={value} onChange={(e) => fn(e.target.value)}>
        {entries.map((s) => (
          <option key={s}>{s}</option>
        ))}
      </select>
    </label>
  );
  const drag = (ev: React.PointerEvent<HTMLButtonElement>, p: Part) => {
    const el = ev.currentTarget,
      x = ev.clientX,
      w = el.parentElement!.clientWidth;
    el.setPointerCapture(ev.pointerId);
    el.onpointermove = (e) => (el.style.transform = 'translateX(' + (e.clientX - x) + 'px)');
    el.onpointerup = (e) => {
      el.onpointermove = null;
      el.style.transform = '';
      if (Math.abs(e.clientX - x) > 3) {
        select(p.id);
        slide(p, p.start + (duration * (e.clientX - x)) / w);
      } else choose(p);
    };
    el.onpointercancel = () => {
      el.onpointermove = null;
      el.style.transform = '';
    };
  };
  return (
    <section className="assembly" data-unsaved={dirty} data-panel={rail}>
      <div className="as-bar">
        <Film />
        <b>{source.title}</b>
        <small>{dirty ? 'Unsaved' : base ? 'Revision ' + base : 'New assembly'}</small>
        <button
          aria-label="Undo"
          disabled={!past.length}
          onClick={() => {
            watch(false);
            tick(0);
            set(past[past.length - 1]);
            ahead([doc, ...future]);
            back(past.slice(0, -1));
          }}
        >
          <Undo2 />
        </button>
        <button
          aria-label="Redo"
          disabled={!future.length}
          onClick={() => {
            watch(false);
            tick(0);
            set(future[0]);
            back([...past, doc]);
            ahead(future.slice(1));
          }}
        >
          <Redo2 />
        </button>
        <button disabled={pending || !!job} onClick={() => save()}>
          <Save />
          Save version
        </button>
        <button className="as-primary" disabled={pending || !!job} onClick={() => save(true)}>
          {job ? 'Rendering…' : 'Render MP4'}
        </button>
      </div>
      <nav>
        {['Sources', 'Monitor', 'Properties'].map((s) => (
          <React.Fragment key={s}>{flag(s, rail === s, () => side(s))}</React.Fragment>
        ))}
      </nav>
      <div className="as-work">
        <div className="as-bin">
          <h3>Source bin</h3>
          <div className="as-tools">
            <button onClick={() => add('text')}>
              <Type />
              Text
            </button>
            <button onClick={() => add('graphic')}>
              <Shapes />
              Shape
            </button>
          </div>
          <button onClick={align}>Add aligned captions</button>
          <button onClick={() => restore('/migration')}>Import timeline</button>
          {history.length > 0 && (
            <details>
              <summary>Version history · {history.length}</summary>
              {history.map((h) => (
                <button key={h.revision} onClick={() => restore('?revision=' + h.revision)}>
                  Restore {h.revision} {h.ready ? '· Rendered' : ''}
                </button>
              ))}
            </details>
          )}
          <details>
            <summary>Editorial plans · {plans.length}</summary>
            {plans.length === 0 && <p>No supported moments yet. Analyze the source to look for evidence.</p>}
            {plans.map((p) => (
              <div key={p.start}>
                <strong>{p.opening}</strong>
                <p>{p.reason}</p>
                {Object.entries(p)
                  .filter(([k]) => !['opening', 'reason', 'start', 'length'].includes(k))
                  .map(([k, v]) => (
                    <p key={k}>
                      <b>{k}</b> {String(v)}
                    </p>
                  ))}
                <button onClick={() => add('video', source, { offset: p.start, length: p.length })}>
                  Insert {clock(p.start)}
                </button>
              </div>
            ))}
          </details>
          {videos.map((v) => (
            <div className="as-source" key={v.id}>
              <img loading="lazy" src={poster(v)} alt="" />
              <div>
                <strong>{v.title}</strong>
                <small>{clock(v.duration_seconds * 1000)}</small>
                <div className="as-tools">
                  <button
                    title="Add video"
                    aria-label={'Add video ' + v.title}
                    onClick={() => add('video', v)}
                  >
                    <Plus />
                    <Film />
                  </button>
                  <button
                    title="Add audio"
                    aria-label={'Add audio ' + v.title}
                    onClick={() => add('audio', v)}
                  >
                    <Plus />
                    <Music />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
        <div className="as-monitor">
          <div className="as-tools">
            {option('Canvas', doc.ratio, ['16:9', '9:16', '1:1'], (ratio) => alter({ ratio }))}
            {option('fps', String(doc.fps), ['24', '25', '30'], (v) => alter({ fps: +v }))}
            {playable && (
              <>
                <button onClick={() => watch(!proof)}>
                  <Play />
                  {proof ? 'Inspect' : 'Play render'}
                </button>
                <a href={url + '/' + base + '/film'} download={'assembly-' + base + '.mp4'}>
                  <Download />
                  MP4
                </a>
                {qc?.source_sha256 && (
                  <a
                    href={url + '/' + base + '/lineage'}
                    download="lineage.json"
                    title="Private source and edit evidence"
                  >
                    <Download /> Review evidence
                  </a>
                )}
              </>
            )}
            <VersionReview
              url={url}
              versions={history.filter((h) => h.ready).map((h) => h.revision)}
              suspend={() => {
                film.current?.pause();
                scrub.current?.pause();
              }}
            />
          </div>
          <div className="as-picture">
            {proof && playable ? (
              <video
                playsInline
                autoPlay
                controls
                ref={film}
                src={url + '/' + base + '/film'}
                onTimeUpdate={(e) =>
                  tick(Math.min(duration - 1, Math.round(e.currentTarget.currentTime * 1000)))
                }
              />
            ) : image ? (
              <img alt="Rendered frame" src={image} />
            ) : (
              <span>Preparing frame…</span>
            )}
          </div>
          <div className="as-tools">
            <button
              aria-label="Previous frame"
              onClick={() => jump(Math.ceil(((Math.floor((at * doc.fps) / 1000) - 1) * 1000) / doc.fps))}
            >
              −1f
            </button>
            <output>
              {clock(at)} / {clock(duration)}
            </output>
            <button
              aria-label="Next frame"
              onClick={() => jump(Math.ceil(((Math.floor((at * doc.fps) / 1000) + 1) * 1000) / doc.fps))}
            >
              +1f
            </button>
            {flag('Scrub audio', sound, () => audition(!sound), sound ? <Volume2 /> : <VolumeX />)}
          </div>
          {sound && audioSource && <audio ref={scrub} preload="metadata" src={media(audioSource)} />}
          <input
            type="range"
            aria-label="Playhead"
            min={0}
            max={duration - 1}
            value={at}
            onChange={(e) => jump(+e.target.value)}
          />
          <small role="status">{message || 'Inspect a frame here. Render to play the full mix.'}</small>
          {playable && qc && (
            <small>
              {qc.audio
                ? (qc.lufs ?? '—') +
                  ' LUFS · ' +
                  (qc.peak_dbtp ?? '—') +
                  ' dBTP · ' +
                  qc.duration_delta_ms +
                  ' ms duration delta'
                : 'No audio stream'}
            </small>
          )}
        </div>
        <div className="as-inspect">
          <h3>{tr.name}</h3>
          <div className="as-tools">
            {flag('Lock', tr.locked, () => track({ locked: !tr.locked }), tr.locked ? <Lock /> : <Unlock />)}
            <fieldset disabled={tr.locked} className="as-tools">
              <button aria-label="Move up" disabled={idx === 0} onClick={() => move(-1)}>
                <ArrowUp />
              </button>
              <button aria-label="Move down" disabled={idx === doc.tracks.length - 1} onClick={() => move(1)}>
                <ArrowDown />
              </button>
              {tr.kind !== 'audio' &&
                flag(
                  'Visible',
                  tr.visible,
                  () => track({ visible: !tr.visible }),
                  tr.visible ? <Eye /> : <EyeOff />,
                )}
              {c.source && (
                <>
                  {flag(
                    'Mute',
                    tr.mute,
                    () => track({ mute: !tr.mute }),
                    tr.mute ? <VolumeX /> : <Volume2 />,
                  )}
                  {flag('Solo', tr.solo, () => track({ solo: !tr.solo }))}
                </>
              )}
            </fieldset>
          </div>
          <fieldset disabled={tr.locked} key={c.id}>
            <label>
              Layer
              <input value={tr.name} maxLength={70} onChange={(e) => track({ name: e.target.value })} />
            </label>
            {tr.kind === 'text' && (
              <>
                {!c.words.length ? (
                  <textarea
                    aria-label="Caption text"
                    maxLength={320}
                    value={c.text}
                    onChange={(e) => patch({ text: e.target.value.replace(/\r/g, '') })}
                  />
                ) : (
                  <>
                    {option('Emphasis', c.emphasis || 'word', ['none', 'word', 'karaoke'], (emphasis) =>
                      patch({ emphasis }),
                    )}
                    {c.words.map((w, i) => (
                      <details key={i}>
                        <summary>
                          {w.text} · {w.origin}
                        </summary>
                        <input
                          aria-label="Word"
                          value={w.text}
                          onChange={(e) => word(i, { text: e.target.value })}
                        />
                        {number('Start ms', w.start, (start) => word(i, { start }), 0, c.length, 1)}
                        {number('End ms', w.end, (end) => word(i, { end }), 0, c.length, 1)}
                        <input
                          type="color"
                          aria-label="Accent"
                          value={w.color || '#ffdb56'}
                          onChange={(e) => word(i, { color: e.target.value })}
                        />
                      </details>
                    ))}
                    <button onClick={() => patch({ words: [] })}>Keep text without timing</button>
                  </>
                )}
                {option('Font', c.font || 'Arial', ['Arial', 'Georgia', 'Nirmala UI'], (font) =>
                  patch({ font }),
                )}
                {number('Size', c.size ?? 64, (size) => patch({ size }), 14, 200, 1)}
                {number('Spacing', c.spacing ?? 0, (spacing) => patch({ spacing }), 0, 15, 1)}
                {!c.words.length &&
                  number('Line gap', c.lineGap ?? 10, (lineGap) => patch({ lineGap }), 0, 120, 1)}
              </>
            )}
            {tr.kind === 'graphic' &&
              option('Shape', c.shape || 'bar', ['bar', 'circle', 'frame'], (shape) => patch({ shape }))}
            {!c.source && (
              <label>
                Ink
                <input
                  type="color"
                  value={c.color || '#ffffff'}
                  onChange={(e) => patch({ color: e.target.value })}
                />
              </label>
            )}
            {number('Start (s)', seconds(c.start), (s) => slide(c, Math.round(s * 1000)))}
            {number('Length (s)', seconds(c.length), (s) => patch({ length: Math.round(s * 1000) }), 0.05)}
            {c.source && (
              <>
                {number(
                  'Source in (s)',
                  seconds(c.offset),
                  (s) => patch({ offset: Math.round(s * 1000) }),
                  0,
                  86400,
                )}
                {number(
                  'Speed',
                  c.speed,
                  (speed) => patch({ speed, length: Math.floor((c.length * c.speed) / speed) }),
                  0.5,
                  2,
                  0.05,
                )}
              </>
            )}
            {tr.kind === 'video' && flag('Fill canvas', c.fill, () => patch({ fill: !c.fill }))}
            {tr.kind === 'video' && c.start > 0 && <button onClick={compareFrames}>Find match cut</button>}
            {match?.clip === c && (
              <button onClick={() => patch({ offset: match.offset })}>
                Apply {seconds(match.offset)}s · closest of {match.tested} frames
              </button>
            )}
            <label>
              Group
              <input
                placeholder="Shared name"
                value={c.group}
                maxLength={64}
                onChange={(e) => patch({ group: e.target.value })}
              />
            </label>
            <h3>Motion & gain</h3>
            {option('Property', attr, modes, pick)}
            {number(
              'Base value',
              c.values[attr] ?? def,
              (v) => patch({ values: { ...c.values, [attr]: v } }),
              lo,
              hi,
              0.01,
            )}
            <div className="as-tools">
              <input
                type="number"
                aria-label="Key value"
                min={lo}
                max={hi}
                step={0.01}
                value={keyValue}
                onChange={(e) => input(+e.target.value)}
              />
              <button
                onClick={() =>
                  changeKeys([
                    ...keys.filter((k) => k.at !== local),
                    {
                      ease: 'linear',
                      curve: [0.25, 0.1, 0.25, 1],
                      ...keys.find((k) => k.at === local),
                      at: local,
                      value: clamp(keyValue, lo, hi),
                    },
                  ])
                }
              >
                <Diamond />
                Set key
              </button>
            </div>
            {keys.map((k) => {
              const update = (p: Partial<Key>) => changeKeys(keys.map((x) => (x === k ? { ...k, ...p } : x)));
              return (
                <div className="as-key" key={k.at}>
                  <div className="as-tools">
                    <button onClick={() => jump(c.start + k.at)}>
                      <Diamond />
                      {seconds(k.at)}s · {k.value}
                    </button>
                    <button aria-label="Remove key" onClick={() => changeKeys(keys.filter((x) => x !== k))}>
                      <Trash2 />
                    </button>
                  </div>
                  {option('Easing', k.ease, ['linear', 'in', 'out', 'in-out', 'hold', 'bezier'], (ease) =>
                    update({ ease }),
                  )}
                  {k.ease === 'bezier' && (
                    <>
                      <svg viewBox="0 0 100 100" width="98" height="98">
                        <path
                          fill="none"
                          stroke="#92e8cc"
                          strokeWidth="3"
                          d={
                            'M0 100 C ' +
                            k.curve.map((v, i) => 100 * (i % 2 ? 1 - v : v)).join(' ') +
                            ' 100 0'
                          }
                        />
                      </svg>
                      {k.curve.map((v, i) => (
                        <React.Fragment key={i}>
                          {number(
                            ['X1', 'Y1', 'X2', 'Y2'][i],
                            v,
                            (n) => update({ curve: k.curve.map((x, j) => (i === j ? n : x)) }),
                            0,
                            1,
                            0.01,
                          )}
                        </React.Fragment>
                      ))}
                    </>
                  )}
                </div>
              );
            })}
            <h3>Transitions</h3>
            {tr.kind !== 'audio' && (
              <label>
                Entrance
                <select
                  value={c.transition}
                  onChange={(e) =>
                    patch({
                      transition: e.target.value,
                      fadeIn: e.target.value === 'cut' ? 0 : c.fadeIn || Math.min(400, c.length - c.fadeOut),
                    })
                  }
                >
                  {Object.entries(movements).map(([k, v]) => (
                    <option value={k} key={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {number('In (ms)', c.fadeIn, (fadeIn) => patch({ fadeIn }), 0, c.length - c.fadeOut, 1)}
            {number('Out (ms)', c.fadeOut, (fadeOut) => patch({ fadeOut }), 0, c.length - c.fadeIn, 1)}
            {c.source && (
              <>
                <h3>Channel strip</h3>
                {number('Volume', tr.volume, (volume) => track({ volume }), 0, 2, 0.05)}
                {number('Bass dB', tr.bass ?? 0, (bass) => track({ bass }), -12, 12, 0.5)}
                {number('Treble dB', tr.treble ?? 0, (treble) => track({ treble }), -12, 12, 0.5)}
                {number('Denoise dB', tr.denoise ?? 0, (denoise) => track({ denoise }), 0, 30, 1)}
                <div className="as-tools">
                  {['dialogue', 'duck', 'compress'].map((k) => (
                    <React.Fragment key={k}>{flag(k, tr[k], () => track({ [k]: !tr[k] }))}</React.Fragment>
                  ))}
                </div>
                {tr.kind === 'video' &&
                  number('Track color', tr.saturation, (saturation) => track({ saturation }), 0, 2, 0.05)}
              </>
            )}
          </fieldset>
          <h3>Master</h3>
          {number('Saturation', doc.saturation, (saturation) => alter({ saturation }), 0, 2, 0.05)}
          <div className="as-tools">
            {flag('Normalize', doc.normalize, () => alter({ normalize: !doc.normalize }))}
            {flag('Limiter', doc.limit, () => alter({ limit: !doc.limit }))}
          </div>
        </div>
      </div>
      <div className="as-bar">
        <button disabled={tr.locked} onClick={split}>
          <Scissors />
          Split
        </button>
        <button disabled={tr.locked} onClick={merge}>
          Merge
        </button>
        <button
          disabled={tr.locked}
          onClick={() => {
            const p = { ...c, id: uid(), start: c.start + c.length, group: '' };
            track({ clips: [...tr.clips, p] });
            select(p.id);
          }}
        >
          <Copy />
          Duplicate
        </button>
        <button disabled={tr.locked} onClick={remove}>
          <Trash2 />
          Remove
        </button>
        {flag('Snap', snap, () => magnet(!snap))}
        {flag('Ripple', ripple, () => close(!ripple))}
        <label>
          Zoom
          <input
            type="range"
            min={1}
            max={Math.max(12, Math.ceil(duration / 10000))}
            value={zoom}
            onChange={(e) => magnify(+e.target.value)}
          />
        </label>
      </div>
      <div
        className="as-timeline"
        onScroll={(e) => {
          const el = e.currentTarget;
          windowAt(el.scrollLeft / (el.clientWidth - 114) / zoom);
        }}
      >
        <div style={{ minWidth: '100%', width: 'calc(114px + (100% - 114px) * ' + zoom + ')' }}>
          {doc.tracks.map((r) => {
            const Icon = icons[r.kind];
            return (
              <div key={r.id} className={'as-lane ' + r.kind}>
                <div>
                  <Icon />
                  {r.locked ? <Lock /> : null}
                  <strong>{r.name}</strong>
                </div>
                <section
                  onClick={(e) => {
                    if (e.target === e.currentTarget)
                      jump(
                        ((e.clientX - e.currentTarget.getBoundingClientRect().left) * duration) /
                          e.currentTarget.clientWidth,
                      );
                  }}
                >
                  {r.clips
                    .filter((p) => p.start + p.length >= windowStart && p.start <= windowEnd)
                    .map((p) => (
                      <button
                        key={p.id}
                        aria-pressed={c === p}
                        onPointerDown={(ev) => drag(ev, p)}
                        onClick={(e) => {
                          if (!e.detail) choose(p);
                        }}
                        style={{ left: percentage(p.start), width: percentage(p.length) }}
                      >
                        <strong>{p.text || r.name}</strong>
                        {p.source && <Wave src={p.source} c={p} begin={windowStart} end={windowEnd} />}
                        {(p.keys[attr] || []).map((k) => (
                          <Diamond key={k.at} style={{ left: (100 * k.at) / p.length + '%' }} />
                        ))}
                      </button>
                    ))}
                  <i style={{ left: percentage(at) }} />
                </section>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
