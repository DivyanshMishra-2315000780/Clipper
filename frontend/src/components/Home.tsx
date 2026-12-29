import { useEffect, useRef, useState } from 'react';
import {
  ArrowUp,
  ArrowDown,
  ArrowUpRight,
  SlidersHorizontal,
  Clapperboard,
  Film,
  Activity,
  Radio,
  Clock3,
} from 'lucide-react';
import { Preview } from './MediaDesk';
import { media, poster } from '../editor/model';
import { Observations } from './Observations';
import type { VideoItem, NavTab, JobItem, PublishItem, SocialAccount, DiscoveryItem } from '../types';
export type Feed = {
  accounts: SocialAccount[];
  queue: PublishItem[];
  jobs: JobItem[];
  items: DiscoveryItem[];
  metrics: any[];
};
const labels = ['Recent media', 'Performance', 'Channels', 'Upcoming', 'Opportunities', 'Budget'];
function config() {
  try {
    return JSON.parse(localStorage.getItem('clipper-home') || '{}');
  } catch {
    return {};
  }
}
export function Home({
  videos,
  onNavigate,
  feed,
  paused,
}: {
  videos: VideoItem[];
  onNavigate: (t: NavTab) => void;
  feed: Feed;
  paused: boolean;
}) {
  const [prefs, set] = useState(config),
    [custom, edit] = useState(false),
    [index, pick] = useState(0);
  const order: string[] = prefs.order || labels,
    hidden: string[] = prefs.hidden || [];
  const version = useRef(0);
  const pending = useRef(Promise.resolve());
  const [message, notify] = useState('');
  const wide: string[] = prefs.wide || [];
  useEffect(() => {
    fetch('/api/assembly/preferences/home')
      .then((r) => r.json())
      .then((p) => {
        if (!version.current && p?.order?.length) set(p);
      })
      .catch(() => notify('Using settings on this device.'));
  }, []);
  function save(change: object) {
    const next = { ...prefs, ...change };
    set(next);
    localStorage.setItem('clipper-home', JSON.stringify(next));
    const n = ++version.current;
    pending.current = pending.current
      .then(async () => {
        if (version.current !== n) return;
        const res = await fetch('/api/assembly/preferences/home', {
          method: 'PUT',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ order, hidden, wide, ...next }),
        });
        if (!res.ok) throw Error();
        notify('Saved to this studio');
      })
      .catch(() => notify('Saved on this device only.'));
  }
  function move(i: number, j: number) {
    const a = order.slice();
    a.splice(j, 0, ...a.splice(i, 1));
    save({ order: a });
  }
  const { jobs, items, queue, metrics, accounts } = feed;
  const current = videos[index] || videos[0],
    active = jobs.filter((j) => ['queued', 'running', 'paused'].includes(j.status)),
    failed = jobs.filter((j) => j.status === 'failed');
  const upcoming = queue.filter((p) =>
    ['approved', 'scheduled', 'publishing', 'pending_approval'].includes(p.status),
  );
  const hour = new Date().getHours();
  function resume() {
    if (current) sessionStorage.setItem('studio-source', current.id);
    onNavigate(current ? 'shorts' : 'upload');
  }
  return (
    <div className="v-page v-home">
      <div className="v-heading">
        <div>
          <small>Clipper / Local studio</small>
          <h1>
            Good {hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening'}
            {prefs.name ? ', ' + prefs.name : ''}.
          </h1>
        </div>
        <button onClick={() => edit(!custom)} aria-expanded={custom}>
          <SlidersHorizontal />
          Customize
        </button>
      </div>
      {custom && (
        <div className="v-setup">
          <small role="status">{message}</small>
          <input
            aria-label="Display name"
            placeholder="Display name on this device"
            maxLength={32}
            value={prefs.name || ''}
            onChange={(ev) => save({ name: ev.target.value })}
          />
          {order.map((label, i) => (
            <div key={label}>
              <label>
                <input
                  type="checkbox"
                  checked={!hidden.includes(label)}
                  onChange={() =>
                    save({
                      hidden: hidden.includes(label) ? hidden.filter((l) => l !== label) : [...hidden, label],
                    })
                  }
                />{' '}
                {label}
              </label>
              {label !== 'Recent media' && (
                <button
                  aria-pressed={wide.includes(label)}
                  onClick={() =>
                    save({ wide: wide.includes(label) ? wide.filter((w) => w !== label) : [...wide, label] })
                  }
                >
                  Full width
                </button>
              )}
              <button aria-label={'Move ' + label + ' up'} disabled={!i} onClick={() => move(i, i - 1)}>
                <ArrowUp />
              </button>
              <button
                aria-label={'Move ' + label + ' down'}
                disabled={i === order.length - 1}
                onClick={() => move(i, i + 1)}
              >
                <ArrowDown />
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="v-focus studio-lead">
        <div className="v-feature">
          {current ? (
            <video
              key={current.id}
              controls
              playsInline
              preload="none"
              poster={poster(current)}
              src={media(current)}
            />
          ) : (
            <div className="v-blank">
              <Clapperboard />
              <h2>Bring your first film into focus.</h2>
            </div>
          )}
          <div>
            <span>
              <small>{current ? 'CURRENT SOURCE' : 'START HERE'}</small>
              <h2>{current?.title || 'Choose your footage'}</h2>
            </span>
            <button className="v-primary" onClick={resume}>
              {current ? 'Continue editing' : 'Import video'}
              <ArrowUpRight />
            </button>
          </div>
        </div>
        <section className="v-tasks">
          <small>Operations</small>
          <h2>
            <Activity /> Studio activity
          </h2>
          <p>
            <span className="v-pulse" />
            {paused
              ? 'Processing paused'
              : active.length
                ? active.length + (active.length === 1 ? ' active task' : ' active tasks')
                : 'Ready for work'}
          </p>
          {active.slice(0, 4).map((j) => (
            <div key={j.id}>
              <b>{j.job_type.replace(/_/g, ' ')}</b>
              <p>{j.stage_message}</p>
              <progress max={100} value={j.progress} />
            </div>
          ))}
          {!active.length && <p>No processing jobs in progress.</p>}
          <details open={!!failed.length}>
            <summary>
              {failed.length} failed · {upcoming.length} pending deliveries
            </summary>
            {failed.slice(0, 4).map((j) => (
              <p key={j.id}>
                {j.job_type} · {j.error_message || 'Review job'}
              </p>
            ))}
            {upcoming.slice(0, 3).map((p) => (
              <p key={p.id}>
                {p.title} · {p.status}
                <progress value={p.upload_progress} max={100} />
              </p>
            ))}
          </details>
          <button onClick={() => onNavigate('upload')}>
            Manage jobs <ArrowUpRight />
          </button>
          <button onClick={() => onNavigate('publishing')}>
            Review publishing <ArrowUpRight />
          </button>
        </section>
      </div>
      <div className="v-widgets">
        {order
          .filter((n) => !hidden.includes(n))
          .map((n) => (
            <section
              key={n}
              style={wide.includes(n) ? { gridColumn: '1/-1' } : undefined}
              className={n === 'Recent media' ? 'wide' : ''}
            >
              {n !== 'Performance' && <h3>{n}</h3>}
              {n === 'Recent media' ? (
                <div className="v-shelf">
                  {videos.length ? (
                    videos.slice(0, 5).map((v, i) => (
                      <button
                        key={v.id}
                        onClick={() => {
                          pick(i);
                          window.scrollTo(0, 0);
                        }}
                        aria-pressed={current === v}
                      >
                        <Preview v={v} />
                        <b>{v.title}</b>
                      </button>
                    ))
                  ) : (
                    <button onClick={resume}>
                      <Film />
                      Import footage
                    </button>
                  )}
                </div>
              ) : n === 'Performance' ? (
                <Observations metrics={metrics} compact />
              ) : n === 'Channels' ? (
                <>
                  {accounts.filter((a) => a.status === 'connected').length ? (
                    accounts
                      .filter((a) => a.status === 'connected')
                      .map((a) => (
                        <p key={a.id}>
                          <Radio />
                          {a.account_name} · {a.platform}
                        </p>
                      ))
                  ) : (
                    <p>
                      No active local connections. Hosted destinations are managed in their own workspace.
                    </p>
                  )}
                  <button onClick={() => onNavigate('accounts')}>Manage accounts ↗</button>
                </>
              ) : n === 'Upcoming' ? (
                <>
                  {upcoming.length ? (
                    upcoming.slice(0, 5).map((p) => (
                      <p key={p.id}>
                        <Clock3 />
                        {p.title} · {p.platform} / {p.status}
                      </p>
                    ))
                  ) : (
                    <p>No pending local deliveries.</p>
                  )}
                  <button onClick={() => onNavigate('publishing')}>Open queue ↗</button>
                </>
              ) : n === 'Opportunities' ? (
                <>
                  {items
                    .filter((s) => s.status !== 'rejected')
                    .slice(0, 3)
                    .map((s) => (
                      <p key={s.id}>{s.title}</p>
                    ))}
                  <button onClick={() => onNavigate('discovery')}>Explore discovery ↗</button>
                </>
              ) : (
                <p>
                  Revenue and processing cost unavailable. Connect verified statements and metered usage to
                  report spend.
                </p>
              )}
            </section>
          ))}
      </div>
    </div>
  );
}
