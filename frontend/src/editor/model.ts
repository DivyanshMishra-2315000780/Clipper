import type { VideoItem } from '../types';
export type Interval = { start: number; end: number };
export type Cue = Interval & { text: string };
export type Point = { x: number; y: number };
export type Layer = Point & {
  scale: number;
  angle: number;
  opacity: number;
  locked: boolean;
  visible: boolean;
  finish: Point | null;
};
export type TextStyle = Layer & {
  font: string;
  size: number;
  color: string;
  animation: 'pop' | 'fade' | 'none';
};
export type Footage = Layer & { fill?: boolean; anchor?: Point };
export type Track = 'video' | 'overlay' | 'title' | 'captions';
export type Edit = {
  version: 1;
  ratio: '16:9' | '9:16' | '1:1';
  video: Footage;
  segments: Interval[];
  overlay: (Footage & Interval & { source: string }) | null;
  captions: TextStyle;
  title: TextStyle;
  graphic: Cue | null;
  cues: Cue[];
  gain: number;
  mute: boolean;
  saturation: number;
};
export type Version = { revision: number; created: string; ready: boolean };
export const layer: Layer = {
  x: 50,
  y: 50,
  angle: 0,
  scale: 1,
  opacity: 1,
  locked: false,
  visible: true,
  finish: null,
};
export const presets: Record<string, TextStyle> = {
  Cinema: { ...layer, y: 80, color: '#ffffff', font: 'Arial', size: 66, animation: 'none' },
  Pulse: { ...layer, y: 73, color: '#fdde69', font: 'Arial', size: 86, animation: 'pop' },
  Journal: { ...layer, y: 18, color: '#dbceff', font: 'Georgia', size: 70, animation: 'fade' },
  Hindi: { ...layer, y: 78, color: '#ffffff', font: 'Nirmala UI', size: 72, animation: 'none' },
};
export function initial(source: VideoItem): Edit {
  return {
    version: 1,
    ratio: source.height > source.width ? '9:16' : '16:9',
    video: layer,
    segments: [{ start: 0, end: Math.min(120000, Math.round(source.duration_seconds * 1000)) }],
    overlay: null,
    captions: presets.Cinema,
    title: { ...presets.Journal, y: 23, size: 95 },
    graphic: null,
    cues: [],
    gain: 1,
    mute: false,
    saturation: 1,
  };
}
export const span = (s: Interval) => s.end - s.start;
export const lengthOf = (e: Edit) => e.segments.reduce((n, s) => n + span(s), 0);
export const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x));
export const active = (s: Interval, t: number) => t >= s.start && t < s.end;
export const clock = (t: number) =>
  Math.floor(t / 60000) +
  '∶' +
  (Math.floor(t / 1000) % 60).toString().padStart(2, '0') +
  '.' +
  Math.floor((t % 1000) / 10)
    .toString()
    .padStart(2, '0');
export const media = (s: VideoItem) =>
  '/api/media/originals/' + encodeURIComponent((s.file_path || s.filename).split(/[\\/]/).pop()!);
export const poster = (s: VideoItem, t = 0) => '/api/edit/' + s.id + '/poster?ms=' + Math.round(t);
export function segments(e: Edit) {
  let cursor = 0;
  return e.segments.map((s) => {
    const offset = cursor;
    cursor += span(s);
    return { ...s, offset };
  });
}
export function locate(e: Edit, t: number) {
  const rows = segments(e);
  const index = rows.findIndex((s) => t < s.offset + span(s));
  const i = index < 0 ? rows.length - 1 : index;
  return { ...rows[i], index: i, ms: rows[i].start + t - rows[i].offset };
}
// Slide all output-time layers together when a primary section is removed.
export function ripple(e: Edit, start: number, end: number, parts: Interval[]): Edit {
  const shift = (t: number) => t - clamp(t - start, 0, end - start);
  function trim<T extends Interval>(s: T | null): T | null {
    if (!s) return null;
    const a = shift(s.start),
      b = shift(s.end);
    return b - a >= 80 ? { ...s, start: a, end: b } : null;
  }
  return {
    ...e,
    segments: parts,
    cues: e.cues.map(trim).filter((s): s is Cue => !!s),
    graphic: trim(e.graphic),
    overlay: trim(e.overlay),
  };
}
export async function api<T>(key: string, path = '', edit?: Edit, post = false): Promise<T> {
  const response = await fetch(
    '/api/edit/' + encodeURIComponent(key) + path,
    edit || post
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: edit ? JSON.stringify(edit) : undefined,
        }
      : {},
  );
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    throw Error(typeof detail === 'string' ? detail : detail?.[0]?.msg || 'Check layer timing and values.');
  }
  return response.json();
}
