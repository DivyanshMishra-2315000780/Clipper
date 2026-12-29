import Folders from './Folders';
import Calendar, { localDay } from './Calendar';
import './calendar.css';
import Batch from './Batch';
import Performance from './Performance';
import { useState, useEffect, FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { CalendarDays, CircleStop, Radio, RefreshCw } from 'lucide-react';
import { ApiError, client, Workspace } from './client';
import type { components } from './schema';

type Lane = components['schemas']['Lane'];
type Rules = Lane['rules'];
type Task = components['schemas']['Task'];
type Command = components['schemas']['Command'];
type Operations = components['schemas']['Operations'];
const fmt = (value: string | null, zone: string) =>
  value
    ? new Date(value).toLocaleString(undefined, {
        timeZone: zone,
        weekday: 'short',
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    : 'None';
const csv = (s: string) =>
  s
    .split(',')
    .map((v) => v.trim())
    .filter(Boolean);
const editable = ['draft', 'awaiting_approval', 'scheduled', 'held', 'retry_wait'];

function Preferences({ lane, save }: { lane: Lane; save: (timezone: string, rules: Rules) => void }) {
  const r = lane.rules;
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const val = (name: string) => String(data.get(name) ?? '').trim();
    const rules = {
      ...r,
      mode: val('mode') as Rules['mode'],
      weekdays: data.getAll('day').map(Number),
      slots: csv(val('slots')),
      quiet: val('begin') || val('end') ? ([val('begin'), val('end')] as [string, string]) : null,
    };
    for (const k of ['niches', 'languages', 'sources', 'creators'] as const) rules[k] = csv(val(k));
    for (const k of ['preset', 'brand', 'audience'] as const) rules[k] = val(k);
    for (const k of numbers) rules[k] = Number(val(k));
    save(val('timezone'), rules);
  };
  const numbers = [
    'daily_cap',
    'spacing_minutes',
    'grace_minutes',
    'priority',
    'min_seconds',
    'max_seconds',
    'min_score',
    'daily_budget_micros',
    'repetition_days',
  ] as const;
  return (
    <form className="settings-grid" onSubmit={submit}>
      <h3 className="wide">Approval and local schedule</h3>
      <label>
        Mode
        <select name="mode" defaultValue={r.mode}>
          <option value="manual">Manual draft</option>
          <option value="approval">Approval required</option>
          <option value="policy">Policy authorized</option>
        </select>
      </label>
      <label>
        IANA timezone
        <input name="timezone" required defaultValue={lane.timezone} />
      </label>
      <label>
        Slots (HH:mm, comma separated)
        <input name="slots" defaultValue={r.slots.map((s) => s.slice(0, 5)).join(', ')} />
      </label>
      <label>
        Quiet from
        <input name="begin" type="time" defaultValue={r.quiet?.[0]?.slice(0, 5)} />
      </label>
      <label>
        Quiet until
        <input name="end" type="time" defaultValue={r.quiet?.[1]?.slice(0, 5)} />
      </label>
      <fieldset>
        <legend>Posting days</legend>
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d, i) => (
          <label key={d}>
            <input type="checkbox" name="day" value={i} defaultChecked={r.weekdays.includes(i)} />
            {d}
          </label>
        ))}
      </fieldset>
      <details className="wide rule-fold" open>
        <summary>Editorial preferences and permissions</summary>
        <div className="settings-grid">
          {(['niches', 'languages', 'sources', 'creators', 'preset', 'brand', 'audience'] as const).map(
            (k) => (
              <label key={k}>
                {k === 'sources' ? 'Source allowlist' : k[0].toUpperCase() + k.slice(1)}
                <input
                  name={k}
                  defaultValue={Array.isArray(r[k]) ? (r[k] as string[]).join(', ') : r[k]}
                  placeholder={Array.isArray(r[k]) ? 'Comma separated' : ''}
                />
              </label>
            ),
          )}
        </div>
      </details>
      <details
        className="wide rule-fold"
        onInvalidCapture={(ev) => {
          ev.currentTarget.open = true;
        }}
      >
        <summary>Delivery limits, quality and budget</summary>
        <div className="settings-grid">
          {numbers.map((k) => (
            <label key={k}>
              {k.split('_').join(' ')}
              <input name={k} type="number" min="0" required defaultValue={r[k]} />
            </label>
          ))}
        </div>
      </details>
      <div className="wide">
        <p>
          Saving a new version invalidates prior approvals. Policy mode requires sources, niches and slots.
          Worldwide derivative rights and recorded quality checks are required.
        </p>
        <button className="primary">Save rules</button>
      </div>
    </form>
  );
}

