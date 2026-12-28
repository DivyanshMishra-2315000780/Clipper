import React, { useState } from 'react';
import { Bookmark, CheckCircle2, Compass, ExternalLink, RefreshCw, ShieldAlert, X } from 'lucide-react';
import { api } from '../api';
import { DiscoveryItem } from '../types';

interface Props {
  items: DiscoveryItem[];
  onRefresh: () => void;
}

export const DiscoveryPage: React.FC<Props> = ({ items, onRefresh }) => {
  const [nicheFilter, setNicheFilter] = useState('');
  const [view, setView] = useState('All');
  const [topic, setTopic] = useState('');
  const [problem, setProblem] = useState('');
  const matches = items.filter(
    (i) =>
      (view === 'All' || i.status === view.toLowerCase()) &&
      [i.title, i.channel_name, i.niche].join(' ').toLowerCase().includes(topic.toLowerCase()),
  );
  const [busy, setBusy] = useState(false);

  const handleRefresh = async () => {
    setBusy(true);
    setProblem('');
    try {
      await api.refreshDiscovery(nicheFilter ? [nicheFilter] : undefined);
      onRefresh();
    } catch {
      setProblem('Discovery unavailable. Review source permissions and configuration.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-panel border border-slate-800/90 rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-white flex items-center gap-2">
            <Compass className="w-5 h-5 text-amber-400" /> Autonomous Video Discovery
          </h2>
          <p className="text-xs text-slate-400">
            Recommends Creative Commons, public domain, and niche-matched source candidates. Learns from your
            Saved & Rejected feedback.
          </p>
        </div>

        <div className="flex gap-2 flex-wrap">
          <input
            value={nicheFilter}
            onChange={(e) => setNicheFilter(e.target.value)}
            placeholder="Niche (e.g. podcast, tech, finance)"
            className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-xs text-white"
          />
          <button
            onClick={handleRefresh}
            disabled={busy}
            className="px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs inline-flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} /> Discover New Sources
          </button>
        </div>
      </div>

      <div className="library-tools">
        <input
          aria-label="Search opportunities"
          placeholder="Topic, source or niche"
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
        />
        {['All', 'Saved', 'Rejected'].map((v) => (
          <button key={v} aria-pressed={v === view} onClick={() => setView(v)}>
            {v}
          </button>
        ))}
        {problem && <span role="alert">{problem}</span>}
      </div>
      {!matches.length && <p>No matching opportunities.</p>}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {matches.map((item) => (
          <div
            key={item.id}
            className="bg-panel border border-slate-800/90 rounded-xl p-5 flex flex-col justify-between space-y-4"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 font-bold">
                  Potential {item.clipping_potential_score}
                </span>
                <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 capitalize">
                  {item.niche}
                </span>
              </div>
              <h3 className="text-sm font-semibold text-white">{item.title}</h3>
              <p className="text-xs text-slate-400">{item.channel_name}</p>
              <p className="text-xs text-slate-300">{item.reason}</p>
              <div
                className={`text-[11px] px-2.5 py-1.5 rounded border inline-flex items-center gap-1.5 ${
                  item.reuse_permitted
                    ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                    : 'bg-amber-500/10 border-amber-500/30 text-amber-300'
                }`}
              >
                {item.reuse_permitted ? (
                  <CheckCircle2 className="w-3.5 h-3.5" />
                ) : (
                  <ShieldAlert className="w-3.5 h-3.5" />
                )}
                {item.license_info}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/70 text-xs">
              <a
                href={item.url}
                target="_blank"
                rel="noreferrer"
                className="text-sky-400 hover:underline inline-flex items-center gap-1"
              >
                Open Source <ExternalLink className="w-3 h-3" />
              </a>

              <div className="flex gap-2 flex-wrap">
                <button
                  onClick={async () => {
                    await api.discoveryFeedback(item.id, 'saved');
                    onRefresh();
                  }}
                  className={`px-2.5 py-1 rounded border inline-flex items-center gap-1 ${
                    item.status === 'saved'
                      ? 'bg-emerald-500/20 border-emerald-500/40 text-emerald-300'
                      : 'bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700'
                  }`}
                >
                  <Bookmark className="w-3 h-3" /> {item.status === 'saved' ? 'Saved' : 'Save'}
                </button>
                {item.reuse_permitted === 1 && (
                  <button
                    onClick={async () => {
                      await api.importYoutube(item.url, true, true);
                      await api.discoveryFeedback(item.id, 'imported');
                      onRefresh();
                    }}
                    className="px-2.5 py-1 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold"
                  >
                    Import & Analyze
                  </button>
                )}
                <button
                  onClick={async () => {
                    await api.discoveryFeedback(item.id, 'rejected');
                    onRefresh();
                  }}
                  className="px-2 py-1 rounded bg-rose-500/15 hover:bg-rose-500/30 text-rose-300 inline-flex items-center"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};
