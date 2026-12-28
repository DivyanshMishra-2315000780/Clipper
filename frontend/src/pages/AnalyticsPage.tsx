import React, { useState } from 'react';

import { BarChart3, Brain, PlusCircle, RefreshCw } from 'lucide-react';
import { api } from '../api';

const counter = (value: number | null | undefined) =>
  value == null ? 'Unavailable' : value.toLocaleString();
const combined = (a: number | null, b: number | null) =>
  a == null || b == null ? 'Unavailable' : counter(a + b);
const optional = (value: string) => (value === '' ? null : Number(value));

interface Props {
  analytics: any;
  onRefresh: () => void;
}

export const AnalyticsPage: React.FC<Props> = ({ analytics, onRefresh }) => {
  const [form, setForm] = useState({
    platform: 'youtube',
    content_id: '',
    views: '',
    likes: '',
    comments: '',
    shares: '',
    saves: '',
    avg_view_duration_sec: '',
    retention_pct: '',
    editing_style: '',
    subtitle_preset: '',
    hook_type: '',
    opening_style: 'speaker_first',
    editing_density: '',
    narrative_structure: '',
    duration_sec: 0,
    topic_category: '',
  });
  const [syncMsg, setSyncMsg] = useState('');

  const totals = analytics?.totals || {};
  const metrics: any[] = analytics?.metrics || [];
  const breakdown: any[] = analytics?.platform_breakdown || [];
  const insights: any[] = analytics?.learning_insights || [];

  const [platform, select] = useState('');
  const [since, filter] = useState('');
  const [chosen, pick] = useState('');
  const rows = metrics.filter(
    (m) => (!platform || m.platform === platform) && (!since || m.recorded_at?.slice(0, 10) >= since),
  );
  const chart = rows
    .filter((m) => m.views != null)
    .slice(0, 40)
    .reverse();
  const peak = Math.max(1, ...chart.map((m) => m.views));
  const point = chart.find((m) => m.id === chosen) || chart[chart.length - 1];
  const download = () => {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([JSON.stringify(rows, null, 2)], { type: 'application/json' }));
    link.download = 'clipper-observations.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };

  const handleSync = async () => {
    try {
      const res = await api.syncAnalytics();
      setSyncMsg(res.note || `Synced ${res.synced} records`);
      onRefresh();
    } catch (error) {
      setSyncMsg(error instanceof Error ? error.message : 'Unable to update analytics.');
    }
  };

  const handleRecord = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.recordMetric({
        ...form,
        views: Number(form.views),
        saves: optional(form.saves),
        shares: optional(form.shares),
        comments: optional(form.comments),
        likes: optional(form.likes),
        content_id: form.content_id.trim(),
        avg_view_duration_sec: form.avg_view_duration_sec ? Number(form.avg_view_duration_sec) : null,
        retention_pct: form.retention_pct ? Number(form.retention_pct) : null,
      });
      setSyncMsg('Saved snapshot. Totals use the latest values per post.');
      onRefresh();
    } catch (error) {
      setSyncMsg(error instanceof Error ? error.message : 'Unable to update analytics.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-panel border border-slate-800/90 rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-white flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-emerald-400" /> Post performance
          </h2>
          <p className="text-xs text-slate-400">
            {analytics?.learning_note ||
              'Tracks genuine API-synced or user-recorded post performance (never fabricated).'}
          </p>
        </div>
        <button
          onClick={handleSync}
          className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white border border-slate-700 inline-flex items-center gap-1.5"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Sync YouTube stats
        </button>
      </div>

      {syncMsg && (
        <div className="bg-sky-500/15 border border-sky-500/30 text-sky-200 px-4 py-2.5 rounded-xl text-xs">
          {syncMsg}
        </div>
      )}

      {/* Totals Overview */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
        {[
          ['Generated Shorts', counter(totals.generated_shorts)],
          ['Exported Videos', counter(totals.exported_videos)],
          ['Published', counter(totals.published_videos)],
          ['Views', counter(totals.views)],
          ['Likes', counter(totals.likes)],
          ['Comments', counter(totals.comments)],
          ['Saves + Shares', combined(totals.saves, totals.shares)],
        ].map(([label, val]) => (
          <div key={String(label)} className="bg-panel border border-slate-800/90 rounded-xl p-3.5">
            <p className="text-[11px] text-slate-400">{label}</p>
            <p className="text-xl font-bold text-white mt-1">{val}</p>
          </div>
        ))}
      </div>

      {/* Platform Breakdown */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {breakdown.length === 0 ? (
          <div className="sm:col-span-2 lg:col-span-4 bg-panel border border-dashed border-slate-800 rounded-xl p-6 text-center text-xs text-slate-400">
            No performance data recorded yet. Publish videos and sync via OAuth, or record real post stats
            below.
          </div>
        ) : (
          breakdown.map((b) => (
            <div
              key={b.platform}
              className="bg-panel border border-slate-800/90 rounded-xl p-4 space-y-1 text-xs"
            >
              <p className="font-bold uppercase text-amber-400">{b.platform}</p>
              <p className="text-2xl font-bold text-white">{counter(b.views)} views</p>
              <p className="text-slate-400">
                {counter(b.likes)} likes • {counter(b.comments)} comments • {counter(b.shares)} shares •{' '}
                {counter(b.saves)} saves
              </p>
              <p className="text-slate-400">
                Avg Duration:{' '}
                {b.avg_view_duration_sec !== null ? `${b.avg_view_duration_sec}s` : 'Unavailable'} •
                Retention:{' '}
                {b.retention_pct !== null ? `${b.retention_pct}%` : 'Unavailable (needs OAuth analytics)'}
              </p>
              <p className="text-emerald-400 font-semibold">
                {b.avg_engagement == null ? 'Engagement unavailable' : b.avg_engagement + '% engagement'}
              </p>
            </div>
          ))
        )}
      </div>

      {/* Statistical Insights + Manual Metric Entry */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-panel border border-slate-800/90 rounded-xl p-5 space-y-3">
          <h3 className="text-sm font-semibold text-white flex items-center gap-2">
            <Brain className="w-4 h-4 text-amber-400" /> Manual post comparisons (
            {analytics?.learning_mode || 'statistical'})
          </h3>
          {insights.length === 0 ? (
            <p className="text-xs text-slate-500">
              Enter views and likes for a post to compare manually recorded results.
            </p>
          ) : (
            <div className="space-y-2 max-h-80 overflow-y-auto">
              {insights.map((ins, i) => (
                <div key={i} className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 text-xs">
                  <div className="flex justify-between">
                    <span className="font-semibold text-sky-300 capitalize">
                      {ins.category.replace(/_/g, ' ')}: {ins.key.replace(/_/g, ' ')}
                    </span>
                    <span className="font-mono text-amber-300 font-bold">
                      {ins.likes_per_100_views} likes / 100 views
                    </span>
                  </div>
                  <p className="text-slate-400 mt-1">{ins.summary}</p>
                </div>
              ))}
            </div>
          )}
        </div>

        <form
          onSubmit={handleRecord}
          className="bg-panel border border-slate-800/90 rounded-xl p-5 space-y-3 text-xs"
        >
          <h3 className="text-sm font-semibold text-white flex items-center gap-2">
            <PlusCircle className="w-4 h-4 text-emerald-400" /> Record Genuine Post Performance
          </h3>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-slate-400 mb-1">Platform</label>
              <select
                value={form.platform}
                onChange={(e) => setForm({ ...form, platform: e.target.value })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              >
                <option value="youtube">YouTube</option>
                <option value="instagram">Instagram</option>
                <option value="tiktok">TikTok</option>
                <option value="snapchat">Snapchat</option>
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Clip / Post ID</label>
              <input
                required
                pattern="\S+"
                value={form.content_id}
                onChange={(e) => setForm({ ...form, content_id: e.target.value })}
                placeholder="clip_..."
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Opening Style</label>
              <select
                value={form.opening_style}
                onChange={(e) => setForm({ ...form, opening_style: e.target.value })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              >
                <option value="speaker_first">Speaker First</option>
                <option value="action_first">Action First</option>
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Views</label>
              <input
                type="number"
                min="0"
                required
                value={form.views}
                onChange={(e) => setForm({ ...form, views: e.target.value })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Likes</label>
              <input
                type="number"
                min="0"
                value={form.likes}
                onChange={(e) => setForm({ ...form, likes: e.target.value })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Comments</label>
              <input
                type="number"
                min="0"
                value={form.comments}
                onChange={(e) => setForm({ ...form, comments: e.target.value })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Shares</label>
              <input
                type="number"
                min="0"
                value={form.shares}
                onChange={(e) => setForm({ ...form, shares: e.target.value })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Saves</label>
              <input
                type="number"
                min="0"
                value={form.saves}
                onChange={(e) => setForm({ ...form, saves: e.target.value })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Avg Watch (sec)</label>
              <input
                type="number"
                min="0"
                value={form.avg_view_duration_sec}
                placeholder="Optional"
                onChange={(e) => setForm({ ...form, avg_view_duration_sec: e.target.value })}
                className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-white"
              />
            </div>
          </div>
          <button
            type="submit"
            className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold"
          >
            Save snapshot
          </button>
        </form>
      </div>

      {/* Recorded History */}
      {!!metrics.length && (
        <section className="bg-panel rounded-xl p-5">
          <h2>Recorded views by observation</h2>
          <div className="library-tools">
            <label>
              From <input type="date" value={since} onChange={(e) => filter(e.target.value)} />
            </label>
            <select
              aria-label="Filter statistics by platform"
              value={platform}
              onChange={(e) => select(e.target.value)}
            >
              <option value="">All platforms</option>
              {Array.from(new Set(metrics.map((m) => m.platform))).map((p) => (
                <option key={p}>{p}</option>
              ))}
            </select>
            <button disabled={!rows.length} onClick={download}>
              Export filtered JSON
            </button>
          </div>
          {point ? (
            <>
              <div className="observation">
                {chart.map((m) => (
                  <button
                    key={m.id}
                    onMouseEnter={() => pick(m.id)}
                    onFocus={() => pick(m.id)}
                    aria-label={m.content_id + ' ' + m.views}
                    aria-pressed={m === point}
                    onClick={() => pick(m.id)}
                    style={{ height: Math.max(2, (m.views * 100) / peak) + '%' }}
                  />
                ))}
              </div>
              <p>
                {point.platform} / {point.content_id} / {counter(point.views)} recorded views /{' '}
                {point.recorded_at}
              </p>
            </>
          ) : (
            <p>No view counts in this selection.</p>
          )}
        </section>
      )}
      {rows.length > 0 && (
        <div className="bg-panel border border-slate-800/90 rounded-xl p-5 overflow-x-auto">
          <h3 className="text-sm font-semibold text-white mb-3">Latest performance per post</h3>
          <table className="w-full text-left text-xs">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-2 pr-4">Platform</th>
                <th className="py-2 pr-4">Content</th>
                <th className="py-2 pr-4">Views</th>
                <th className="py-2 pr-4">Change</th>
                <th className="py-2 pr-4">Likes</th>
                <th className="py-2 pr-4">Comments</th>
                <th className="py-2 pr-4">Saves/Shares</th>
                <th className="py-2 pr-4">Engagement</th>
                <th className="py-2">Source</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {rows.map((m) => (
                <tr key={m.id}>
                  <td className="py-2 pr-4 capitalize font-semibold">{m.platform}</td>
                  <td className="py-2 pr-4 font-mono text-slate-300">{m.content_id}</td>
                  <td className="py-2 pr-4">{counter(m.views)}</td>
                  <td className="py-2 pr-4">
                    {m.views_change == null
                      ? 'Unavailable'
                      : (m.views_change > 0 ? '+' : '') + counter(m.views_change)}
                  </td>
                  <td className="py-2 pr-4">{counter(m.likes)}</td>
                  <td className="py-2 pr-4">{counter(m.comments)}</td>
                  <td className="py-2 pr-4">{combined(m.saves, m.shares)}</td>
                  <td className="py-2 pr-4 text-emerald-400">
                    {m.engagement_rate == null ? 'Unavailable' : m.engagement_rate + '%'}
                  </td>
                  <td className="py-2 text-slate-400">{m.data_source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
