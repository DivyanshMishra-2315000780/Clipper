import { useState, useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { client, ApiError } from './client';

export default function Performance({
  wid,
  aid,
  zone,
  expire,
}: {
  wid: string;
  aid: string;
  zone: string;
  expire: () => void;
}) {
  const [post, select] = useState('');
  const [from, since] = useState('');
  const [point, inspect] = useState('');
  const report = useQuery({
    queryKey: ['performance', wid, aid],
    refetchInterval: 60000,
    queryFn: async ({ signal }) => {
      const result = await client.GET('/api/v1/workspaces/{wid}/accounts/{aid}/performance', {
        signal,
        params: { path: { wid, aid } },
      });
      if (!result.data) throw Error('No response');
      return result.data;
    },
  });
  useEffect(() => {
    if (report.error instanceof ApiError && report.error.status === 401) expire();
  }, [report.error, expire]);
  if (report.isPending) return <p role="status">Reading observations…</p>;
  if (report.error)
    return (
      <p role="alert">
        Account data unavailable. <button onClick={() => report.refetch()}>Refresh report</button>
      </p>
    );
  const { observations, statements } = report.data;
  const ids = Array.from(new Set(observations.map((v) => v.remote_id)));
  const current = ids.includes(post) ? post : ids[0];
  const rows = observations
    .filter((v) => v.remote_id === current && (!from || Date.parse(v.observed_at) >= Date.parse(from)))
    .reverse();
  const max = Math.max(1, ...rows.map((v) => v.views ?? 0));
  const active = rows.find((v) => v.observed_at === point) || rows[rows.length - 1];
  const format = (v: number | null) => (v == null ? 'Unavailable' : v.toLocaleString());
  const download = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(rows, null, 2)], { type: 'application/json' }));
    a.download = 'observations.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  return (
    <div className="report">
      <h3>Account performance</h3>
      {!observations.length ? (
        <p>No observations for this account yet.</p>
      ) : (
        <>
          <p>Latest 250 observations for this destination. Each bar is one cumulative view count.</p>
          <div className="actions">
            <label>
              Video{' '}
              <select value={current} onChange={(e) => select(e.target.value)}>
                {ids.map((i) => (
                  <option key={i}>{i}</option>
                ))}
              </select>
            </label>
            <label>
              From (UTC) <input type="date" value={from} onChange={(e) => since(e.target.value)} />
            </label>
            <button disabled={!rows.length} onClick={download}>
              Export observations
            </button>
          </div>
          {active ? (
            <>
              <div className="sample-chart">
                {rows.map((row) => (
                  <button
                    key={row.observed_at}
                    onFocus={() => inspect(row.observed_at)}
                    onMouseEnter={() => inspect(row.observed_at)}
                    onClick={() => inspect(row.observed_at)}
                    aria-pressed={row === active}
                    aria-label={row.observed_at + ' views ' + format(row.views)}
                  >
                    <i
                      style={{
                        height: row.views === null ? '0%' : Math.max(1, (100 * row.views) / max) + '%',
                      }}
                    />
                  </button>
                ))}
              </div>
              <p>
                {new Date(active.observed_at).toLocaleString(undefined, { timeZone: zone })} · {zone}
              </p>
              <div className="actions">
                <span>Views {format(active.views)}</span>
                <span>Likes {format(active.likes)}</span>
                <span>Comments {format(active.comments)}</span>
              </div>
            </>
          ) : (
            <p>No observations in this period.</p>
          )}
        </>
      )}
      {statements !== null && (
        <>
          <h3>Revenue statements</h3>
          {statements.length ? (
            statements.map((v, i) => (
              <p key={i}>
                {v.period} · {v.kind} · {v.amount} {v.currency} · revision {v.revision}
              </p>
            ))
          ) : (
            <p>Revenue unavailable. No statements imported.</p>
          )}
        </>
      )}
    </div>
  );
}
