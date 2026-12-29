import { useId, useState } from 'react';
export function Observations({ metrics, compact = false }: { metrics: any[]; compact?: boolean }) {
  const [metric, choose] = useState('views'),
    [index, pick] = useState(-1),
    [group, by] = useState('content_id');
  const [view, selectView] = useState('Overview');
  const id = useId().replace(/:/g, '');
  const points = metrics.slice(0, 40).reverse();
  const keys: Record<string, string> = {
    views: 'Views',
    likes: 'Likes',
    comments: 'Comments',
    shares: 'Shares',
    saves: 'Saves',
    retention_pct: 'Retention %',
  };
  const max = metric === 'retention_pct' ? 100 : Math.max(1, ...points.map((p) => p[metric] ?? 0));
  const found = points.some((p) => p[metric] != null);
  const chosen = points[index] || points[points.length - 1];
  const x = (n: number) => (points.length === 1 ? 300 : 15 + (n * 570) / (points.length - 1)),
    y = (v: number) => 165 - (143 * v) / max;
  const d = points
    .map((p, i) =>
      p[metric] == null ? '' : (!i || points[i - 1][metric] == null ? 'M' : 'L') + x(i) + ' ' + y(p[metric]),
    )
    .join(' ');
  const stamp = points[points.length - 1]?.recorded_at;
  const end = Date.parse(stamp);
  const weeks = [0, 1].map((n) => {
    const values = metrics
      .filter((row) => {
        const days = (end - Date.parse(row.recorded_at)) / 86400000;
        return days >= n * 7 && days < (n + 1) * 7 && Number.isFinite(row[metric]);
      })
      .map((row) => row[metric] as number);
    return values.length
      ? (values.reduce((a, b) => a + b, 0) / values.length).toLocaleString(undefined, {
          maximumFractionDigits: 2,
        }) +
          ' (' +
          values.length +
          ')'
      : 'Unavailable';
  });
  return (
    <section className="v-plot">
      {!compact && (
        <>
          <div className="v-tools" role="group" aria-label="Analysis views">
            {['Overview', 'Content', 'Channels', 'Retention', 'Recommendations'].map((k) => (
              <button
                key={k}
                aria-pressed={k === view}
                onClick={() => {
                  selectView(k);
                  choose(k === 'Retention' ? 'retention_pct' : 'views');
                  by(k === 'Channels' ? 'platform' : 'content_id');
                  pick(-1);
                }}
              >
                {k}
              </button>
            ))}
          </div>
          {view === 'Channels' && (
            <p>Grouped by platform. Verified per-account observations live in the publishing workspace.</p>
          )}
          {view === 'Recommendations' && (
            <p>
              {!points.length || points.some((p) => p.data_source === 'Example')
                ? 'Connect verified observations to review coverage.'
                : points.some((p) => p.retention_pct == null)
                  ? 'Retention is missing for ' +
                    points.filter((p) => p.retention_pct == null).length +
                    ' loaded observations. Check data access before comparing edits.'
                  : 'Review retention alongside the content table before planning a controlled experiment.'}
            </p>
          )}
        </>
      )}
      <div className="v-tools">
        <h3>{compact ? 'Recent performance' : 'Performance over observations'}</h3>
        <select aria-label="Performance metric" value={metric} onChange={(e) => choose(e.target.value)}>
          {Object.keys(keys).map((k) => (
            <option key={k} value={k}>
              {keys[k]}
            </option>
          ))}
        </select>
      </div>
      {found ? (
        <>
          <div className="v-reading">
            <b>{chosen[metric]?.toLocaleString() ?? 'Unavailable'}</b> {keys[metric]} · {chosen.content_id} ·{' '}
            {chosen.recorded_at}
          </div>
          <div className="v-curve">
            <svg viewBox="0 0 600 175" preserveAspectRatio="none" aria-hidden="true">
              <defs>
                <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
                  <stop stopColor="currentColor" stopOpacity=".24" />
                  <stop offset="1" stopColor="currentColor" stopOpacity="0" />
                </linearGradient>
              </defs>
              {[22, 70, 118, 165].map((a) => (
                <line
                  key={a}
                  x1="0"
                  x2="600"
                  y1={a}
                  y2={a}
                  stroke="currentColor"
                  strokeOpacity=".17"
                  strokeDasharray="3 6"
                />
              ))}
              {points.every((p) => p[metric] != null) && (
                <path d={d + 'L585 175L15 175Z'} fill={'url(#' + id + ')'} />
              )}
              <path
                d={d}
                fill="none"
                stroke="currentColor"
                strokeWidth="3"
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
            </svg>
            {points.map(
              (p, i) =>
                p[metric] != null && (
                  <button
                    key={p.id || i}
                    style={{ left: x(i) / 6 + '%', top: y(p[metric]) / 1.75 + '%' }}
                    aria-pressed={p === chosen}
                    aria-label={p.content_id + ' · ' + p[metric] + ' ' + keys[metric]}
                    title={p.platform + ' · ' + p.content_id + ' · ' + p[metric]}
                    onClick={() => pick(i)}
                    onFocus={() => pick(i)}
                    onMouseEnter={() => pick(i)}
                  />
                ),
            )}
          </div>
          <small>
            {chosen.data_source === 'Example' ? 'Illustrative data · ' : ''}Last observation · {stamp}
          </small>
        </>
      ) : (
        <p className="v-message">
          {!points.length
            ? 'No observations yet. Record post metrics or sync an authorized YouTube account.'
            : 'This metric was not supplied for these observations.'}
        </p>
      )}
      {!compact && (
        <>
          <p>
            Each point is one reported value for a post, ordered by observation. Gaps mean unavailable.
            Retention is a reported average per observation.
          </p>
          {!!points.length && (
            <details key={view} open={view === 'Content' || view === 'Channels'}>
              <summary>Compare content, topics and editing styles</summary>
              {Number.isFinite(end) && chosen.data_source !== 'Example' && (
                <p>
                  Average {keys[metric].toLowerCase()} per observation through {stamp} (sample counts in
                  parentheses). Latest seven days — {weeks[0]}. Previous seven days — {weeks[1]}. Includes
                  only loaded, filtered observations.
                </p>
              )}
              <select aria-label="Compare by" value={group} onChange={(ev) => by(ev.target.value)}>
                <option value="content_id">Post</option>
                <option value="platform">Platform</option>
                <option value="topic_category">Topic</option>
                <option value="editing_style">Editing style</option>
              </select>
              <div className="v-table">
                <table>
                  <thead>
                    <tr>
                      <th>Group</th>
                      <th>Recorded</th>
                      {Object.values(keys).map((v) => (
                        <th key={v}>{v}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {points
                      .slice()
                      .sort((a, b) => (a[group] || '').localeCompare(b[group] || ''))
                      .map((p, i) => (
                        <tr key={p.id || i}>
                          <td>{p[group] || 'Unavailable'}</td>
                          <td>{p.recorded_at}</td>
                          {Object.keys(keys).map((k) => (
                            <td key={k}>{p[k] ?? '—'}</td>
                          ))}
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
          <details>
            <summary>Audience, revenue, processing costs and experiments</summary>
            <p>
              Revenue requires authorized statements in the account workspace. Processing costs need metered
              usage and rates. Neither is recorded by this local library. Per-second audience data and
              publishing times are unavailable here. No controlled experiment results have been recorded.
            </p>
          </details>
        </>
      )}
    </section>
  );
}
