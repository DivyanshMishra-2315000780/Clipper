import React, { useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Link,
  Play,
  RefreshCw,
  ShieldCheck,
  Trash2,
  UploadCloud,
  XCircle,
} from 'lucide-react';
import { api } from '../api';
import { JobItem, NavTab, VideoItem } from '../types';

function SourcePoster({ source }: { source: VideoItem }) {
  const [playing, set] = useState(false);
  const [failed, fail] = useState(false);
  const name = source.file_path?.split('\\').join('/').split('/').pop();
  if (!name || failed) return <Play />;
  return (
    <video
      muted
      playsInline
      loop
      preload="none"
      src={'/api/media/originals/' + encodeURIComponent(name)}
      onMouseEnter={(e) => {
        set(true);
        e.currentTarget.play().catch(() => set(false));
      }}
      onMouseLeave={(e) => {
        set(false);
        e.currentTarget.pause();
      }}
      onError={() => fail(true)}
      aria-label={playing ? 'Source preview' : 'Hover to preview'}
    />
  );
}

interface Props {
  videos: VideoItem[];
  jobs: JobItem[];
  onRefresh: () => void;
  onOpenAnalyzer: (videoId: string) => void;
}

const CHUNK_SIZE = 5 * 1024 * 1024; // 5 MB

