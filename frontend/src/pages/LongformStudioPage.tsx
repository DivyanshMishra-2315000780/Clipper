import React, { useState } from 'react';
import { Download, Film, Send, Sparkles } from 'lucide-react';
import { api } from '../api';
import { LongformProject, VideoItem } from '../types';

interface Props {
  videos: VideoItem[];
  projects: LongformProject[];
  presets: any;
  onRefresh: () => void;
}

export const LongformStudioPage: React.FC<Props> = ({ videos, projects, presets, onRefresh }) => {
  const players = React.useRef<Record<string, HTMLVideoElement | null>>({});
  const [videoId, setVideoId] = useState<string>(videos[0]?.id || '');
  const [bracket, setBracket] = useState<'7-10' | '10-20' | '20-40'>('10-20');
  const [style, setStyle] = useState('educational');
  const [subPreset, setSubPreset] = useState('minimal_professional');
  const [includeSubs, setIncludeSubs] = useState(true);
  const [includeMusic, setIncludeMusic] = useState(true);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const selectedId = videoId || videos[0]?.id || '';
  const selectedVideo = videos.find((v) => v.id === selectedId);
  const isReady = selectedVideo?.status === 'analyzed';

  const handleGenerate = async () => {
    if (!selectedId) return;
    setBusy(true);
    setMsg('');
    setErr('');
    try {
      await api.generateLongform(selectedId, {
        target_bracket: bracket,
        editing_style: style,
        subtitle_preset: subPreset,
        include_subtitles: includeSubs,
        include_music: includeMusic,
      });
      setMsg('Long-form YouTube production job queued!');
      onRefresh();
    } catch (e: any) {
      setErr(e.message || 'Failed to queue long-form production');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-panel border border-slate-800/90 rounded-xl p-5 space-y-4">
        <div className="flex items-center gap-2">
          <Film className="w-5 h-5 text-sky-400" />
          <h2 className="text-base font-semibold text-white">Long-form YouTube Studio (7–40 Minutes)</h2>
        </div>
        <p className="text-xs text-slate-400">
          Reconstructs a coherent narrative from analyzed footage, removes repetitive sections & pauses, adds
          intro/outro slates, chapters, music ducking, SEO metadata & pinned comment — without artificially
          stretching short videos.
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div>
            <label className="block text-slate-400 mb-1">Source Video</label>
            <select
              value={selectedId}
              onChange={(e) => setVideoId(e.target.value)}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
            >
              {videos.length === 0 && <option value="">No source videos</option>}
              {videos.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.title} ({v.status} • {Math.round(v.duration_seconds / 60)}m)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-slate-400 mb-1">Target Duration Bracket</label>
            <select
              value={bracket}
              onChange={(e) => setBracket(e.target.value as any)}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
            >
              <option value="7-10">7 – 10 Minutes</option>
              <option value="10-20">10 – 20 Minutes</option>
              <option value="20-40">20 – 40 Minutes</option>
            </select>
          </div>

          <div>
            <label className="block text-slate-400 mb-1">Editing Style</label>
            <select
              value={style}
              onChange={(e) => setStyle(e.target.value)}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
            >
              {Object.entries(presets?.editing_styles || {}).map(([k, v]: [string, any]) => (
                <option key={k} value={k}>
                  {v.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-slate-400 mb-1">Subtitle Preset</label>
            <select
              value={subPreset}
              onChange={(e) => setSubPreset(e.target.value)}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
            >
              {Object.entries(presets?.subtitle_presets || {}).map(([k, v]: [string, any]) => (
                <option key={k} value={k}>
                  {v.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
          <div className="flex gap-5 text-xs text-slate-300">
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={includeSubs}
                onChange={(e) => setIncludeSubs(e.target.checked)}
              />
              Include Burned Subtitles
            </label>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={includeMusic}
                onChange={(e) => setIncludeMusic(e.target.checked)}
              />
              Include Background Music Bed
            </label>
          </div>

          <button
            onClick={handleGenerate}
            disabled={busy || !selectedId || !isReady}
            className="px-5 py-2.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-bold text-xs inline-flex items-center gap-1.5 disabled:opacity-40"
          >
            <Sparkles className="w-4 h-4" />
            {busy
              ? 'Queuing...'
              : selectedVideo && !isReady
                ? `Waiting for Video (${selectedVideo.status})...`
                : 'Build Long-form YouTube Video'}
          </button>
        </div>

        {msg && <p className="text-xs text-emerald-400">{msg}</p>}
        {err && <p className="text-xs text-rose-400">{err}</p>}
      </div>

      {/* Rendered Long-form Projects */}
      <div className="space-y-4">
        {projects.map((p) => (
          <div
            key={p.id}
            className="bg-panel border border-slate-800/90 rounded-xl p-5 grid grid-cols-1 lg:grid-cols-12 gap-6"
          >
            <div className="lg:col-span-5 space-y-3">
              <div className="aspect-video bg-black rounded-xl overflow-hidden border border-slate-800">
                {p.preview_url ? (
                  <video
                    ref={(node) => {
                      players.current[p.id] = node;
                    }}
                    preload="metadata"
                    src={p.preview_url}
                    controls
                    className="w-full h-full object-contain"
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-xs text-slate-500">
                    Status: {p.status}
                  </div>
                )}
              </div>
              {p.thumbnail_url && (
                <img
                  src={p.thumbnail_url}
                  alt="16:9 Thumbnail"
                  className="w-full rounded-lg border border-slate-800"
                />
              )}
            </div>

            <div className="lg:col-span-7 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="px-2 py-0.5 rounded bg-sky-500/20 text-sky-300 font-semibold">
                    Target {p.target_bracket}m • Actual {(p.actual_duration / 60).toFixed(1)}m
                  </span>
                  <h3 className="text-base font-bold text-white mt-2">{p.title}</h3>
                </div>
                <div className="flex gap-2">
                  {p.preview_url && (
                    <a
                      href={`/api/longform/${p.id}/export`}
                      className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 inline-flex items-center gap-1"
                    >
                      <Download className="w-3.5 h-3.5" /> Export MP4
                    </a>
                  )}
                  {p.status === 'ready' && (
                    <button
                      onClick={async () => {
                        await api.queuePublish({ longform_id: p.id, platforms: ['youtube'] });
                        onRefresh();
                      }}
                      className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold inline-flex items-center gap-1"
                    >
                      <Send className="w-3.5 h-3.5" /> Queue YouTube
                    </button>
                  )}
                </div>
              </div>

              {p.title_alternatives?.length > 0 && (
                <div>
                  <span className="text-slate-400 font-semibold block mb-1">Alternative Titles:</span>
                  <ul className="list-disc list-inside text-slate-300 space-y-0.5">
                    {p.title_alternatives.map((t, i) => (
                      <li key={i}>{t}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div>
                <span className="text-slate-400 font-semibold block mb-1">Chapters & Timestamps:</span>
                <div className="bg-slate-900/70 p-3 rounded-lg border border-slate-800 space-y-1 font-mono">
                  {(p.chapters || []).map((ch, idx) => (
                    <div key={idx} className="text-slate-300">
                      <button
                        className="text-amber-300"
                        disabled={!p.preview_url}
                        onClick={() => {
                          const video = players.current[p.id];
                          if (video) {
                            video.currentTime = ch.seconds;
                            video.focus();
                          }
                        }}
                      >
                        {ch.timestamp}
                      </button>{' '}
                      — {ch.title}
                    </div>
                  ))}
                </div>
              </div>

              {p.pinned_comment && (
                <div className="bg-slate-900/70 p-3 rounded-lg border border-slate-800">
                  <span className="text-slate-400 font-semibold block mb-1">Suggested Pinned Comment:</span>
                  <p className="text-slate-200">{p.pinned_comment}</p>
                </div>
              )}

              <div className="flex flex-wrap gap-1.5">
                {(p.seo_keywords || []).map((k, idx) => (
                  <span key={idx} className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                    {k}
                  </span>
                ))}
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
