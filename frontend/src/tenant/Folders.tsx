import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { client } from './client';
import type { components } from './schema';
export default function Folders({
  wid,
  edit,
  data,
}: {
  wid: string;
  edit: boolean;
  data: components['schemas']['Operations'];
}) {
  const [id, pick] = useState(''),
    [ids, select] = useState<string[]>([]),
    [name, rename] = useState(''),
    [error, warn] = useState(''),
    [saving, busy] = useState(false);
  const url = '/api/v1/workspaces/{wid}/collections';
  const query = useQuery({
    queryKey: ['folders', wid],
    queryFn: async ({ signal }) => (await client.GET(url, { signal, params: { path: { wid } } })).data || [],
  });
  const folders = query.data || [],
    current = folders.find((f) => f.id === id);
  async function save(add: boolean) {
    busy(true);
    warn('');
    try {
      await client.POST(url, {
        params: { path: { wid }, header: { 'idempotency-key': crypto.randomUUID() } },
        body: { ...(add ? { existing: id } : { name, parent: id || null }), assets: ids },
      });
      await query.refetch();
      rename('');
      select([]);
    } catch (e) {
      warn((e as Error).message);
    } finally {
      busy(false);
    }
  }
  if (query.isError) return <p role="alert">Could not load workspace collections.</p>;
  return (
    <section>
      <h3>Workspace collections</h3>
      <div className="actions">
        <button onClick={() => pick('')}>All assets</button>
        {current && <button onClick={() => pick(current.parent || '')}>Up one level</button>}
        <strong>{current?.name}</strong>
        {folders
          .filter((f) => f.parent === (id || null))
          .map((f) => (
            <button key={f.id} onClick={() => pick(f.id)}>
              {f.name} · {f.assets.length}
            </button>
          ))}
      </div>
      {edit && (
        <div className="actions">
          <input
            aria-label="New folder"
            maxLength={80}
            placeholder="New folder"
            value={name}
            onChange={(e) => rename(e.target.value)}
          />
          <button disabled={saving || !name.trim()} onClick={() => save(false)}>
            Create here with selection
          </button>
          <button disabled={saving || !id || !ids.length} onClick={() => save(true)}>
            Add {ids.length} here
          </button>
          <button onClick={() => select([])}>Clear selection</button>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <p>Selections stay active between folders. Only the currently loaded delivery assets appear here.</p>
      {data.assets
        .filter((a) => !current || current.assets.includes(a.id))
        .map((a) => (
          <label className="actions" key={a.id}>
            {edit && (
              <input
                type="checkbox"
                checked={ids.includes(a.id)}
                onChange={(e) => select(e.target.checked ? [...ids, a.id] : ids.filter((s) => s !== a.id))}
              />
            )}
            {data.previews && a.ready && a.qc && !a.revoked && (
              <a
                target="_blank"
                rel="noreferrer"
                href={'/api/v1/workspaces/' + wid + '/assets/' + a.id + '/preview'}
              >
                Preview
              </a>
            )}
            {a.title} · {a.revoked ? 'Revoked' : a.ready && a.qc ? 'QC passed' : 'Pending checks'}
          </label>
        ))}
    </section>
  );
}
