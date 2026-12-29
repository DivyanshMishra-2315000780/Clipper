import { Fragment } from 'react';
import type { components } from './schema';
type Operations = components['schemas']['Operations'];
type Command = components['schemas']['Command'];
export function localDay(instant: string, zone: string) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: zone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date(instant));
  return ['year', 'month', 'day'].map((k) => parts.find((p) => p.type === k)?.value).join('-');
}
export default function Calendar({
  wid,
  data,
  period,
  first,
  go,
  write,
  send,
}: {
  wid: string;
  data: Operations;
  period: string;
  first: string;
  go: (date: string, view: string) => void;
  write: boolean;
  send: (cmd: Command) => void;
}) {
  const start = new Date(first + 'T12:00:00Z');
  const month = period === 'Month',
    day = period === 'Day';
  if (month) start.setUTCDate(1);
  function iso(offset: number) {
    const d = new Date(start);
    d.setUTCDate(d.getUTCDate() + offset);
    return d.toISOString().slice(0, 10);
  }
  const shift = (n: number) => {
    const v = new Date(start);
    if (month) v.setUTCMonth(v.getUTCMonth() + n);
    else v.setUTCDate(v.getUTCDate() + n * (day ? 1 : 7));
    go(v.toISOString().slice(0, 10), period);
  };
  const count = month
    ? new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0)).getUTCDate()
    : day
      ? 1
      : 7;
  const dates = Array.from({ length: count }, (_, i) => iso(i));
  const channels = data.accounts.map((a, n) => ({
    ...a,
    hue: { '--hue': (255 + n * 113) % 360 } as React.CSSProperties,
    entries: data.jobs
      .filter(
        (j) =>
          j.account_id === a.id && !['cancelled', 'completed', 'confirmed', 'published'].includes(j.status),
      )
      .map((j) => ({ ...j, date: localDay(j.due_at, a.timezone) })),
  }));
  const eligible = (j: Operations['jobs'][number]) =>
    write &&
    j.kind === 'publish' &&
    ['draft', 'awaiting_approval', 'scheduled', 'held', 'retry_wait'].includes(j.status);
  return (
    <section className="calendar-board" aria-label={period + ' schedule'}>
      <div className="actions">
        <button aria-label="Previous period" onClick={() => shift(-1)}>
          ‹
        </button>
        <h3>
          {start.toLocaleDateString(undefined, {
            month: 'long',
            year: 'numeric',
            timeZone: 'UTC',
            day: month ? undefined : 'numeric',
          })}
        </h3>
        <button aria-label="Next period" onClick={() => shift(1)}>
          ›
        </button>
        <button onClick={() => go(localDay(data.now, data.timezone), period)}>Today</button>
      </div>
      <div className="cal-keys">
        {channels.map((a) => (
          <span key={a.id} style={a.hue}>
            {a.label || a.external_id} · {a.timezone}
          </span>
        ))}
      </div>
      <div className="cal-scroll">
        {month ? (
          <div className="cal-month">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((n) => (
              <small key={n}>{n}</small>
            ))}
            {dates.map((d, i) => (
              <button
                key={d}
                style={{ gridColumnStart: i ? undefined : ((start.getUTCDay() + 6) % 7) + 1 }}
                aria-current={d === first ? 'date' : undefined}
                onClick={() => go(d, 'Day')}
              >
                <b>{i + 1}</b>
                {channels.map((a) => {
                  const jobs = a.entries.filter((x) => x.date === d);
                  return jobs.length ? (
                    <span key={a.id} style={a.hue}>
                      {jobs.length} · {a.label || a.external_id}
                    </span>
                  ) : null;
                })}
              </button>
            ))}
          </div>
        ) : (
          <div
            className="cal-week"
            style={{
              gridTemplateColumns: 'minmax(120px,1.25fr) repeat(' + (day ? 4 : 7) + ',minmax(94px,1fr))',
            }}
          >
            <small>Channel time</small>
            {(day ? ['00–06', '06–12', '12–18', '18–24'] : dates).map((s) =>
              day ? (
                <b key={s}>{s}</b>
              ) : (
                <button key={s} onClick={() => go(s, 'Day')}>
                  {new Date(s).toLocaleDateString(undefined, {
                    weekday: 'short',
                    day: 'numeric',
                    timeZone: 'UTC',
                  })}
                </button>
              ),
            )}
            {channels.map((a) => {
              const local = (t: string) =>
                new Date(t).toLocaleTimeString('en-GB', {
                  timeZone: a.timezone,
                  hour: '2-digit',
                  minute: '2-digit',
                  hourCycle: 'h23',
                });
              const match = (t: string, i: number) =>
                localDay(t, a.timezone) === dates[day ? 0 : i] &&
                (!day || Math.floor(+local(t).slice(0, 2) / 6) === i);
              return (
                <Fragment key={a.id}>
                  <strong style={a.hue}>
                    {a.label || a.external_id}
                    <small>{a.paused ? 'Paused' : a.rules.mode}</small>
                  </strong>
                  {Array.from({ length: day ? 4 : 7 }, (_, i) => (
                    <div key={i} style={a.hue}>
                      {a.entries
                        .filter((j) => match(j.due_at, i))
                        .map((j) => (
                          <span
                            key={j.id}
                            draggable={eligible(j)}
                            onDragStart={(ev) => ev.dataTransfer.setData('application/x-clipper-job', j.id)}
                          >
                            {data.previews && j.asset_id && (
                              <img
                                loading="lazy"
                                alt=""
                                style={{
                                  display: 'block',
                                  maxWidth: '100%',
                                  height: 56,
                                  objectFit: 'cover',
                                  borderRadius: 5,
                                }}
                                src={
                                  '/api/v1/workspaces/' +
                                  wid +
                                  '/assets/' +
                                  j.asset_id +
                                  '/preview?poster=true'
                                }
                                onError={(e) => (e.currentTarget.hidden = true)}
                              />
                            )}
                            {local(j.due_at)}
                            <b>{j.title || j.kind}</b>
                            {j.status.replace(/_/g, ' ')}
                            {j.attempt > 1 && <small>Attempt {j.attempt}</small>}
                            {j.reason && <small>{j.reason}</small>}
                            {j.progress > 0 && <progress max={100} value={j.progress} />}
                          </span>
                        ))}
                      {write &&
                        a.week
                          .filter((t) => match(t, i))
                          .map((t) => (
                            <small
                              key={t}
                              className="drop-slot"
                              onDragOver={(ev) => ev.preventDefault()}
                              onDrop={(ev) => {
                                ev.preventDefault();
                                const job = a.entries.find(
                                  (j) => j.id === ev.dataTransfer.getData('application/x-clipper-job'),
                                );
                                if (
                                  job &&
                                  eligible(job) &&
                                  confirm(
                                    'Move to ' +
                                      localDay(t, a.timezone) +
                                      ' ' +
                                      local(t) +
                                      ' ' +
                                      a.timezone +
                                      ' and request approval?',
                                  )
                                )
                                  send({ action: 'reschedule', target: job.id, due_at: t });
                              }}
                            >
                              ＋ {local(t)}
                            </small>
                          ))}
                    </div>
                  ))}
                </Fragment>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
