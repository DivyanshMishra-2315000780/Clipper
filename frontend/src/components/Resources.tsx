import { useEffect, useState } from 'react';
import { api } from '../api';

export function Resources() {
  const [reading, set] = useState<Awaited<ReturnType<typeof api.resources>>>();
  const [unavailable, lost] = useState(false);
  useEffect(() => {
    let closed = false,
      timer = 0;
    async function load() {
      if (!document.hidden) {
        try {
          const data = await api.resources();
          if (!closed) {
            set(data);
            lost(false);
          }
        } catch {
          if (!closed) lost(true);
        }
      }
      if (!closed) timer = window.setTimeout(load, 5000);
    }
    load();
    return () => {
      closed = true;
      clearTimeout(timer);
    };
  }, []);
  if (unavailable) return <p role="alert">Resource monitor unavailable.</p>;
  if (!reading) return <p role="status">Sampling system resources…</p>;
  const { cpu_percent: cpu, ram_used: used, ram_total: total, free_bytes: free } = reading;
  const gib = (v: number) => (v / 1073741824).toFixed(1) + ' GiB';
  return (
    <div className="resources">
      <small>LOCAL MACHINE / 5 S</small>
      <label>
        CPU {cpu == null ? 'unavailable' : cpu + '%'}
        {cpu != null && <progress value={cpu} max={100} />}
      </label>
      <label>
        Memory {used != null && total ? gib(used) + ' of ' + gib(total) : 'unavailable'}
        {used != null && !!total && <progress max={total} value={used} />}
      </label>
      <span>Free on media volume {free == null ? 'unavailable' : gib(free)}</span>
    </div>
  );
}
