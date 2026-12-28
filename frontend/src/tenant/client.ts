import createClient from 'openapi-fetch';
import type { components, paths } from './schema';

export type Workspace = components['schemas']['Workspace'];
export type Destination = components['schemas']['Destination'];

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export const client = createClient<paths>({ cache: 'no-store', credentials: 'same-origin' });
client.use({
  async onResponse({ response }) {
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      const message = typeof data?.detail === 'string' ? data.detail : 'Could not load account data.';
      throw new ApiError(response.status, message);
    }
  },
});

export async function workspaces(signal: AbortSignal): Promise<Workspace[]> {
  const result = await client.GET('/api/v1/workspaces', { signal });
  if (!result.data) throw new Error('Invalid workspace response');
  return result.data;
}

export async function accounts(wid: string, cursor: string | null, signal: AbortSignal) {
  const result = await client.GET('/api/v1/workspaces/{wid}/accounts', {
    signal, params: { path: { wid }, query: { limit: 25, cursor: cursor ?? undefined } },
  });
  if (!result.data) throw new Error('Invalid account response');
  return result.data;
}

export async function rehearsal(wid: string, signal: AbortSignal) {
  const result = await client.GET('/api/v1/workspaces/{wid}/rehearsal', {
    signal, params: { path: { wid } },
  });
  if (result.data === undefined) throw new Error('Invalid rehearsal response');
  return result.data;
}