function Job({
  job,
  lane,
  write,
  send,
}: {
  job: Task;
  lane: Lane;
  write: boolean;
  send: (body: Command) => void;
}) {
  const [at, setAt] = useState('');
  const state = job.status;
  return (
    <div
      className="delivery"
      draggable={write && job.kind === 'publish' && editable.includes(state)}
      onDragStart={(e) => e.dataTransfer.setData('application/x-clipper-job', job.id)}
    >
      <div>
        <strong>{job.title || job.kind}</strong> <small>{fmt(job.due_at, lane.timezone)}</small>
      </div>
      <div className="actions">
        <span className={job.reason ? 'warning' : 'accent'}>{state.split('_').join(' ')}</span>
        {job.actual_visibility && <small>{job.actual_visibility}</small>}
        {job.remote_id && <code>{job.remote_id}</code>}
        <small>Attempt {job.attempt}</small>
      </div>
      {['claimed', 'transferring', 'processing'].includes(state) && (
        <div className="actions">
          <progress max={100} value={job.progress} aria-label="Upload progress" />
          {job.progress}%
        </div>
      )}
      {job.reason && (
        <p>
          {job.reason} {state === 'retry_wait' && fmt(job.run_at, lane.timezone)}
        </p>
      )}
      {state === 'unknown' && (
        <p>Review the provider receipt before retrying. Automatic replay is blocked.</p>
      )}
      {job.kind === 'publish' && write && (
        <div className="actions">
          {['draft', 'awaiting_approval', 'held'].includes(state) && (
            <button onClick={() => send({ action: 'approve', target: job.id })}>Approve private</button>
          )}
          {editable.includes(state) && (
            <>
              <input
                aria-label="Reschedule in browser timezone"
                type="datetime-local"
                value={at}
                onChange={(e) => setAt(e.target.value)}
              />
              <button
                disabled={!at}
                onClick={() =>
                  send({ action: 'reschedule', target: job.id, due_at: new Date(at).toISOString() })
                }
              >
                Reschedule
              </button>
            </>
          )}
          {[...editable, 'claimed', 'transferring'].includes(state) && (
            <button onClick={() => send({ action: 'cancel', target: job.id })}>Cancel</button>
          )}
        </div>
      )}
    </div>
  );
}

