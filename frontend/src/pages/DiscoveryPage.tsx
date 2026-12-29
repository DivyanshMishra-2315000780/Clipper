import { Drawer, Preview } from '../components/MediaDesk';
import type { VideoItem } from '../types';
import { poster } from '../editor/model';
import React, { useState } from 'react';
import { Bookmark, CheckCircle2, Compass, ExternalLink, RefreshCw, ShieldAlert, X } from 'lucide-react';
import { api } from '../api';
import { DiscoveryItem } from '../types';

interface Props {
  items: (DiscoveryItem & { discovered_at?: string })[];
  videos: VideoItem[];
  analyze: (id: string) => void;
  onRefresh: () => void;
}

export const DiscoveryPage: React.FC<Props> = ({ items, onRefresh, videos, analyze }) => {
  const [nicheFilter, setNicheFilter] = useState('');
  const [view, setView] = useState('All');
  const [topic, setTopic] = useState('');
  const [problem, setProblem] = useState('');

  const [focus, setFocus] = useState<string[]>([]),
    [detail, inspect] = useState(false);
  const [busy, setBusy] = useState(false);
  const link = (i: DiscoveryItem) =>
    videos.find(
      (v) =>
        v.source_url === i.url ||
        (v.file_path &&
          i.url === '/api/media/originals/' + encodeURIComponent(v.file_path.split(/[\\/]/).pop()!)),
    );
  const matches = items.filter(
    (i) =>
      [i.title, i.niche, i.channel_name].join(' ').toLowerCase().includes(topic.toLowerCase()) &&
      (view === 'All' ||
        view === 'Recent' ||
        (view === 'Saved' && i.status === 'saved') ||
        (view === 'License listed' && i.reuse_permitted === 1) ||
        (view === 'Analyzed' && link(i)?.status === 'analyzed')),
  );
  if (view === 'Recent') matches.sort((a, b) => (b.discovered_at || '').localeCompare(a.discovered_at || ''));
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setProblem('');
    try {
      await fn();
      onRefresh();
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const [opened, open] = useState<string[]>([]);
  function preview(i: DiscoveryItem) {
    const v = link(i);
    return v ? (
      <Preview v={v} />
    ) : (
      <span className="v-art">
        <Compass />
        <span>{i.niche}</span>
        <small>Source preview unavailable</small>
      </span>
    );
  }
  function actions(i: DiscoveryItem) {
    return (
      <div className="v-tools">
        <button
          disabled={busy || i.status === 'saved'}
          onClick={() => act(() => api.discoveryFeedback(i.id, 'saved'))}
        >
          <Bookmark />
          {i.status === 'saved' ? 'Saved' : 'Save'}
        </button>
        <button
          aria-label={'Compare ' + i.title}
          aria-pressed={focus.includes(i.id)}
          onClick={() =>
            setFocus(focus.includes(i.id) ? focus.filter((n) => n !== i.id) : [...focus.slice(-1), i.id])
          }
        >
          Compare
        </button>
      </div>
    );
  }
  return (
    <div className="v-page">
      <div className="v-heading">
        <div>
          <small>Source scouting / Editorial review</small>
          <h1>Discover</h1>
        </div>
        <div className="v-tools">
          <input
            placeholder="Niche to refresh"
            value={nicheFilter}
            onChange={(ev) => setNicheFilter(ev.target.value)}
          />
          <button
            className="v-primary"
            disabled={busy}
            onClick={() => act(() => api.refreshDiscovery(nicheFilter ? [nicheFilter] : undefined))}
          >
            <RefreshCw />
            Refresh sources
          </button>
        </div>
      </div>
      <div className="v-tools library-tools">
        <input
          aria-label="Search opportunities"
          placeholder="Topic, creator or category"
          value={topic}
          onChange={(ev) => setTopic(ev.target.value)}
        />
        {['All', 'Recent', 'Saved', 'License listed', 'Analyzed'].map((n) => (
          <button aria-pressed={view === n} key={n} onClick={() => setView(n)}>
            {n}
          </button>
        ))}
        {focus.length === 2 && (
          <button
            className="v-primary"
            onClick={() => {
              open(focus);
              inspect(true);
            }}
          >
            Compare sources
          </button>
        )}
      </div>
      <p>
        Editorial scores describe possible edits. Check the source license before import. Live trend and
        channel signals are unavailable.
      </p>
      {problem && <p role="alert">{problem}</p>}
      {!matches.length ? (
        <div className="v-empty">
          <Compass />
          No matching sources. Refresh an authorized feed or broaden your filters.
        </div>
      ) : (
        <div className="v-opportunities">
          {matches.map((i, n) => (
            <article key={i.id}>
              <button
                className="v-lead"
                onClick={() => {
                  open([i.id]);
                  inspect(true);
                }}
              >
                {preview(i)}
                <span className="v-info">
                  <small>
                    {n === 0 && view === 'All' ? 'Featured / ' : ''}
                    {i.niche} · {i.clipping_potential_score} pts
                  </small>
                  <b>{i.title}</b>
                  <span>{i.channel_name}</span>
                  <span className="v-license">{i.license_info}</span>
                  {n === 0 && <span>{i.reason}</span>}
                </span>
              </button>
              {actions(i)}
            </article>
          ))}
        </div>
      )}
      {detail && (
        <Drawer name={opened.length > 1 ? 'Compare sources' : 'Source review'} close={() => inspect(false)}>
          {items
            .filter((i) => opened.includes(i.id))
            .map((i) => (
              <section key={i.id}>
                {preview(i)}
                <h3>{i.title}</h3>
                <p>
                  {i.channel_name} · {i.platform || 'Local'} · {i.discovered_at || 'Capture date unavailable'}
                </p>
                <p>{i.reason}</p>
                <p>
                  {i.clipping_potential_score} editorial points · {i.license_info}
                </p>
                {actions(i)}
                {link(i) ? (
                  <button onClick={() => analyze(link(i)!.id)}>Open analysis</button>
                ) : (
                  <>
                    {/^https?:\/\//.test(i.url) && (
                      <a href={i.url} target="_blank" rel="noreferrer">
                        Inspect original ↗
                      </a>
                    )}
                    {i.reuse_permitted === 1 && (
                      <button
                        disabled={busy}
                        onClick={() => {
                          if (
                            confirm(
                              'Have you independently verified download and editing permission for this source?',
                            )
                          )
                            act(async () => {
                              await api.importYoutube(i.url, true, true);
                              await api.discoveryFeedback(i.id, 'imported');
                            });
                        }}
                      >
                        Import and analyze
                      </button>
                    )}
                  </>
                )}
                <button
                  onClick={() =>
                    act(async () => {
                      await api.discoveryFeedback(i.id, 'rejected');
                      inspect(false);
                    })
                  }
                >
                  Dismiss source
                </button>
              </section>
            ))}
          {problem && <p role="alert">{problem}</p>}
        </Drawer>
      )}
    </div>
  );
};
