import React, { useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Clock,
  Film,
  Loader2,
  PauseCircle,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Target,
  Video,
} from 'lucide-react';
import { api } from '../api';
import { AuthorizationStatus, JobItem, NavTab } from '../types';
import { formatCountdown } from '../components/Layout';

interface Props {
  data: any;
  onRefresh: () => void;
  onNavigate: (tab: NavTab) => void;
}

export const DashboardPage: React.FC<Props> = ({ data, onRefresh, onNavigate }) => {
  const [authMode, setAuthMode] = useState<'manual' | 'approval' | 'autonomous'>(
    data?.authorization?.mode || 'approval'
  );
  const [busy, setBusy] = useState(false);

  const stats = data?.stats || {};
  const auth: AuthorizationStatus | undefined = data?.authorization;
  const jobs: JobItem[] = data?.recent_jobs || [];
  const activity: any[] = data?.recent_activity || [];
  const platforms: any[] = data?.platform_performance || [];

  const handleAuthorize = async () => {
    setBusy(true);
    try {
      await api.authorizePublishing(authMode);
      onRefresh();
    } finally {
      setBusy(false);
    }
  };

  const handlePausePub = async () => {
    setBusy(true);
    try {
      await api.pausePublishing();
      onRefresh();
    } finally {
      setBusy(false);
    }
  };

  const cards = [
    { label: 'Videos Processed', value: stats.total_videos_processed ?? 0, sub: `${stats.total_videos_uploaded ?? 0} total uploaded`, icon: Video, color: 'text-sky-400' },
    { label: 'Shorts Generated', value: stats.shorts_generated ?? 0, sub: `${stats.longform_generated ?? 0} long-form`, icon: Sparkles, color: 'text-amber-400' },
    { label: 'Published Videos', value: stats.published_videos ?? 0, sub: 'Confirmed by platform APIs', icon: CheckCircle2, color: 'text-emerald-400' },
    { label: 'Pending Publishing', value: stats.pending_publishing_jobs ?? 0, sub: 'Awaiting approval / export', icon: Send, color: 'text-violet-400' },
    { label: 'Processing Jobs', value: stats.processing_jobs ?? 0, sub: data?.global_paused ? 'Workers PAUSED' : 'Workers active', icon: Loader2, color: 'text-cyan-400' },
    { label: 'Daily Shorts Target', value: stats.daily_publishing_target ?? 3, sub: 'Clips per cycle', icon: Target, color: 'text-orange-400' },
  ];

  return (
    <div className="space-y-6">
      {/* KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <div key={c.label} className="bg-panel border border-slate-800/90 rounded-xl p-5 flex items-start justify-between">
              <div>
                <p className="text-xs font-medium text-slate-400 uppercase tracking-wider">{c.label}</p>
                <p className="text-3xl font-bold text-white mt-2">{c.value}</p>
                <p className="text-xs text-slate-500 mt-1">{c.sub}</p>
              </div>
              <div className="p-2.5 rounded-lg bg-slate-900 border border-slate-800">
                <Icon className={`w-5 h-5 ${c.color}`} />
              </div>
            </div>
          );
        })}
      </div>

      {/* 12-Hour Publishing Authorization Card + Platform Performance */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-panel border border-slate-800/90 rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              {auth?.is_authorized ? (
                <ShieldCheck className="w-5 h-5 text-emerald-400" />
              ) : (
                <ShieldAlert className="w-5 h-5 text-amber-400" />
              )}
              <h2 className="font-semibold text-white">12-Hour Publishing Authorization</h2>
            </div>
            <span
              className={`px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                auth?.is_authorized
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : auth?.emergency_stopped
                    ? 'bg-rose-500/20 text-rose-300'
                    : 'bg-amber-500/20 text-amber-300'
              }`}
            >
              {auth?.is_authorized ? 'AUTHORIZED' : auth?.emergency_stopped ? 'EMERGENCY STOPPED' : 'PAUSED / EXPIRED'}
            </span>
          </div>

          <p className="text-xs text-slate-400 leading-relaxed">{auth?.reason}</p>

          <div className="grid grid-cols-2 gap-3 text-xs bg-slate-900/70 p-3 rounded-lg border border-slate-800">
            <div>
              <span className="text-slate-500 block">Session Started</span>
              <span className="text-slate-200 font-mono">
                {auth?.started_at ? new Date(auth.started_at).toLocaleString() : '—'}
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">Expires / Remaining</span>
              <span className="text-amber-300 font-mono">
                {auth?.is_authorized ? formatCountdown(auth.remaining_seconds) : 'Expired / Inactive'}
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <select
              value={authMode}
              onChange={(e) => setAuthMode(e.target.value as any)}
              className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-100"
            >
              <option value="approval">Approval-based (Default)</option>
              <option value="manual">Manual Publishing</option>
              <option value="autonomous">Autonomous Publishing</option>
            </select>

            <button
              onClick={handleAuthorize}
              disabled={busy}
              className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold transition disabled:opacity-50"
            >
              {auth?.is_authorized ? 'Renew 12h Permission' : 'Authorize 12h Session'}
            </button>

            {auth?.is_authorized && (
              <button
                onClick={handlePausePub}
                disabled={busy}
                className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium inline-flex items-center gap-1"
              >
                <PauseCircle className="w-3.5 h-3.5" /> Pause Publishing
              </button>
            )}
          </div>
        </div>

        {/* Platform-wise Performance */}
        <div className="bg-panel border border-slate-800/90 rounded-xl p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-semibold text-white">Platform-wise Performance</h2>
            <button onClick={() => onNavigate('analytics')} className="text-xs text-amber-400 hover:underline">
              Full Analytics
            </button>
          </div>
          {platforms.length === 0 ? (
            <div className="text-sm text-slate-400 py-8 text-center border border-dashed border-slate-800 rounded-lg">
              No recorded post metrics yet. Real views, likes & retention appear here once published and synced.
            </div>
          ) : (
            <div className="space-y-2.5">
              {platforms.map((p) => (
                <div key={p.platform} className="flex items-center justify-between bg-slate-900/60 px-4 py-3 rounded-lg border border-slate-800">
                  <div>
                    <span className="text-sm font-semibold capitalize text-white">{p.platform}</span>
                    <span className="text-xs text-slate-500 ml-2">({p.posts} posts)</span>
                  </div>
                  <div className="flex items-center gap-4 text-xs">
                    <span className="text-slate-300">{p.views?.toLocaleString() ?? 'Unavailable'} views</span>
                    <span className="text-emerald-400 font-semibold">{p.avg_engagement == null ? 'Engagement unavailable' : p.avg_engagement + '% eng'}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Active Jobs + Recent AI Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-panel border border-slate-800/90 rounded-xl p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="font-semibold text-white flex items-center gap-2">
              <Clock className="w-4 h-4 text-sky-400" /> Background Worker Jobs
            </h2>
            <button onClick={() => onNavigate('upload')} className="text-xs text-amber-400 hover:underline">
              Manage Queue
            </button>
          </div>
          <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
            {jobs.length === 0 ? (
              <p className="text-sm text-slate-500">No jobs yet. Upload a video to begin.</p>
            ) : (
              jobs.map((j) => (
                <div key={j.id} className="bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-slate-200">{j.job_type}</span>
                    <span
                      className={`px-2 py-0.5 rounded text-[11px] font-medium ${
                        j.status === 'completed'
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : j.status === 'failed'
                            ? 'bg-rose-500/20 text-rose-300'
                            : j.status === 'running'
                              ? 'bg-sky-500/20 text-sky-300'
                              : 'bg-slate-800 text-slate-400'
                      }`}
                    >
                      {j.status} ({j.progress}%)
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-1 truncate">{j.stage_message}</p>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="bg-panel border border-slate-800/90 rounded-xl p-5">
          <h2 className="font-semibold text-white flex items-center gap-2 mb-4">
            <Activity className="w-4 h-4 text-amber-400" /> Recent AI Activity
          </h2>
          <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
            {activity.length === 0 ? (
              <p className="text-sm text-slate-500">System activity log is empty.</p>
            ) : (
              activity.map((a) => (
                <div key={a.id} className="text-xs border-b border-slate-800/70 pb-2">
                  <div className="flex items-center justify-between text-slate-500">
                    <span className="uppercase font-semibold text-slate-400">{a.category}</span>
                    <span>{new Date(a.timestamp).toLocaleTimeString()}</span>
                  </div>
                  <p className="text-slate-200 mt-0.5">{a.message}</p>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
