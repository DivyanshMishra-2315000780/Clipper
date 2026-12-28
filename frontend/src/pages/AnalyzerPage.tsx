import React, { useEffect, useState } from 'react';
import { Brain, Clapperboard, Film, Flame, Layers, MessageSquare, Sparkles, Users } from 'lucide-react';
import { api } from '../api';
import { HighlightItem, NavTab, VideoItem, YouTubeIntel } from '../types';

interface Props {
  videos: VideoItem[];
  selectedVideoId: string;
  onSelectVideo: (id: string) => void;
  onRefresh: () => void;
  onNavigate: (tab: NavTab) => void;
}

function fmtSec(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, '0')}`;
}

const CRITERIA_LABELS: Array<[string, string, string]> = [
  ['narrative_completeness_context', 'Narrative & Context', '25%'],
  ['hook_curiosity', 'Hook & Curiosity', '15%'],
  ['retention_pacing', 'Retention & Pacing', '15%'],
  ['emotional_informational_payoff', 'Payoff', '15%'],
  ['speaker_visual_relevance', 'Speaker & Visuals', '15%'],
  ['standalone_clarity', 'Standalone Clarity', '10%'],
  ['ending_quality', 'Ending Quality', '5%'],
];

export const AnalyzerPage: React.FC<Props> = ({
  videos,
  selectedVideoId,
  onSelectVideo,
  onRefresh,
  onNavigate,
}) => {
  const [record, setDetail] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [rightTab, setRightTab] = useState<'transcript' | 'timeline' | 'scenes'>('transcript');

  const activeId = selectedVideoId || videos[0]?.id || '';

  useEffect(() => {
    let current = true;
    if (!activeId) {
      setDetail(null);
      return;
    }
    api
      .getVideoDetail(activeId)
      .then((data) => {
        if (current) setDetail(data);
      })
      .catch(() => {
        if (current) setDetail(null);
      });
    return () => {
      current = false;
    };
  }, [activeId, videos]);

  const player = React.useRef<HTMLVideoElement>(null);
  const detail = record?.video?.id === activeId ? record : null;
  const videoMeta = detail?.video;
  const filename = videoMeta?.file_path?.split('\\').join('/').split('/').pop();
  const jump = (seconds: number) => {
    if (player.current) {
      player.current.currentTime = seconds;
      player.current.focus();
    }
  };
  const speakers: any[] = videoMeta?.speakers || [];
  const timeline: any[] = videoMeta?.timeline || [];
  const scenes: any[] = detail?.scenes || [];
  const highlights: HighlightItem[] = detail?.highlights || [];
  const transcript = detail?.transcript;
  const yt: YouTubeIntel | null = detail?.youtube_intel || null;
  const maxHeat = Math.max(1, ...(yt?.heatmap || []).map((b) => b.weighted_score));

  const handleGenerateShorts = async () => {
    if (!activeId) return;
    setBusy(true);
    try {
      await api.generateShorts(activeId, { count: 3 });
      onRefresh();
      onNavigate('shorts');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Selector & Actions */}
      <div className="bg-panel border border-slate-800/90 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <Brain className="w-5 h-5 text-amber-400" />
          <select
            value={activeId}
            onChange={(e) => onSelectVideo(e.target.value)}
            className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm text-white min-w-[260px]"
          >
            {videos.length === 0 && <option value="">No videos uploaded</option>}
            {videos.map((v) => (
              <option key={v.id} value={v.id}>
                {v.title} ({v.status})
              </option>
            ))}
          </select>
          {videoMeta?.content_domain && (
            <span className="px-2.5 py-1 rounded-full bg-sky-500/15 border border-sky-500/30 text-sky-300 text-xs font-semibold capitalize">
              Domain: {videoMeta.content_domain}
            </span>
          )}
        </div>

        {activeId && (
          <div className="flex flex-wrap gap-2.5">
            <button
              onClick={async () => {
                await api.analyzeVideo(activeId);
                onRefresh();
              }}
              className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white border border-slate-700"
            >
              Run Full Analysis
            </button>
            <button
              onClick={handleGenerateShorts}
              disabled={busy || highlights.length === 0}
              className="px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold inline-flex items-center gap-1.5 disabled:opacity-40"
            >
              <Clapperboard className="w-4 h-4" />
              {busy ? 'Queuing...' : 'Generate 3 Best Shorts'}
            </button>
            <button
              onClick={() => onNavigate('longform')}
              className="px-3.5 py-2 rounded-lg bg-sky-600/20 hover:bg-sky-600/30 text-sky-300 border border-sky-500/30 text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <Film className="w-4 h-4" /> Long-form Studio
            </button>
          </div>
        )}
      </div>

      {filename && (
        <section className="analysis-view">
          <video
            key={activeId}
            ref={player}
            controls
            preload="metadata"
            src={'/api/media/originals/' + encodeURIComponent(filename)}
          />
          <div>
            <h2>{videoMeta.title}</h2>
            <p>{videoMeta.status}</p>
            <p>
              {scenes.length} scenes / {highlights.length} candidate moments
            </p>
            <p>Use a transcript or highlight timestamp to cue the original.</p>
          </div>
        </section>
      )}
      {/* Identified Speakers Summary */}
      {speakers.length > 0 && (
        <div className="bg-panel border border-slate-800/90 rounded-xl p-4 flex flex-wrap items-center gap-3 text-xs">
          <span className="font-semibold text-white inline-flex items-center gap-1.5">
            <Users className="w-4 h-4 text-amber-400" /> Speakers Identified ({speakers.length}):
          </span>
          {speakers.map((sp) => (
            <span
              key={sp.id}
              className="px-3 py-1 rounded-lg bg-slate-900 border border-slate-800 text-slate-200"
            >
              <strong className="text-amber-300">{sp.label}</strong> • {sp.share_pct}% ({sp.total_seconds}s,{' '}
              {sp.segment_count} turns)
            </span>
          ))}
        </div>
      )}

      {/* YouTube Comment Intelligence */}
      {yt && (
        <div className="bg-panel border border-slate-800/90 rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold text-white flex items-center gap-2">
              <MessageSquare className="w-4 h-4 text-rose-400" />
              YouTube Comment Intelligence — {yt.title}
            </h2>
            <div className="flex gap-4 text-xs text-slate-300">
              <span>Views: {yt.view_count !== null ? yt.view_count.toLocaleString() : 'Unavailable'}</span>
              <span>Likes: {yt.like_count !== null ? yt.like_count.toLocaleString() : 'Unavailable'}</span>
              <span>
                Comments: {yt.comment_count !== null ? yt.comment_count.toLocaleString() : 'Unavailable'}
              </span>
            </div>
          </div>

          <div className="text-xs bg-amber-500/10 border border-amber-500/25 text-amber-200 px-3 py-2 rounded-lg">
            <strong>Audience-Referenced Timestamps (not Audience Retention):</strong> {yt.retention_note}
          </div>

          {yt.heatmap.length > 0 && (
            <div>
              <p className="text-xs font-semibold text-slate-300 mb-2">Timestamp Popularity Heatmap</p>
              <div className="flex items-end gap-1.5 h-24 bg-slate-900/70 p-3 rounded-lg border border-slate-800 overflow-x-auto">
                {yt.heatmap.map((b) => (
                  <div
                    key={b.bucket_start}
                    className="flex flex-col items-center min-w-[36px]"
                    title={`${fmtSec(b.bucket_start)} (${b.mentions} mentions)`}
                  >
                    <div
                      className="w-6 bg-gradient-to-t from-amber-600 to-amber-300 rounded-t"
                      style={{ height: `${Math.max(10, (b.weighted_score / maxHeat) * 64)}px` }}
                    />
                    <span className="text-[10px] text-slate-400 mt-1">{fmtSec(b.bucket_start)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {yt.extracted_timestamps.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 max-h-44 overflow-y-auto">
              {yt.extracted_timestamps.slice(0, 12).map((ts, idx) => (
                <div key={idx} className="bg-slate-900/60 border border-slate-800 rounded-lg p-2.5 text-xs">
                  <div className="flex justify-between text-amber-300 font-mono mb-1">
                    <span>@{ts.timestamp}</span>
                    <span>{ts.likes} likes</span>
                  </div>
                  <p className="text-slate-300 line-clamp-2">{ts.comment_text}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Story Candidates + Unified Timeline/Transcript/Scenes */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <div className="xl:col-span-2 bg-panel border border-slate-800/90 rounded-xl p-5 space-y-4">
          <h2 className="font-semibold text-white flex items-center gap-2">
            <Flame className="w-4 h-4 text-amber-400" /> Story-Driven Candidate Report ({highlights.length}{' '}
            segments)
          </h2>

          {highlights.length === 0 ? (
            <p className="text-sm text-slate-500 py-8 text-center">
              No story candidates analyzed yet for this video. Click "Run Full Analysis" above.
            </p>
          ) : (
            <div className="space-y-4">
              {highlights.map((h) => {
                const cs = h.criteria_scores || {};
                const nb = h.narrative_breakdown || {};
                return (
                  <div
                    key={h.id}
                    className={`border rounded-xl p-4 space-y-3 ${
                      h.hard_rejected
                        ? 'bg-rose-950/20 border-rose-500/40'
                        : 'bg-slate-900/70 border-slate-800'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`px-2.5 py-0.5 rounded text-xs font-bold ${
                            h.hard_rejected
                              ? 'bg-rose-500/20 text-rose-300'
                              : 'bg-amber-500/20 text-amber-300'
                          }`}
                        >
                          Score {h.ai_score}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-sky-300 text-xs capitalize">
                          {h.category.replace(/_/g, ' ')}
                        </span>
                        <span className="text-xs font-mono text-slate-400">
                          <button
                            className="text-amber-300"
                            disabled={!filename}
                            onClick={() => jump(h.start_time)}
                          >
                            {fmtSec(h.start_time)}
                          </button>{' '}
                          – {fmtSec(h.end_time)} ({h.duration.toFixed(1)}s)
                        </span>
                        {h.hard_rejected ? (
                          <span className="px-2 py-0.5 rounded bg-rose-500/25 text-rose-200 text-[11px] font-semibold">
                            Rejected: {h.rejection_reason}
                          </span>
                        ) : null}
                      </div>
                      <span className="text-xs text-violet-300 capitalize">
                        Style: {h.suggested_editing_style.replace(/_/g, ' ')}
                      </span>
                    </div>

                    <h3 className="text-sm font-semibold text-white">{h.suggested_title}</h3>
                    <p className="text-xs text-emerald-300/90">{h.reason}</p>

                    {/* 7-Criterion Explainable Breakdown */}
                    {Object.keys(cs).length > 0 && (
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 bg-slate-950/60 p-2.5 rounded-lg border border-slate-800/80 text-[11px]">
                        {CRITERIA_LABELS.map(([key, label, weight]) => (
                          <div key={key}>
                            <div className="flex justify-between text-slate-400">
                              <span>
                                {label} ({weight})
                              </span>
                              <span className="text-slate-200 font-mono">{cs[key] ?? '—'}</span>
                            </div>
                            <div className="h-1 bg-slate-800 rounded mt-1">
                              <div
                                className="h-full bg-amber-400 rounded"
                                style={{ width: `${Math.min(100, Number(cs[key] || 0))}%` }}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Narrative Structure */}
                    {nb.hook && (
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-2 text-[11px] bg-slate-950/40 p-2.5 rounded-lg border border-slate-800/60">
                        <div>
                          <span className="text-amber-400 font-semibold">Hook:</span>{' '}
                          <span className="text-slate-300">{nb.hook}</span>
                        </div>
                        <div>
                          <span className="text-sky-400 font-semibold">Climax:</span>{' '}
                          <span className="text-slate-300">{nb.climax}</span>
                        </div>
                        <div>
                          <span className="text-emerald-400 font-semibold">Payoff:</span>{' '}
                          <span className="text-slate-300">{nb.payoff}</span>
                        </div>
                      </div>
                    )}

                    {/* Weaknesses & Improvements */}
                    {h.weaknesses?.length || h.recommended_improvements?.length ? (
                      <div className="text-[11px] text-slate-400 space-y-0.5">
                        {h.weaknesses?.map((w, i) => (
                          <p key={`w-${i}`} className="text-amber-300/80">
                            Weakness: {w}
                          </p>
                        ))}
                        {h.recommended_improvements?.map((imp, i) => (
                          <p key={`imp-${i}`} className="text-sky-300/80">
                            Suggestion: {imp}
                          </p>
                        ))}
                      </div>
                    ) : null}

                    <p className="text-xs text-slate-300 bg-slate-950/60 p-2.5 rounded-lg border border-slate-800/80 leading-relaxed">
                      "{h.transcript}"
                    </p>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right Panel: Transcript / Unified Timeline / Scenes */}
        <div className="bg-panel border border-slate-800/90 rounded-xl p-5 flex flex-col max-h-[880px]">
          <div className="flex items-center justify-between gap-2 mb-3">
            <h2 className="font-semibold text-white flex items-center gap-2 text-sm">
              <Layers className="w-4 h-4 text-sky-400" /> Intelligence Timeline
            </h2>
            <div className="flex gap-1 text-[11px]">
              {(['transcript', 'timeline', 'scenes'] as const).map((tab) => (
                <button
                  key={tab}
                  onClick={() => setRightTab(tab)}
                  className={`px-2 py-1 rounded capitalize ${
                    rightTab === tab ? 'bg-amber-500 text-slate-950 font-bold' : 'bg-slate-900 text-slate-400'
                  }`}
                >
                  {tab}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-2.5 overflow-y-auto pr-1 flex-1 text-xs">
            {rightTab === 'transcript' &&
              (!transcript ? (
                <p className="text-slate-500">Transcript not generated yet.</p>
              ) : (
                (transcript.segments || []).map((seg: any) => (
                  <div key={seg.id} className="bg-slate-900/60 p-2.5 rounded-lg border border-slate-800/70">
                    <div className="flex justify-between text-[11px] text-slate-500 font-mono mb-1">
                      <span className="text-amber-400">{seg.speaker || 'Speaker 1'}</span>
                      <span>
                        <button
                          className="text-amber-300"
                          disabled={!filename}
                          onClick={() => jump(seg.start)}
                        >
                          {fmtSec(seg.start)}
                        </button>{' '}
                        → {fmtSec(seg.end)}
                      </span>
                    </div>
                    <p className="text-slate-200 leading-relaxed">{seg.text}</p>
                    {seg.uncertain && (
                      <span className="text-[10px] text-amber-400">Low ASR confidence — review</span>
                    )}
                  </div>
                ))
              ))}

            {rightTab === 'timeline' &&
              (timeline.length === 0 ? (
                <p className="text-slate-500">Re-run analysis to generate unified speech+visual timeline.</p>
              ) : (
                timeline.slice(0, 180).map((ev, idx) => (
                  <div
                    key={idx}
                    className="bg-slate-900/60 p-2.5 rounded-lg border border-slate-800/70 space-y-1"
                  >
                    <div className="flex justify-between text-[11px] font-mono">
                      <span className="text-amber-300">{ev.speaker}</span>
                      <span className="text-slate-400">
                        {fmtSec(ev.start)} – {fmtSec(ev.end)}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1 text-[10px]">
                      <span className="px-1.5 py-0.5 rounded bg-sky-500/20 text-sky-300">
                        {ev.visual_type}
                      </span>
                      <span className="px-1.5 py-0.5 rounded bg-violet-500/20 text-violet-300">
                        {ev.narrative_role}
                      </span>
                      {ev.comment_mentions > 0 && (
                        <span className="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300">
                          {ev.comment_mentions} comment ref
                        </span>
                      )}
                    </div>
                    <p className="text-slate-300 line-clamp-2">{ev.text}</p>
                  </div>
                ))
              ))}

            {rightTab === 'scenes' &&
              (scenes.length === 0 ? (
                <p className="text-slate-500">No visual scenes detected yet.</p>
              ) : (
                scenes.map((sc) => (
                  <div key={sc.id} className="bg-slate-900/60 p-2.5 rounded-lg border border-slate-800/70">
                    <div className="flex justify-between text-[11px] font-mono text-slate-400">
                      <span className="text-sky-300">Scene #{sc.scene_index + 1}</span>
                      <span>
                        {fmtSec(sc.start_time)} – {fmtSec(sc.end_time)}
                      </span>
                    </div>
                    <p className="text-slate-200 mt-1">{sc.description}</p>
                    <p className="text-[11px] text-slate-500 mt-0.5">
                      Layout: {sc.layout_type || 'single'} • Objects: {(sc.object_boxes || []).length}
                    </p>
                  </div>
                ))
              ))}
          </div>
        </div>
      </div>
    </div>
  );
};
