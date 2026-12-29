import './resource.css';
import { useState, useEffect } from 'react';
const modes = {
  responsive: 'Maximum responsiveness',
  balanced: 'Balanced',
  throughput: 'Maximum rendering throughput',
  custom: 'Custom',
};
type Settings = { mode: keyof typeof modes; encode: number; inference: number; parallel: number };
export function Budget() {
  const [draft, change] = useState<Settings>(),
    [label, status] = useState('');
  async function load(save?: Settings) {
    try {
      const res = await fetch(
        '/api/system/media-budget',
        save
          ? { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify(save) }
          : undefined,
      );
      if (!res.ok) throw Error();
      const data = await res.json();
      change(data.settings);
      const [v, a, p] = data.effective;
      status(
        (save ? 'Saved. ' : '') +
          v +
          ' encoder threads · ' +
          a +
          ' inference threads · ' +
          p +
          ' parallel media jobs',
      );
    } catch {
      status('Media budget unavailable. Check thread limits and try again.');
    }
  }
  useEffect(() => {
    load();
  }, []);
  return (
    <section className="production-budget">
      <div>
        <small>Studio resources</small>
        <h2>Background processing</h2>
        <p aria-live="polite">{label}</p>
      </div>
      {draft && (
        <>
          <select
            aria-label="Resource mode"
            value={draft.mode}
            onChange={(ev) => change({ ...draft, mode: ev.target.value as Settings['mode'] })}
          >
            {Object.entries(modes).map(([k, v]) => (
              <option value={k} key={k}>
                {v}
              </option>
            ))}
          </select>
          {draft.mode === 'custom' &&
            (['encode', 'inference', 'parallel'] as const).map((k, i) => (
              <label key={k}>
                {['Encoder threads', 'Speech threads', 'Parallel tasks'][i]}
                <input
                  type="number"
                  min={1}
                  max={[16, 12, 3][i]}
                  value={draft[k]}
                  onChange={(ev) => change({ ...draft, [k]: +ev.target.value })}
                />
              </label>
            ))}
          <button type="button" onClick={() => load(draft)}>
            Apply mode
          </button>
        </>
      )}
    </section>
  );
}
