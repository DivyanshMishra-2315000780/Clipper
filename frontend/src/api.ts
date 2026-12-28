const API_BASE = '/api';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers || {}),
    },
    ...init,
  });
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      msg = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail || data);
    } catch {
      msg = await resp.text();
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  resources: () => request<{cpu_percent:number|null;ram_used:number|null;ram_total:number|null;free_bytes:number|null}>('/system/resources'),
  health: () => request<any>('/health'),
  dashboard: () => request<any>('/dashboard'),
  togglePause: (paused?: boolean) =>
    request<{ global_paused: boolean }>(`/system/pause${paused === undefined ? '' : `?paused=${paused}`}`, {
      method: 'POST',
    }),
  emergencyStop: () => request<any>('/system/emergency-stop', { method: 'POST' }),

  listVideos: () => request<any[]>('/videos'),
  getVideoDetail: (id: string) => request<any>(`/videos/${id}`),
  uploadVideos: (files: File[], autoAnalyze = true) => {
    const fd = new FormData();
    files.forEach((f) => fd.append('files', f));
    fd.append('auto_analyze', String(autoAnalyze));
    return request<any>('/videos/upload', { method: 'POST', body: fd });
  },
  initChunkedUpload: (filename: string, totalSize: number, chunkSize = 5 * 1024 * 1024) =>
    request<{ upload_id: string; total_chunks: number; chunk_size: number }>('/videos/upload/chunked/init', {
      method: 'POST',
      body: JSON.stringify({ filename, total_size: totalSize, chunk_size: chunkSize }),
    }),
  getChunkedStatus: (uploadId: string) => request<any>(`/videos/upload/chunked/${uploadId}/status`),
  uploadChunk: (uploadId: string, chunkIndex: number, blob: Blob) => {
    const fd = new FormData();
    fd.append('chunk_index', String(chunkIndex));
    fd.append('chunk', blob);
    return request<any>(`/videos/upload/chunked/${uploadId}/chunk`, { method: 'POST', body: fd });
  },
  completeChunkedUpload: (uploadId: string, autoAnalyze = true) =>
    request<any>(`/videos/upload/chunked/${uploadId}/complete?auto_analyze=${autoAnalyze}`, { method: 'POST' }),

  checkYoutube: (url: string, confirmReuse = false) =>
    request<any>('/videos/youtube/check', {
      method: 'POST',
      body: JSON.stringify({ url, confirm_reuse_permission: confirmReuse, auto_analyze: true }),
    }),
  importYoutube: (url: string, confirmReuse: boolean, autoAnalyze = true) =>
    request<any>('/videos/youtube/import', {
      method: 'POST',
      body: JSON.stringify({ url, confirm_reuse_permission: confirmReuse, auto_analyze: autoAnalyze }),
    }),
  analyzeVideo: (id: string, body: Record<string, any> = {}) =>
    request<any>(`/videos/${id}/analyze`, { method: 'POST', body: JSON.stringify(body) }),
  deleteVideo: (id: string) => request<any>(`/videos/${id}`, { method: 'DELETE' }),

  listJobs: () => request<any[]>('/jobs'),
  cancelJob: (id: string) => request<any>(`/jobs/${id}/cancel`, { method: 'POST' }),
  retryJob: (id: string) => request<any>(`/jobs/${id}/retry`, { method: 'POST' }),

  getPresets: () => request<any>('/presets'),
  generateShorts: (videoId: string, body: Record<string, any> = {}) =>
    request<any>(`/videos/${videoId}/shorts/generate`, { method: 'POST', body: JSON.stringify(body) }),
  listClips: (videoId?: string) => request<any[]>(videoId ? `/clips?video_id=${videoId}` : '/clips'),
  updateClip: (clipId: string, body: Record<string, any>) =>
    request<any>(`/clips/${clipId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  regenerateClip: (clipId: string, body: Record<string, any> = {}) =>
    request<any>(`/clips/${clipId}/regenerate`, { method: 'POST', body: JSON.stringify(body) }),
  rejectClip: (clipId: string) => request<any>(`/clips/${clipId}/reject`, { method: 'POST' }),

  generateLongform: (videoId: string, body: Record<string, any>) =>
    request<any>(`/videos/${videoId}/longform/generate`, { method: 'POST', body: JSON.stringify(body) }),
  listLongform: () => request<any[]>('/longform'),

  getDiscovery: () => request<any[]>('/discovery'),
  refreshDiscovery: (niches?: string[]) =>
    request<any[]>('/discovery/refresh', { method: 'POST', body: JSON.stringify({ niches }) }),
  discoveryFeedback: (id: string, status: 'saved' | 'rejected' | 'imported') =>
    request<any>(`/discovery/${id}/feedback`, { method: 'POST', body: JSON.stringify({ status }) }),

  getAuthorization: () => request<any>('/publishing/authorization'),
  authorizePublishing: (mode: 'manual' | 'approval' | 'autonomous') =>
    request<any>('/publishing/authorize', {
      method: 'POST',
      body: JSON.stringify({ mode, confirmed_by_user: true }),
    }),
  pausePublishing: () => request<any>('/publishing/pause', { method: 'POST' }),
  listPublishQueue: () => request<any[]>('/publishing/queue'),
  queuePublish: (body: { clip_id?: string; longform_id?: string; platforms: string[]; scheduled_for?: string }) =>
    request<any>('/publishing/queue', { method: 'POST', body: JSON.stringify(body) }),
  approvePublish: (id: string) => request<any>(`/publishing/queue/${id}/approve`, { method: 'POST' }),
  retryPublish: (id: string) => request<any>(`/publishing/queue/${id}/retry`, { method: 'POST' }),
  cancelPublish: (id: string) => request<any>(`/publishing/queue/${id}/cancel`, { method: 'POST' }),

  listAccounts: () => request<any>('/accounts'),
  startOAuth: (platform: string) => request<{ authorize_url: string }>(`/accounts/oauth/${platform}/start`),
  disconnectAccount: (platform: string) => request<any>(`/accounts/${platform}/disconnect`, { method: 'POST' }),

  getAnalytics: () => request<any>('/analytics'),
  recordMetric: (body: Record<string, any>) =>
    request<any>('/analytics/record', { method: 'POST', body: JSON.stringify(body) }),
  syncAnalytics: () => request<any>('/analytics/sync', { method: 'POST' }),

  getSettings: () => request<any>('/settings'),
  updateSettings: (body: Record<string, any>) =>
    request<any>('/settings', { method: 'PUT', body: JSON.stringify(body) }),
};