export const UploadPage: React.FC<Props> = ({ videos, jobs, onRefresh, onOpenAnalyzer }) => {
  const [query, filter] = useState('');
  const [grid, toggle] = useState(false);
  React.useEffect(() => {
    const apply = () => {
      const title = sessionStorage.getItem('clipper-find');
      if (title) {
        filter(title);
        sessionStorage.removeItem('clipper-find');
      }
    };
    apply();
    window.addEventListener('clipper-find', apply);
    return () => window.removeEventListener('clipper-find', apply);
  }, []);
  const shown = videos.filter((v) => (v.title || v.filename).toLowerCase().includes(query.toLowerCase()));
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [autoAnalyze, setAutoAnalyze] = useState(true);
  const [useChunked, setUseChunked] = useState(true);
  const [uploadProgress, setUploadProgress] = useState<string>('');
  const [error, setError] = useState<string>('');

  const [ytUrl, setYtUrl] = useState('');
  const [ytCheck, setYtCheck] = useState<any>(null);
  const [confirmReuse, setConfirmReuse] = useState(false);
  const [ytBusy, setYtBusy] = useState(false);

  const handleFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setError('');
    const files = Array.from(fileList);

    try {
      const largeFiles = files.filter((f) => useChunked && f.size > CHUNK_SIZE * 2);
      const smallFiles = files.filter((f) => !useChunked || f.size <= CHUNK_SIZE * 2);

      if (smallFiles.length > 0) {
        setUploadProgress(`Uploading ${smallFiles.length} file(s)...`);
        await api.uploadVideos(smallFiles, autoAnalyze);
      }

      for (const f of largeFiles) {
        const resumeKey = `clipforge_upload_${f.name}_${f.size}_${f.lastModified}`;
        let uploadId = localStorage.getItem(resumeKey);
        let receivedSet = new Set<number>();
        let totalChunks = Math.ceil(f.size / CHUNK_SIZE);

        if (uploadId) {
          try {
            const st = await api.getChunkedStatus(uploadId);
            if (st.status === 'in_progress') {
              receivedSet = new Set<number>(st.received_chunks || []);
              totalChunks = st.total_chunks;
            } else {
              uploadId = null;
            }
          } catch {
            uploadId = null;
          }
        }

        if (!uploadId) {
          const initRes = await api.initChunkedUpload(f.name, f.size, CHUNK_SIZE);
          uploadId = initRes.upload_id;
          totalChunks = initRes.total_chunks;
          localStorage.setItem(resumeKey, uploadId);
        }

        for (let idx = 0; idx < totalChunks; idx++) {
          if (receivedSet.has(idx)) continue;
          const start = idx * CHUNK_SIZE;
          const end = Math.min(f.size, start + CHUNK_SIZE);
          setUploadProgress(`Resumable upload '${f.name}': chunk ${idx + 1}/${totalChunks}`);
          await api.uploadChunk(uploadId, idx, f.slice(start, end));
        }

        await api.completeChunkedUpload(uploadId, autoAnalyze);
        localStorage.removeItem(resumeKey);
      }

      setUploadProgress('Upload complete!');
      onRefresh();
    } catch (e: any) {
      setError(e.message || 'Upload failed');
      setUploadProgress('');
    }
  };

  const handleCheckYoutube = async () => {
    if (!ytUrl.trim()) return;
    setError('');
    setYtBusy(true);
    try {
      const res = await api.checkYoutube(ytUrl.trim(), confirmReuse);
      setYtCheck(res);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setYtBusy(false);
    }
  };

  const handleImportYoutube = async () => {
    setError('');
    setYtBusy(true);
    try {
      await api.importYoutube(ytUrl.trim(), confirmReuse, autoAnalyze);
      setYtUrl('');
      setYtCheck(null);
      setConfirmReuse(false);
      onRefresh();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setYtBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {error && (
        <div className="bg-rose-500/15 border border-rose-500/40 text-rose-200 px-4 py-3 rounded-xl text-sm flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Upload + YouTube Import Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            handleFiles(e.dataTransfer.files);
          }}
          className="bg-panel border-2 border-dashed border-slate-700 hover:border-amber-500/60 rounded-xl p-6 flex flex-col items-center justify-center text-center transition"
        >
          <UploadCloud className="w-10 h-10 text-amber-400 mb-3" />
          <h2 className="text-base font-semibold text-white">
            Upload Local Videos (MP4, MOV, MKV, WebM, AVI)
          </h2>
          <p className="text-xs text-slate-400 mt-1 max-w-md">
            Drop multiple files or long recordings. Chunked resumable upload automatically resumes interrupted
            transfers.
          </p>

          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".mp4,.mov,.mkv,.webm,.avi,.m4v,.flv,video/*"
            onChange={(e) => handleFiles(e.target.files)}
            className="hidden"
          />

          <div className="mt-4 flex flex-wrap items-center justify-center gap-4 text-xs text-slate-300">
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={autoAnalyze}
                onChange={(e) => setAutoAnalyze(e.target.checked)}
              />
              Auto-run AI Analysis
            </label>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" checked={useChunked} onChange={(e) => setUseChunked(e.target.checked)} />
              Chunked Resumable (&gt;10MB)
            </label>
          </div>

          <button
            onClick={() => fileInputRef.current?.click()}
            className="mt-4 px-5 py-2.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold text-xs transition"
          >
            Select Video Files
          </button>

          {uploadProgress && <p className="mt-3 text-xs text-emerald-400 font-medium">{uploadProgress}</p>}
        </div>

        {/* YouTube URL Import with Rights Check */}
        <div className="bg-panel border border-slate-800/90 rounded-xl p-6 space-y-4">
          <div className="flex items-center gap-2">
            <Link className="w-5 h-5 text-rose-400" />
            <h2 className="text-base font-semibold text-white">Import Authorized YouTube Source</h2>
          </div>
          <p className="text-xs text-slate-400">
            Upload an authorized master for editing. URL downloads are off by default. A license check alone
            cannot authorize a download.
          </p>

          <div className="flex gap-2">
            <input
              type="text"
              value={ytUrl}
              onChange={(e) => {
                setYtUrl(e.target.value);
                setYtCheck(null);
                setConfirmReuse(false);
              }}
              placeholder="https://www.youtube.com/watch?v=..."
              className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm text-white placeholder-slate-500"
            />
            <button
              onClick={handleCheckYoutube}
              disabled={ytBusy || !ytUrl.trim()}
              className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-white border border-slate-700 disabled:opacity-50"
            >
              {ytBusy ? 'Checking...' : 'Check Rights'}
            </button>
          </div>

          <label className="flex items-start gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={confirmReuse}
              onChange={(e) => setConfirmReuse(e.target.checked)}
              className="mt-0.5"
            />
            <span>I own this video or have explicit creator/license permission to clip and reuse it.</span>
          </label>

          {ytCheck && (
            <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-3.5 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white truncate">
                  {ytCheck.title || ytCheck.youtube_id}
                </span>
                <span
                  className={`px-2 py-0.5 rounded font-medium ${
                    ytCheck.reuse_permitted || confirmReuse
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : 'bg-rose-500/20 text-rose-300'
                  }`}
                >
                  {ytCheck.license_status}
                </span>
              </div>
              <p className="text-slate-400">{ytCheck.rights_reason}</p>
              <div className="flex items-center justify-between pt-1">
                <span className="text-slate-500">
                  Comment timestamps found: {ytCheck.extracted_timestamps?.length || 0}
                </span>
                <button
                  onClick={handleImportYoutube}
                  disabled={ytBusy || !confirmReuse || !ytCheck.reuse_permitted || !ytCheck.downloads_enabled}
                  className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold disabled:opacity-40"
                >
                  {ytCheck.downloads_enabled ? 'Import & Analyze' : 'Downloads disabled'}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Videos Library */}
      <div className="bg-panel border border-slate-800/90 rounded-xl p-5">
        <h2 className="text-base font-semibold text-white mb-4">Uploaded Source Videos ({videos.length})</h2>
        <div className="library-tools">
          <input
            aria-label="Search library"
            placeholder="Search sources"
            value={query}
            onChange={(e) => filter(e.target.value)}
          />
          <button onClick={() => toggle(!grid)}>{grid ? 'List' : 'Grid'} view</button>
          <span>
            {(videos.reduce((sum, v) => sum + v.file_size_bytes, 0) / 1048576).toFixed(1)} MiB in sources
          </span>
        </div>
        {query && !shown.length ? (
          <p>No matching sources.</p>
        ) : grid && shown.length ? (
          <div className="library-grid">
            {shown.map((v) => (
              <button key={v.id} onClick={() => onOpenAnalyzer(v.id)}>
                <SourcePoster source={v} />
                <strong>{v.title || v.filename}</strong>
                <span>
                  {v.width} x {v.height} / {v.status}
                </span>
              </button>
            ))}
          </div>
        ) : videos.length === 0 ? (
          <p className="text-sm text-slate-500">No source videos yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2.5 pr-4">Title / File</th>
                  <th className="py-2.5 pr-4">Source</th>
                  <th className="py-2.5 pr-4">Duration</th>
                  <th className="py-2.5 pr-4">Resolution</th>
                  <th className="py-2.5 pr-4">Status</th>
                  <th className="py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {shown.map((v) => (
                  <tr key={v.id} className="hover:bg-slate-900/40">
                    <td className="py-3 pr-4">
                      <p className="font-semibold text-slate-100">{v.title}</p>
                      <p className="text-[11px] text-slate-500">{v.filename}</p>
                    </td>
                    <td className="py-3 pr-4 capitalize text-slate-300">{v.source_type}</td>
                    <td className="py-3 pr-4 text-slate-300 font-mono">
                      {v.duration_seconds
                        ? `${Math.floor(v.duration_seconds / 60)}m ${Math.floor(v.duration_seconds % 60)}s`
                        : '—'}
                    </td>
                    <td className="py-3 pr-4 text-slate-400">{v.width ? `${v.width}x${v.height}` : '—'}</td>
                    <td className="py-3 pr-4">
                      <span
                        className={`px-2 py-0.5 rounded font-medium ${
                          v.status === 'analyzed'
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : v.status === 'failed'
                              ? 'bg-rose-500/20 text-rose-300'
                              : 'bg-sky-500/20 text-sky-300'
                        }`}
                      >
                        {v.status}
                      </span>
                    </td>
                    <td className="py-3 text-right space-x-2">
                      <button
                        onClick={() => onOpenAnalyzer(v.id)}
                        className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 font-medium"
                      >
                        Open Analyzer
                      </button>
                      <button
                        onClick={async () => {
                          await api.analyzeVideo(v.id);
                          onRefresh();
                        }}
                        className="px-2.5 py-1 rounded bg-sky-600/20 hover:bg-sky-600/30 text-sky-300 font-medium"
                      >
                        Re-Analyze
                      </button>
                      <button
                        onClick={async () => {
                          await api.deleteVideo(v.id);
                          onRefresh();
                        }}
                        className="p-1.5 rounded bg-rose-500/15 hover:bg-rose-500/30 text-rose-300 inline-flex align-middle"
                        title="Delete video"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Job Queue with Cancel & Retry */}
      <div className="bg-panel border border-slate-800/90 rounded-xl p-5">
        <h2 className="text-base font-semibold text-white mb-4">Processing Jobs ({jobs.length})</h2>
        <div className="space-y-2.5">
          {jobs.map((j) => (
            <div key={j.id} className="bg-slate-900/70 border border-slate-800 rounded-lg p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="text-xs font-bold text-white uppercase">{j.job_type}</span>
                  <span className="text-xs text-slate-500 ml-2 font-mono">{j.target_id}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-slate-300 font-mono">
                    {j.progress}% • {j.status}
                  </span>
                  {(j.status === 'queued' || j.status === 'running') && (
                    <button
                      onClick={async () => {
                        await api.cancelJob(j.id);
                        onRefresh();
                      }}
                      className="px-2 py-1 rounded bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 text-xs inline-flex items-center gap-1"
                    >
                      <XCircle className="w-3 h-3" /> Cancel
                    </button>
                  )}
                  {(j.status === 'failed' || j.status === 'cancelled') && (
                    <button
                      onClick={async () => {
                        await api.retryJob(j.id);
                        onRefresh();
                      }}
                      className="px-2 py-1 rounded bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 text-xs inline-flex items-center gap-1"
                    >
                      <RefreshCw className="w-3 h-3" /> Retry
                    </button>
                  )}
                </div>
              </div>
              <div className="w-full h-1.5 bg-slate-800 rounded-full mt-2 overflow-hidden">
                <div
                  className={`h-full transition-all ${j.status === 'failed' ? 'bg-rose-500' : 'bg-amber-400'}`}
                  style={{ width: `${j.progress}%` }}
                />
              </div>
              <p className="text-xs text-slate-400 mt-1.5">{j.stage_message}</p>
              {j.error_message && <p className="text-xs text-rose-400 mt-1 break-all">{j.error_message}</p>}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