export default function Distribution({
  workspace,
  selected,
  expire,
}: {
  workspace: Workspace;
  selected?: string;
  expire: () => void;
}) {
  const wid = workspace.id;
  const cache = useQueryClient();
  const admin = ['owner', 'administrator'].includes(workspace.role);
  const write = admin || workspace.role === 'publisher';
  const [period, periodSet] = useState('Queue');
  const [date, daySet] = useState('');
  const [tab, setTab] = useState('Calendar');
  const [asset, setAsset] = useState('');
  const [when, setWhen] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setError('');
    setNotice('');
    setAsset('');
    setWhen('');
  }, [selected]);
  const ops = useQuery({
    queryKey: ['operations', wid],
    queryFn: async ({ signal }) => {
      const result = await client.GET('/api/v1/workspaces/{wid}/operations', {
        signal,
        params: { path: { wid } },
      });
      if (!result.data) throw new Error('Missing operations response');
      const data = result.data;
      const accounts = data.accounts.map((a): Lane => {
        const quiet = a.rules.quiet;
        if (quiet && quiet.length !== 2) throw new Error('Invalid quiet hours');
        return { ...a, rules: { ...a.rules, quiet: quiet ? [quiet[0], quiet[1]] : null } };
      });
      return { ...data, accounts };
    },
    refetchInterval: (q) => (q.state.data?.stats.active ? 2000 : 20000),
  });
  useEffect(() => {
    if (ops.error instanceof ApiError && ops.error.status === 401) expire();
  }, [ops.error, expire]);
  if (ops.isPending) return <p role="status">Checking delivery status...</p>;
  if (ops.error || !ops.data)
    return (
      <section className="panel delivery-panel" role="alert">
        Delivery status unavailable. <button onClick={() => ops.refetch()}>Retry</button>
      </section>
    );
  const data: Operations = ops.data;
  const first = date || localDay(data.now, data.timezone);
  const last = new Date(first + 'T00:00:00Z');
  last.setUTCDate(last.getUTCDate() + 6);
  const inRange = (instant: string, zone: string) => {
    if (period === 'Queue' || tab !== 'Calendar') return true;
    const value = localDay(instant, zone);
    return period === 'Month'
      ? value.startsWith(first.slice(0, 7))
      : period === 'Day'
        ? value === first
        : value >= first && value <= last.toISOString().slice(0, 10);
  };
  const lane = data.accounts.find((a) => a.id === selected);
  const base = '/api/v1/workspaces/' + wid;
  const perform = async (run: () => Promise<string>, urgent = false) => {
    if (busy && !urgent) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      setNotice(await run());
      await Promise.all([ops.refetch(), cache.invalidateQueries({ queryKey: ['accounts', wid] })]);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) expire();
      setError(e instanceof Error ? e.message : 'Request failed. Refresh the workspace.');
    } finally {
      setBusy(false);
    }
  };
  const send = (body: Command) =>
    perform(
      async () => {
        await client.POST('/api/v1/workspaces/{wid}/commands', {
          body,
          params: { path: { wid }, header: { 'idempotency-key': crypto.randomUUID() } },
        });
        return body.action === 'sync' ? 'Sync queued.' : 'Workspace updated.';
      },
      body.action === 'stop' || body.action === 'pause',
    );
  const schedule = (preview: boolean) =>
    perform(async () => {
      if (!lane || !asset) throw new Error('Choose a destination and an asset.');
      const body = {
        account_id: lane.id,
        asset_id: asset,
        due_at: when ? new Date(when).toISOString() : new Date().toISOString(),
        occurrence_key: crypto.randomUUID(),
      };
      if (preview) {
        const res = await client.POST('/api/v1/workspaces/{wid}/rules/preview', {
          body,
          params: { path: { wid } },
        });
        const result = res.data as { eligible: boolean; reasons: string[] };
        return result.eligible ? 'Eligible for a private queue entry.' : result.reasons.join(' · ');
      }
      const res = await client.POST('/api/v1/workspaces/{wid}/deliveries/batch', {
        body: { items: [body] },
        params: { path: { wid }, header: { 'idempotency-key': crypto.randomUUID() } },
      });
      const [job] = res.data as { id?: string; error?: string }[];
      if (job.error) throw new Error(job.error);
      setTab('Calendar');
      return 'Private delivery recorded.';
    });
  return (
    <section className="panel delivery-panel" aria-busy={busy}>
      <div className="actions">
        <h2>Publishing</h2>
        <span className="spacer" />
        <button aria-label="Refresh delivery status" onClick={() => ops.refetch()}>
          <RefreshCw size={16} />
        </button>
        {data.stopped && admin && !data.drill && (
          <button onClick={() => send({ action: 'restart' })}>Resume workspace</button>
        )}
        {!data.stopped && write && (
          <button className="stop" onClick={() => send({ action: 'stop' })}>
            <CircleStop size={16} />
            Emergency stop
          </button>
        )}
      </div>
      <p className="warning">
        {data.stopped || data.drill ? 'Workspace stopped. ' : ''}External transfers are disabled.
      </p>
      <div className="actions">
        {admin && data.google && (
          <form method="post" action={base + '/connections/youtube/start'}>
            <button>Connect YouTube</button>
          </form>
        )}
        {!data.google && admin && <small>YouTube OAuth is not configured.</small>}
        {lane && (
          <>
            {write && (!lane.paused || admin) && (
              <button
                disabled={lane.paused && lane.state !== 'connected'}
                onClick={() => send({ action: lane.paused ? 'resume' : 'pause', target: lane.id })}
              >
                {lane.paused ? 'Resume account' : 'Pause account'}
              </button>
            )}
            {admin && data.google && lane.provider === 'youtube' && (
              <form method="post" action={base + '/connections/youtube/start?reconnect=' + lane.id}>
                <button>Reconnect</button>
              </form>
            )}
            {admin && lane.state === 'connected' && (
              <button
                onClick={() => {
                  if (window.confirm('Disconnect this destination and pause its queue?'))
                    send({ action: 'disconnect', target: lane.id });
                }}
              >
                Disconnect
              </button>
            )}
            {write && lane.state === 'connected' && data.google && lane.provider === 'youtube' && (
              <button onClick={() => send({ action: 'sync', target: lane.id })}>Sync statistics</button>
            )}
          </>
        )}
      </div>
      {lane && (
        <div className="health">
          {lane.avatar && /^https:\/\/yt3\.(ggpht|googleusercontent)\.com\//.test(lane.avatar) && (
            <img width={36} height={36} alt="" src={lane.avatar} referrerPolicy="no-referrer" />
          )}
          <strong>{lane.label || lane.external_id}</strong> · {lane.rules.mode} · {lane.pending} pending
          <p>
            Last sync {fmt(lane.last_sync, lane.timezone)} · Token expiry{' '}
            {fmt(lane.expires_at, lane.timezone)}
          </p>
          <p>Scopes {lane.scopes?.map((s) => s.split('/').pop()).join(', ') || 'unavailable'}</p>
          {lane.error_code && <p className="warning">{lane.error_code}</p>}
        </div>
      )}
      <div className="actions" aria-label="Publishing views">
        {[
          'Calendar',
          'Schedule',
          ...(write ? ['Batch'] : []),
          'Rules',
          'History',
          'Collections',
          'Monitoring',
          ...(workspace.role === 'editor' ? [] : ['Performance']),
        ].map((name) => (
          <button
            key={name}
            aria-pressed={tab === name}
            onClick={() => {
              setTab(name);
              setNotice('');
              setError('');
            }}
          >
            {name}
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
      {notice && (
        <p className="accent" role="status">
          {notice}
        </p>
      )}
      {tab === 'Collections' ? (
        <Folders key={wid} wid={wid} data={data} edit={admin || workspace.role === 'editor'} />
      ) : tab === 'Batch' && write ? (
        <Batch wid={wid} data={data} refresh={ops.refetch} expire={expire} />
      ) : tab === 'Monitoring' ? (
        <div className="lanes">
          {Object.entries(data.stats).map(([key, n]) => (
            <div key={key} className="lane">
              <span className="overline">{key === 'lag' ? 'Oldest due (s)' : key}</span>
              <h2>{Math.round(n)}</h2>
            </div>
          ))}
        </div>
      ) : tab === 'Calendar' || tab === 'History' ? (
        <>
          {tab === 'Calendar' && (
            <div className="actions">
              {['Queue', 'Day', 'Week', 'Month'].map((t) => (
                <button key={t} aria-pressed={t === period} onClick={() => periodSet(t)}>
                  {t}
                </button>
              ))}
              {period !== 'Queue' && (
                <input
                  aria-label="Calendar start"
                  type="date"
                  required
                  min="1900-01-01"
                  max="9998-12-31"
                  value={first}
                  onChange={(e) => {
                    if (e.target.validity.valid) daySet(e.target.value);
                  }}
                />
              )}
            </div>
          )}
          <p>
            Times use each account’s timezone. Reschedule inputs use{' '}
            {Intl.DateTimeFormat().resolvedOptions().timeZone}.
          </p>
          {tab === 'Calendar' && period !== 'Queue' && (
            <Calendar
              wid={wid}
              data={data}
              write={write}
              send={send}
              period={period}
              first={first}
              go={(date, p) => {
                daySet(date);
                periodSet(p);
              }}
            />
          )}
          <div className="lanes">
            {data.accounts.map((a) => {
              const rows = data.jobs.filter(
                (j) =>
                  j.account_id === a.id &&
                  inRange(j.due_at, a.timezone) &&
                  (tab === 'History' ||
                    !['completed', 'confirmed', 'published', 'cancelled'].includes(j.status)),
              );
              if (tab === 'Calendar') rows.sort((x, y) => Date.parse(x.due_at) - Date.parse(y.due_at));
              return (
                <article className="lane" key={a.id}>
                  <div className="actions">
                    <Radio size={16} />
                    <strong>{a.label || a.external_id}</strong>
                  </div>
                  <small>
                    {a.provider} · {a.timezone} ·{' '}
                    {a.paused
                      ? 'Paused'
                      : data.stopped || data.drill
                        ? 'Workspace stopped'
                        : a.provider_stopped
                          ? 'Provider held'
                          : 'Enabled'}
                  </small>
                  <p>Next {fmt(a.next_due, a.timezone)}</p>
                  {tab === 'Calendar' && (
                    <details>
                      <summary>Next seven days</summary>
                      {write && a.week.length > 0 && (
                        <small>Drop a queued item on a slot or use its reschedule field.</small>
                      )}
                      {a.week.length ? (
                        a.week.map((t) => (
                          <p
                            key={t}
                            className="drop-slot"
                            onDragOver={(e) => e.preventDefault()}
                            onDrop={(e) => {
                              e.preventDefault();
                              const job = rows.find(
                                (j) => j.id === e.dataTransfer.getData('application/x-clipper-job'),
                              );
                              if (
                                write &&
                                job?.kind === 'publish' &&
                                editable.includes(job.status) &&
                                window.confirm('Move to ' + fmt(t, a.timezone) + ' and request approval?')
                              )
                                send({ action: 'reschedule', target: job.id, due_at: t });
                            }}
                          >
                            {fmt(t, a.timezone)}
                          </p>
                        ))
                      ) : (
                        <p>No recurring slots configured.</p>
                      )}
                    </details>
                  )}
                  {rows.length === 0 ? (
                    <p>No matching jobs.</p>
                  ) : (
                    rows.map((job) => <Job key={job.id} job={job} lane={a} send={send} write={write} />)
                  )}
                </article>
              );
            })}
          </div>
          <small>Showing up to 250 recent and active jobs across this workspace.</small>
        </>
      ) : !lane ? (
        <p>Choose a destination first.</p>
      ) : tab === 'Performance' ? (
        <Performance key={lane.id} wid={wid} aid={lane.id} zone={lane.timezone} expire={expire} />
      ) : tab === 'Rules' ? (
        admin ? (
          <Preferences
            key={lane.id + lane.rule_version}
            lane={lane}
            save={(timezone, rules) =>
              perform(async () => {
                await client.PATCH('/api/v1/workspaces/{wid}/accounts/{aid}/rules', {
                  body: { timezone, rules },
                  params: {
                    path: { wid, aid: lane.id },
                    header: { 'if-match': lane.rule_version, 'idempotency-key': crypto.randomUUID() },
                  },
                });
                return 'Rules saved.';
              })
            }
          />
        ) : (
          <p>Only an owner or administrator can change rules.</p>
        )
      ) : (
        <div className="settings-grid">
          <label>
            Verified render
            <select value={asset} onChange={(e) => setAsset(e.target.value)}>
              <option value="">Select an asset</option>
              {data.assets.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.title}
                </option>
              ))}
            </select>
          </label>
          <label>
            Browser time · blank for now
            <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
          </label>
          <div className="actions wide">
            <button disabled={!asset || busy} onClick={() => schedule(true)}>
              Check eligibility
            </button>
            {write && (
              <button className="primary" disabled={!asset || busy} onClick={() => schedule(false)}>
                <CalendarDays size={16} />
                Queue private
              </button>
            )}
            {admin && asset && (
              <button
                onClick={() => {
                  if (window.confirm('Revoke rights for this render across all destinations?'))
                    send({ action: 'revoke', target: asset });
                }}
              >
                Revoke rights
              </button>
            )}
          </div>
          {!data.assets.length && (
            <p className="wide">
              No registered renders. An authorized renderer must supply media, license evidence and a quality
              report.
            </p>
          )}
        </div>
      )}
    </section>
  );
}
