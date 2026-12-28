import { useState } from 'react';
import { client, ApiError } from './client';
import type { components } from './schema';

type Snapshot = components['schemas']['Operations'];
type Intent = components['schemas']['Intent'];
type Draft = { asset: string; at: string };
type Plan = { key: string; items: Intent[]; status: Record<string, string>; allowed: boolean };

export default function Batch({
  wid,
  data,
  refresh,
  expire,
}: {
  wid: string;
  data: Snapshot;
  refresh: () => void;
  expire: () => void;
}) {
  const [drafts, edit] = useState<Record<string, Draft>>({});
  const [plan, set] = useState<Plan>();
  const [busy, lock] = useState(false);
  const [error, fail] = useState('');
  const [submitted, finish] = useState(false);
  const selected = data.accounts.filter((a) => drafts[a.id]?.asset);
  function update(id: string, patch: Partial<Draft>) {
    edit((old) => ({ ...old, [id]: { ...(old[id] ?? { asset: '', at: '' }), ...patch } }));
    set(undefined);
    finish(false);
    fail('');
  }
  async function run(send: boolean) {
    lock(true);
    fail('');
    try {
      if (send && plan?.allowed) {
        const res = await client.POST('/api/v1/workspaces/{wid}/deliveries/batch', {
          body: { items: plan.items },
          params: { path: { wid }, header: { 'idempotency-key': plan.key } },
        });
        const rows = res.data as { id?: string; error?: string }[];
        if (rows.length !== plan.items.length) throw Error('Check history before retrying.');
        const status = Object.fromEntries(
          rows.map((row, i) => [
            plan.items[i].account_id,
            row.id ? 'Recorded in queue' : row.error || 'Check history',
          ]),
        );
        set({ ...plan, status, allowed: false });
        finish(true);
        refresh();
        return;
      }
      const now = new Date().toISOString();
      const items = selected.map(({ id }) => {
        const entry = drafts[id];
        return {
          account_id: id,
          asset_id: entry.asset,
          occurrence_key: crypto.randomUUID(),
          due_at: entry.at ? new Date(entry.at).toISOString() : now,
        };
      });
      if (new Set(items.map((i) => i.asset_id)).size !== items.length)
        throw Error('Choose a distinct render for each destination.');
      const status: Record<string, string> = {};
      let allowed = true;
      for (let start = 0; start < items.length; start += 3) {
        await Promise.all(
          items.slice(start, start + 3).map(async (body) => {
            const res = await client.POST('/api/v1/workspaces/{wid}/rules/preview', {
              body,
              params: { path: { wid } },
            });
            const result = res.data as { eligible: boolean; reasons: string[] };
            if (!result.eligible) allowed = false;
            status[body.account_id] = result.eligible ? 'Eligible' : result.reasons.join(' · ');
          }),
        );
      }
      set({ items, status, key: crypto.randomUUID(), allowed });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) expire();
      fail(e instanceof Error ? e.message : 'Unable to check the queue. Review history.');
    } finally {
      lock(false);
    }
  }
  return (
    <section aria-label="Batch planner">
      <h3>Plan independent deliveries</h3>
      <p>
        Choose a different render for each channel. Blank times share the preview instant. Dates use{' '}
        {Intl.DateTimeFormat().resolvedOptions().timeZone}. The server rechecks each item and applies its own
        approval rules.
      </p>
      <div className="lanes">
        {data.accounts.map((a) => (
          <article className="lane batch" key={a.id}>
            <strong>{a.label || a.external_id}</strong>
            <small>
              {a.provider} / {a.rules.mode} / {a.timezone}
            </small>
            <label>
              Render for {a.label || a.external_id}
              <select
                disabled={busy || submitted}
                value={drafts[a.id]?.asset || ''}
                onChange={(e) => update(a.id, { asset: e.target.value })}
              >
                <option value="">Skip destination</option>
                {data.assets.map((s) => (
                  <option key={s.id} value={s.id} disabled={!s.ready || !s.qc || s.revoked}>
                    {s.title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Browser time
              <input
                type="datetime-local"
                disabled={busy || submitted || !drafts[a.id]?.asset}
                value={drafts[a.id]?.at || ''}
                onChange={(e) => update(a.id, { at: e.target.value })}
              />
            </label>
            {plan?.status[a.id] && <output>{plan.status[a.id]}</output>}
          </article>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="actions">
        {!submitted && (
          <button disabled={busy || !selected.length || selected.length > 50} onClick={() => run(false)}>
            Preview routing
          </button>
        )}
        {plan?.allowed && (
          <button className="primary" disabled={busy} onClick={() => run(true)}>
            Queue {plan.items.length} private deliveries
          </button>
        )}
        {submitted && (
          <button
            onClick={() => {
              edit({});
              set(undefined);
              finish(false);
            }}
          >
            New batch
          </button>
        )}
      </div>
      {selected.length > 50 && <p>Choose at most 50 destinations.</p>}
    </section>
  );
}
