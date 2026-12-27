import React, { useState } from 'react';
import { Check, ExternalLink, RefreshCw, ShieldCheck, ShieldOff, XCircle } from 'lucide-react';
import { api } from '../api';
import { AuthorizationStatus, PublishItem } from '../types';
import { formatCountdown } from '../components/Layout';

interface Props {
  queue: PublishItem[];
  authorization: AuthorizationStatus | null;
  onRefresh: () => void;
}

export const PublishingQueuePage: React.FC<Props> = ({ queue, authorization, onRefresh }) => {
  const [mode, setMode] = useState<'manual' | 'approval' | 'autonomous'>(authorization?.mode || 'approval');
  const [err, setErr] = useState('');

  const handleAction = async (fn: () => Promise<any>) => {
    setErr('');
    try {
      await fn();
      onRefresh();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  return (
    <div className="space-y-6">
      {err && (
        <div className="bg-rose-500/15 border border-rose-500/40 text-rose-200 px-4 py-3 rounded-xl text-xs">
          {err}
        </div>
      )}

      {/* 12h Auth Gate Banner */}
      <div className="bg-panel border border-slate-800/90 rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            {authorization?.is_authorized ? (
              <ShieldCheck className="w-5 h-5 text-emerald-400" />
            ) : (
              <ShieldOff className="w-5 h-5 text-amber-400" />
            )}
            <h2 className="text-base font-semibold text-white">
              Publishing Session Gate ({authorization?.is_authorized ? `Active • ${formatCountdown(authorization.remaining_seconds)}` : 'Inactive / Expired'})
            </h2>
          </div>
          <p className="text-xs text-slate-400">{authorization?.reason}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as any)}
            className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white"
          >
            <option value="approval">Approval-based (Default)</option>
            <option value="manual">Manual Only</option>
            <option value="autonomous">Autonomous</option>
          </select>
          <button
            onClick={() => handleAction(() => api.authorizePublishing(mode))}
            className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold"
          >
            Authorize 12-Hour Session
          </button>
        </div>
      </div>

      <p className="text-sm text-amber-200">
        External posts stay in draft until rights and destination approvals can be verified.
        Snapchat creates a local export only. Scheduled transfers are unavailable.
      </p>
      <div className="bg-panel border border-slate-800/90 rounded-xl p-5">
        <h2 className="text-base font-semibold text-white mb-4">Publishing Queue ({queue.length})</h2>
        {queue.length === 0 ? (
          <p className="text-sm text-slate-500 py-8 text-center">
            Publishing queue is empty. Queue approved clips from Shorts Studio or Long-form Studio.
          </p>
        ) : (
          <div className="space-y-3">
            {queue.map((q) => (
              <div key={q.id} className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-1 max-w-xl">
                  <div className="flex items-center gap-2 text-xs">
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-amber-300 uppercase font-bold">
                      {q.platform}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded font-semibold ${
                        q.status === 'published'
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : q.status === 'export_ready'
                            ? 'bg-sky-500/20 text-sky-300'
                            : q.status === 'failed'
                              ? 'bg-rose-500/20 text-rose-300'
                              : 'bg-amber-500/20 text-amber-300'
                      }`}
                    >
                      {q.status}
                    </span>
                    <span className="text-slate-500 font-mono">{new Date(q.created_at).toLocaleString()}</span>
                  </div>
                  <h3 className="text-sm font-semibold text-white">{q.title}</h3>
                  {q.error_message && <p className="text-xs text-rose-300">{q.error_message}</p>}
                  {q.export_bundle_path && (
                    <p className="text-xs text-sky-300 font-mono">Bundle saved: {q.export_bundle_path}</p>
                  )}
                  {q.platform_post_url && (
                    <a
                      href={q.platform_post_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-xs text-emerald-400 hover:underline inline-flex items-center gap-1"
                    >
                      View Published Post <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>

                <div className="flex items-center gap-2 text-xs">
                  {q.platform === 'snapchat' && q.status === 'pending_approval' && (
                    <button
                      onClick={() => handleAction(() => api.approvePublish(q.id))}
                      className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold inline-flex items-center gap-1"
                    >
                      <Check className="w-3.5 h-3.5" /> Create export
                    </button>
                  )}
                  {q.platform === 'snapchat' && q.status === 'failed' && (
                    <button
                      onClick={() => handleAction(() => api.retryPublish(q.id))}
                      className="px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 inline-flex items-center gap-1"
                    >
                      <RefreshCw className="w-3.5 h-3.5" /> Retry
                    </button>
                  )}
                  {['pending_approval', 'approved', 'failed', 'scheduled'].includes(q.status) && (
                    <button
                      onClick={() => handleAction(() => api.cancelPublish(q.id))}
                      className="px-2.5 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/30 text-rose-300 inline-flex items-center gap-1"
                    >
                      <XCircle className="w-3.5 h-3.5" /> Cancel
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
