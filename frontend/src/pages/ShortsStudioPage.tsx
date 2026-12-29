import { CutMonitor, LocalPreview } from '../components/CutMonitor';
import React, { useState } from 'react';
import {
  CheckCircle2,
  Clapperboard,
  Download,
  Edit3,
  Send,
  ShieldAlert,
  Sparkles,
  Trash2,
  Wand2,
} from 'lucide-react';
import { api } from '../api';
import { ClipItem, SubtitleCue, JobItem, VideoItem } from '../types';
import { Editor } from '../editor/Editor';

const Assembly = React.lazy(() => import('../editor/Assembly'));
interface Props {
  clips: ClipItem[];
  presets: any;
  onRefresh: () => void;
}

export const ShortsStudioPage = (props: Props & { videos: VideoItem[]; jobs: JobItem[] }) => {
  const videos = props.videos.filter((s) => s.file_path && s.duration_seconds >= 0.08);
  const [id, setId] = useState(() => sessionStorage.getItem('studio-source') || '');
  const [mode, setMode] = useState('Timeline editor');
  const source = videos.find((v) => v.id === id) || videos[0];
  if (!source) return <Generated {...props} />;
  return (
    <>
      <div className="ed-modes">
        {['Timeline editor', 'Multitrack', 'Generated shorts'].map((name) => (
          <button
            key={name}
            aria-pressed={mode === name}
            onClick={() => {
              if (
                mode !== name &&
                (!document.querySelector('[data-unsaved=true]') || confirm('Leave the unsaved edit?'))
              )
                setMode(name);
            }}
          >
            {name}
            {name === 'Generated shorts'
              ? ' · ' + props.clips.filter((c) => c.status !== 'rejected').length
              : ''}
          </button>
        ))}
      </div>
      {mode === 'Multitrack' ? (
        <React.Suspense fallback={<p>Opening studio…</p>}>
          <Assembly
            key={source.id}
            source={source}
            videos={videos}
            jobs={props.jobs}
            refresh={props.onRefresh}
          />
        </React.Suspense>
      ) : mode === 'Timeline editor' ? (
        <Editor
          key={source.id}
          source={source}
          videos={videos}
          jobs={props.jobs}
          pick={(s) => {
            sessionStorage.setItem('studio-source', s.id);
            setId(s.id);
          }}
          refresh={props.onRefresh}
        />
      ) : (
        <Generated {...props} />
      )}
    </>
  );
};
const Generated: React.FC<Props> = ({ clips, presets, onRefresh }) => {
  const [editingClip, setEditingClip] = useState<Record<string, any>>({});
  const [expandedPanel, setExpandedPanel] = useState<
    Record<string, 'shots' | 'subtitles' | 'quality' | null>
  >({});
  const [selectedPlatforms, setSelectedPlatforms] = useState<string[]>(['youtube', 'instagram', 'snapchat']);
  const [busyId, setBusyId] = useState<string>('');
  const [msg, setMsg] = useState<string>('');

  const [selection, pick] = useState('');
  const stylesObj = presets?.editing_styles || {};
  const subPresetsObj = presets?.subtitle_presets || {};

  const activeClips = clips.filter((c) => c.status !== 'rejected');
  const touch = React.useRef<[number, number]>();
  const idx = Math.max(
    0,
    activeClips.findIndex((c) => c.id === selection),
  );
  function step(n: number) {
    pick(activeClips[(idx + n + activeClips.length) % activeClips.length].id);
    setMsg('');
  }
  async function review(c: ClipItem, action: string) {
    const video = document.querySelector<HTMLVideoElement>('.review-short video');
    const ms = Math.floor((video?.currentTime || 0) * 1000);
    if (busyId) return;
    setBusyId(c.id);
    try {
      const response = await fetch('/api/assembly/review/' + c.id + '?action=' + action + '&ms=' + ms, {
        method: 'POST',
      });
      if (!response.ok) throw Error('Unable to save. Check the rendered short and try again.');
      setMsg(
        action === 'thumbnail'
          ? 'Thumbnail saved.'
          : (action === 'approve' ? 'Approved' : 'Rejected') +
              ' for editorial review only. Publishing is unchanged.',
      );
      onRefresh();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusyId('');
    }
  }

  const getDraft = (c: ClipItem) => editingClip[c.id] || c;

  const setField = (id: string, patch: Record<string, any>) => {
    const base = editingClip[id] || clips.find((x) => x.id === id) || {};
    setEditingClip((prev) => ({ ...prev, [id]: { ...base, ...patch } }));
  };

  const updateCueField = (clip: ClipItem, cueIdx: number, patch: Partial<SubtitleCue>) => {
    const d = getDraft(clip);
    const cues: SubtitleCue[] = [...(d.subtitle_cues || clip.subtitle_cues || [])];
    cues[cueIdx] = { ...cues[cueIdx], ...patch };
    setField(clip.id, { subtitle_cues: cues });
  };

  const updateSubStyle = (clip: ClipItem, patch: Record<string, any>) => {
    const d = getDraft(clip);
    const curCfg = { ...(d.subtitle_config || clip.subtitle_config || {}), ...patch };
    setField(clip.id, { subtitle_config: curCfg });
  };

  const handleSaveAndRender = async (c: ClipItem) => {
    const d = getDraft(c);
    setBusyId(c.id);
    setMsg('');
    try {
      await api.updateClip(c.id, {
        title: d.title,
        caption: d.caption,
        description: d.description,
        cover_text: d.cover_text,
        start_time: Number(d.start_time),
        end_time: Number(d.end_time),
        editing_style: d.editing_style,
        subtitle_preset: d.subtitle_preset,
        subtitle_config: d.subtitle_config,
        subtitle_cues: d.subtitle_cues,
        language: d.language,
      });
      setMsg(`Queued shot-planned re-render for "${d.title}"`);
      onRefresh();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : 'Render request failed');
    } finally {
      setBusyId('');
    }
  };

  const handleQueuePublish = async (c: ClipItem) => {
    setBusyId(c.id);
    setMsg('');
    try {
      await api.queuePublish({ clip_id: c.id, platforms: selectedPlatforms });
      setMsg(`Queued "${c.title}" to Publishing Queue (${selectedPlatforms.join(', ')})`);
      onRefresh();
    } catch (e: any) {
      setMsg(e.message);
    } finally {
      setBusyId('');
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-panel border border-slate-800/90 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-white flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-amber-400" /> Shorts Studio ({activeClips.length} Clips)
          </h2>
          <p className="text-xs text-slate-400">
            Inspect shot plans, narrative arcs, automated quality checks, and edit subtitle cues, styles,
            colors, or timestamps before exporting.
          </p>
        </div>

        {activeClips.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-slate-400">Draft destinations</span>
            {['youtube', 'instagram', 'tiktok', 'snapchat'].map((p) => {
              const active = selectedPlatforms.includes(p);
              return (
                <button
                  key={p}
                  onClick={() =>
                    setSelectedPlatforms((prev) =>
                      prev.includes(p) ? prev.filter((x) => x !== p) : [...prev, p],
                    )
                  }
                  className={`px-2.5 py-1 rounded-full capitalize border transition ${
                    active
                      ? 'bg-amber-500/20 border-amber-500/40 text-amber-300'
                      : 'bg-slate-900 border-slate-700 text-slate-400'
                  }`}
                >
                  {p}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {msg && (
        <div className="bg-emerald-500/15 border border-emerald-500/30 text-emerald-200 px-4 py-2.5 rounded-xl text-xs">
          {msg}
        </div>
      )}

      {activeClips.length > 1 && (
        <div className="clip-wall">
          {activeClips.map((clip, i) => (
            <button
              key={clip.id}
              aria-pressed={(selection || activeClips[0]?.id) === clip.id}
              onClick={() => pick(clip.id)}
            >
              {clip.thumbnail_url && <img src={clip.thumbnail_url} loading="lazy" alt="" />}
              {i + 1}. {clip.title}
            </button>
          ))}
        </div>
      )}
      {!activeClips.length && <LocalPreview />}
      {activeClips.length === 0 ? (
        <div className="text-sm text-slate-400">
          To create editable clips, import a source and choose Generate 3 Best Shorts in the analyzer.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6">
          {activeClips
            .filter((c) => c.id === (activeClips.find((v) => v.id === selection) || activeClips[0]).id)
            .map((c) => {
              const d = getDraft(c);
              const panel = expandedPanel[c.id] || null;
              const shots = c.shot_plan || [];
              const qr = c.quality_report || {};
              const cues: SubtitleCue[] = d.subtitle_cues || c.subtitle_cues || [];
              const subCfg = d.subtitle_config || c.subtitle_config || {};
              const nb = c.narrative_breakdown || {};

              return (
                <div
                  key={c.id}
                  className="review-short bg-panel border border-slate-800/90 rounded-xl p-5 space-y-5"
                  onTouchStart={(e) => {
                    const p = e.touches[0];
                    touch.current = (e.target as HTMLElement).closest('input,textarea,button,video,select')
                      ? undefined
                      : [p.clientX, p.clientY];
                  }}
                  onTouchEnd={(e) => {
                    if (!touch.current || activeClips.length < 2) return;
                    const p = e.changedTouches[0],
                      dx = p.clientX - touch.current[0];
                    if (Math.abs(dx) > 78 && Math.abs(p.clientY - touch.current[1]) < 45)
                      step(dx < 0 ? 1 : -1);
                    touch.current = undefined;
                  }}
                >
                  <div className="v-tools">
                    {activeClips.length > 1 && (
                      <>
                        <button onClick={() => step(-1)}>Previous</button>
                        <b>
                          {idx + 1} / {activeClips.length}
                        </b>
                        <button onClick={() => step(1)}>Next</button>
                      </>
                    )}
                    {c.preview_url && (
                      <>
                        <button disabled={!!busyId} onClick={() => review(c, 'approve')}>
                          Approve edit
                        </button>
                        <button disabled={!!busyId} onClick={() => review(c, 'reject')}>
                          Flag for rework
                        </button>
                        <button disabled={!!busyId} onClick={() => review(c, 'thumbnail')}>
                          Use current frame
                        </button>
                      </>
                    )}
                  </div>
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                    {/* 9:16 Video Preview & Thumbnail */}
                    <div className="lg:col-span-6 space-y-3">
                      {c.preview_url ? (
                        <CutMonitor
                          key={c.preview_url}
                          src={c.preview_url}
                          shots={shots}
                          cues={cues}
                          update={(subtitle_cues) => setField(c.id, { subtitle_cues })}
                        />
                      ) : (
                        <p>{c.error_message || c.status}</p>
                      )}
                      {c.thumbnail_url && (
                        <div className="flex items-center gap-3 bg-slate-900/70 p-2.5 rounded-lg border border-slate-800">
                          <img
                            src={c.thumbnail_url}
                            alt="Thumbnail"
                            className="w-12 h-20 object-cover rounded"
                          />
                          <div className="text-xs">
                            <p className="font-semibold text-white">Generated Thumbnail</p>
                            <p className="text-slate-400">Cover: {d.cover_text}</p>
                            <p className="text-slate-500 font-mono">
                              {c.duration}s • {c.language.toUpperCase()}
                            </p>
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Controls & Metadata */}
                    <div className="lg:col-span-6 space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="px-2.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-xs font-bold">
                            Short #{c.clip_index} • {c.purpose.replace(/_/g, ' ')}
                          </span>
                          {qr.passed !== undefined && (
                            <span
                              className={`px-2 py-0.5 rounded text-xs font-semibold inline-flex items-center gap-1 ${
                                qr.passed
                                  ? 'bg-emerald-500/20 text-emerald-300'
                                  : 'bg-amber-500/20 text-amber-300'
                              }`}
                            >
                              {qr.passed ? (
                                <CheckCircle2 className="w-3 h-3" />
                              ) : (
                                <ShieldAlert className="w-3 h-3" />
                              )}
                              {qr.passed ? 'QA Passed' : 'Review QA'}
                            </span>
                          )}
                          <span className="text-xs text-slate-400 font-mono">{c.duration}s</span>
                        </div>
                        <div className="flex items-center gap-2">
                          <a
                            href={`/api/clips/${c.id}/export`}
                            className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 inline-flex items-center gap-1"
                          >
                            <Download className="w-3.5 h-3.5" /> Export MP4
                          </a>
                          <button
                            onClick={() => handleQueuePublish(c)}
                            disabled={busyId === c.id}
                            className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold inline-flex items-center gap-1"
                          >
                            <Send className="w-3.5 h-3.5" /> Queue Publish
                          </button>
                          <button
                            onClick={async () => {
                              await api.rejectClip(c.id);
                              onRefresh();
                            }}
                            className="px-2.5 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/30 text-rose-300 text-xs inline-flex items-center gap-1"
                          >
                            <Trash2 className="w-3.5 h-3.5" /> Reject
                          </button>
                        </div>
                      </div>

                      {c.editing_rationale && (
                        <p className="text-xs text-sky-300 bg-sky-500/10 border border-sky-500/20 rounded-lg px-3 py-2">
                          <strong>Editing Rationale:</strong> {c.editing_rationale}
                        </p>
                      )}

                      {/* Title & 3 Alternatives */}
                      <div>
                        <label className="block text-xs text-slate-400 mb-1">Clip Title</label>
                        <input
                          value={d.title || ''}
                          onChange={(e) => setField(c.id, { title: e.target.value })}
                          className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm text-white"
                        />
                        <div className="flex flex-wrap gap-1.5 mt-2">
                          {(c.title_alternatives || []).map((alt, idx) => (
                            <button
                              key={idx}
                              onClick={() => setField(c.id, { title: alt })}
                              className="text-[11px] px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
                            >
                              Alt {idx + 1}: {alt.slice(0, 42)}
                            </button>
                          ))}
                        </div>
                      </div>

                      {/* Trim, Style & Subtitle Presets */}
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                        <div>
                          <label className="block text-slate-400 mb-1">Start (sec)</label>
                          <input
                            type="number"
                            step="0.5"
                            value={d.start_time}
                            onChange={(e) => setField(c.id, { start_time: e.target.value })}
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">End (sec)</label>
                          <input
                            type="number"
                            step="0.5"
                            value={d.end_time}
                            onChange={(e) => setField(c.id, { end_time: e.target.value })}
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">Editing Style</label>
                          <select
                            value={d.editing_style}
                            onChange={(e) => setField(c.id, { editing_style: e.target.value })}
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-white"
                          >
                            {Object.entries(stylesObj).map(([k, v]: [string, any]) => (
                              <option key={k} value={k}>
                                {v.label}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">Subtitle Preset</label>
                          <select
                            value={d.subtitle_preset}
                            onChange={(e) => setField(c.id, { subtitle_preset: e.target.value })}
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2 py-1.5 text-white"
                          >
                            {Object.entries(subPresetsObj).map(([k, v]: [string, any]) => (
                              <option key={k} value={k}>
                                {v.label}
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>

                      {/* Caption, Cover Text & Hashtags */}
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                        <div>
                          <label className="block text-slate-400 mb-1">Thumbnail Cover Text</label>
                          <input
                            value={d.cover_text || ''}
                            onChange={(e) => setField(c.id, { cover_text: e.target.value })}
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">Language</label>
                          <select
                            value={d.language || 'en'}
                            onChange={(e) => setField(c.id, { language: e.target.value })}
                            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
                          >
                            <option value="en">English</option>
                            <option value="hi">Hindi</option>
                            <option value="hinglish">Hinglish</option>
                            <option value="mixed">Mixed Hindi-English</option>
                          </select>
                        </div>
                      </div>

                      <div className="text-xs">
                        <label className="block text-slate-400 mb-1">Caption & Description</label>
                        <textarea
                          rows={2}
                          value={d.description || d.caption || ''}
                          onChange={(e) =>
                            setField(c.id, { description: e.target.value, caption: e.target.value })
                          }
                          className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
                        />
                        <div className="flex flex-wrap gap-1.5 mt-2">
                          {(c.hashtags || []).map((tag, i) => (
                            <span key={i} className="px-2 py-0.5 rounded bg-slate-800 text-sky-300">
                              {tag}
                            </span>
                          ))}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                        <div className="flex flex-wrap gap-2 text-xs">
                          <button
                            onClick={() =>
                              setExpandedPanel({
                                ...expandedPanel,
                                [c.id]: panel === 'shots' ? null : 'shots',
                              })
                            }
                            className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1 ${
                              panel === 'shots'
                                ? 'bg-sky-500/20 border-sky-500/40 text-sky-300'
                                : 'bg-slate-900 border-slate-700 text-slate-300'
                            }`}
                          >
                            <Clapperboard className="w-3.5 h-3.5" /> Shot Sequence ({shots.length})
                          </button>
                          <button
                            onClick={() =>
                              setExpandedPanel({
                                ...expandedPanel,
                                [c.id]: panel === 'subtitles' ? null : 'subtitles',
                              })
                            }
                            className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1 ${
                              panel === 'subtitles'
                                ? 'bg-amber-500/20 border-amber-500/40 text-amber-300'
                                : 'bg-slate-900 border-slate-700 text-slate-300'
                            }`}
                          >
                            <Edit3 className="w-3.5 h-3.5" /> Subtitle Editor ({cues.length} cues)
                          </button>
                          <button
                            onClick={() =>
                              setExpandedPanel({
                                ...expandedPanel,
                                [c.id]: panel === 'quality' ? null : 'quality',
                              })
                            }
                            className={`px-3 py-1.5 rounded-lg border inline-flex items-center gap-1 ${
                              panel === 'quality'
                                ? 'bg-emerald-500/20 border-emerald-500/40 text-emerald-300'
                                : 'bg-slate-900 border-slate-700 text-slate-300'
                            }`}
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" /> Narrative & Quality Report
                          </button>
                        </div>

                        <button
                          onClick={() => handleSaveAndRender(c)}
                          disabled={busyId === c.id}
                          className="px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs inline-flex items-center gap-1.5"
                        >
                          <Wand2 className="w-3.5 h-3.5" />
                          {busyId === c.id ? 'Processing...' : 'Apply & Re-render Clip'}
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Expandable Shot Plan Panel */}
                  {panel === 'shots' && (
                    <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4 space-y-2.5 text-xs">
                      <h4 className="font-semibold text-white">
                        Validated Shot Sequence ({shots.length} shots)
                      </h4>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                        {shots.map((sh) => (
                          <div
                            key={sh.shot_index}
                            className="bg-slate-900/80 border border-slate-800 rounded-lg p-3 space-y-1"
                          >
                            <div className="flex justify-between font-mono text-[11px]">
                              <span className="text-amber-300 font-bold">
                                Shot #{sh.shot_index} • {sh.selected_visual} ({sh.crop_mode})
                              </span>
                              <span className="text-slate-400">
                                {sh.clip_start.toFixed(1)}s – {sh.clip_end.toFixed(1)}s
                              </span>
                            </div>
                            <div className="text-[11px] text-sky-300">
                              Speaker: {sh.speaker_id} • Purpose: {sh.narrative_purpose}
                            </div>
                            <p className="text-slate-300">{sh.reason}</p>
                            {sh.transcript_segment && (
                              <p className="text-slate-400 italic line-clamp-2">"{sh.transcript_segment}"</p>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Expandable Interactive Subtitle Editor */}
                  {panel === 'subtitles' && (
                    <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4 space-y-4 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h4 className="font-semibold text-white">Interactive Subtitle Style & Cue Editor</h4>
                        <span className="text-slate-400">
                          Edit style or cues below, then click "Apply & Re-render Clip"
                        </span>
                      </div>

                      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
                        <div>
                          <label className="block text-slate-400 mb-1">Font</label>
                          <input
                            value={subCfg.font || ''}
                            placeholder="Preset default"
                            onChange={(e) => updateSubStyle(c, { font: e.target.value || undefined })}
                            className="w-full bg-slate-900 border border-slate-700 rounded px-2 py-1 text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">Size (px)</label>
                          <input
                            type="number"
                            value={subCfg.font_size || ''}
                            placeholder="72"
                            onChange={(e) =>
                              updateSubStyle(c, {
                                font_size: e.target.value ? Number(e.target.value) : undefined,
                              })
                            }
                            className="w-full bg-slate-900 border border-slate-700 rounded px-2 py-1 text-white"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">Text Color</label>
                          <input
                            type="color"
                            value={subCfg.primary_hex || '#FFFFFF'}
                            onChange={(e) => updateSubStyle(c, { primary_hex: e.target.value })}
                            className="w-full h-7 bg-slate-900 border border-slate-700 rounded"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">Highlight Color</label>
                          <input
                            type="color"
                            value={subCfg.highlight_hex || '#FFD60A'}
                            onChange={(e) => updateSubStyle(c, { highlight_hex: e.target.value })}
                            className="w-full h-7 bg-slate-900 border border-slate-700 rounded"
                          />
                        </div>
                        <div>
                          <label className="block text-slate-400 mb-1">Position</label>
                          <select
                            value={subCfg.position || 'lower'}
                            onChange={(e) => updateSubStyle(c, { position: e.target.value })}
                            className="w-full bg-slate-900 border border-slate-700 rounded px-2 py-1 text-white"
                          >
                            <option value="lower">Safe Lower</option>
                            <option value="bottom">Bottom</option>
                            <option value="top">Top (Face/Board Safe)</option>
                          </select>
                        </div>
                        <label className="flex items-center gap-2 text-slate-300 mt-4 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={subCfg.animate_scale ?? true}
                            onChange={(e) => updateSubStyle(c, { animate_scale: e.target.checked })}
                          />
                          Word Pop Animation
                        </label>
                      </div>

                      <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                        {cues.map((cue, idx) => (
                          <div
                            key={cue.id || idx}
                            className="grid grid-cols-12 gap-2 items-center bg-slate-900/70 p-2 rounded border border-slate-800"
                          >
                            <input
                              type="number"
                              step="0.1"
                              value={cue.start}
                              onChange={(e) => updateCueField(c, idx, { start: Number(e.target.value) })}
                              className="col-span-2 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-white font-mono"
                            />
                            <input
                              type="number"
                              step="0.1"
                              value={cue.end}
                              onChange={(e) => updateCueField(c, idx, { end: Number(e.target.value) })}
                              className="col-span-2 bg-slate-950 border border-slate-700 rounded px-2 py-1 text-white font-mono"
                            />
                            <input
                              value={cue.text}
                              onChange={(e) => updateCueField(c, idx, { text: e.target.value })}
                              className={`col-span-7 bg-slate-950 border rounded px-2 py-1 text-white ${
                                cue.uncertain ? 'border-amber-500/70' : 'border-slate-700'
                              }`}
                            />
                            <span className="col-span-1 text-[10px] text-slate-400 text-right">
                              {cue.uncertain ? 'Review' : cue.speaker?.replace('Speaker ', 'S')}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Expandable Narrative & Quality Report */}
                  {panel === 'quality' && (
                    <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div className="space-y-1.5">
                          <h4 className="font-semibold text-white">Narrative Structure</h4>
                          {Object.entries(nb).map(([k, v]) => (
                            <div key={k} className="bg-slate-900/70 p-2 rounded border border-slate-800">
                              <span className="text-amber-300 font-semibold capitalize">{k}:</span>{' '}
                              <span className="text-slate-300">{String(v)}</span>
                            </div>
                          ))}
                        </div>
                        <div className="space-y-1.5">
                          <h4 className="font-semibold text-white">
                            Automated Quality Checks ({qr.resolution || '—'})
                          </h4>
                          {(qr.checks || []).map((chk: any, idx: number) => (
                            <div
                              key={idx}
                              className="flex justify-between bg-slate-900/70 p-2 rounded border border-slate-800"
                            >
                              <span className="text-slate-300 capitalize">{chk.name.replace(/_/g, ' ')}</span>
                              <span
                                className={
                                  chk.passed
                                    ? 'text-emerald-400 font-semibold'
                                    : 'text-rose-400 font-semibold'
                                }
                              >
                                {chk.passed ? 'PASS' : 'FAIL'}
                              </span>
                            </div>
                          ))}
                          {(qr.warnings || []).map((w: string, i: number) => (
                            <p key={i} className="text-amber-300">
                              {w}
                            </p>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
        </div>
      )}
    </div>
  );
};
