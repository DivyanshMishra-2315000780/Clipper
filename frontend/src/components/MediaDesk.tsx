import { useState, useEffect, useRef, ReactNode } from 'react';
import {
  X,
  Search,
  ArrowUpRight,
  FolderPlus,
  MoreHorizontal,
  Check,
  LayoutGrid,
  List,
  Folder,
  Film,
  SlidersHorizontal,
  ChevronDown,
} from 'lucide-react';
import type { VideoItem } from '../types';
import { api } from '../api';
import { api as edit, clock, media, poster, Version } from '../editor/model';
export function Drawer({ name, close, children }: { name: string; close: () => void; children: ReactNode }) {
  const d = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = d.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      aria-label={name}
      className="v-drawer"
      ref={d}
      onCancel={close}
      onClick={(e) => {
        if (e.target === d.current && e.clientX < d.current.getBoundingClientRect().left) close();
      }}
    >
      <button className="float-right" aria-label="Close panel" onClick={close}>
        <X />
      </button>
      <h2>{name}</h2>
      {children}
    </dialog>
  );
}
export function Preview({ v }: { v: VideoItem }) {
  const [hover, play] = useState(false),
    [failed, error] = useState(false);
  return (
    <span
      className="v-poster"
      onMouseEnter={() => {
        if (!matchMedia('(prefers-reduced-motion: reduce)').matches) play(true);
      }}
      onMouseMove={(e) => {
        const el = e.currentTarget.querySelector('video');
        if (el && el.readyState >= 2 && el.duration) {
          const b = e.currentTarget.getBoundingClientRect();
          el.pause();
          el.currentTime = Math.max(
            0,
            Math.min(el.duration - 0.04, (el.duration * (e.clientX - b.left)) / b.width),
          );
        }
      }}
      onMouseLeave={() => play(false)}
    >
      {failed ? <Film /> : <img src={poster(v)} alt="" loading="lazy" onError={() => error(true)} />}
      {hover && !failed && (
        <video
          muted
          playsInline
          loop
          autoPlay
          src={'/api/edit/' + v.id + '/poster?proxy=true'}
          onError={() => play(false)}
        />
      )}
      <samp>{clock(v.duration_seconds * 1000).split('.')[0]}</samp>
    </span>
  );
}
type Group = { name: string; ids: string[] };
function groups(): Group[] {
  try {
    return JSON.parse(localStorage.getItem('clipper-groups') || '[]');
  } catch {
    return [];
  }
}
export function Library({
  videos,
  query,
  filter,
  open,
  analyze,
  cut,
  refresh,
}: {
  videos: VideoItem[];
  query: string;
  filter: (s: string) => void;
  open: () => void;
  analyze: (id: string) => void;
  cut: (id: string) => void;
  refresh: () => void;
}) {
  const [grid, toggle] = useState(true),
    [sort, order] = useState('Newest'),
    [status, setStatus] = useState('All media'),
    [size, zoom] = useState(285),
    [checked, mark] = useState<string[]>([]),
    [selected, show] = useState<VideoItem>(),
    [folders, save] = useState(groups),
    [name, rename] = useState(''),
    [create, adding] = useState(false),
    [history, setHistory] = useState<Version[]>([]),
    [error, warn] = useState(''),
    [working, busy] = useState(false);
  const search = useRef<HTMLInputElement>(null);
  type Entry = { label: string; digest: string; generated: number; edits: number };
  const [catalog, list] = useState<Record<string, Entry>>({});
  const [tag, setTag] = useState('');
  const library = '/api/assembly/library/';
  async function readCatalog() {
    const response = await fetch(library + 'catalog');
    if (!response.ok) throw Error('Could not read source labels.');
    list(await response.json());
  }
  useEffect(() => {
    readCatalog().catch((e) => warn(e.message));
  }, [videos.length]);
  async function organize(hash: boolean) {
    busy(true);
    warn('');
    try {
      for (const id of hash ? checked : ['']) {
        const response = await fetch(hash ? '/api/assembly/' + id + '/fingerprint' : library + 'label', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: hash ? undefined : JSON.stringify({ label: tag, ids: checked }),
        });
        if (!response.ok)
          throw Error(
            'Could not update this selection. Check original files and select at most 100 labels at once.',
          );
      }
      await readCatalog();
      mark([]);
      setTag('');
    } catch (e) {
      warn((e as Error).message);
    } finally {
      busy(false);
    }
  }
  const duplicates = (id: string) =>
    Boolean(
      catalog[id]?.digest && Object.values(catalog).filter((d) => d.digest === catalog[id].digest).length > 1,
    );
  const smart = ['All media', 'Analyzed', 'Portrait', 'Needs attention', 'Duplicates'];
  const rows = videos.filter(
    (v) =>
      ((v.title || '') + ' ' + v.filename + ' ' + (catalog[v.id]?.label || ''))
        .toLowerCase()
        .includes(query.toLowerCase()) &&
      (status === 'All media' ||
        (status === 'Analyzed' && v.status === 'analyzed') ||
        (status === 'Duplicates' && duplicates(v.id)) ||
        (status === 'Portrait' && v.height > v.width) ||
        (status === 'Needs attention' && !!v.error_message) ||
        folders.find((g) => g.name === status)?.ids.includes(v.id)),
  );
  if (sort === 'Title') rows.sort((a, b) => a.title.localeCompare(b.title));
  if (sort === 'Longest') rows.sort((a, b) => b.duration_seconds - a.duration_seconds);
  if (sort === 'Oldest') rows.reverse();
  const choose = (id: string) => mark((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (
        document.querySelector('dialog[open]') ||
        (e.target as HTMLElement).closest('input,textarea,select')
      )
        return;
      if (e.key === '/') {
        e.preventDefault();
        search.current?.focus();
      }
      if (e.key === 'Escape') mark([]);
      if ((e.ctrlKey || e.metaKey) && e.key === 'a') {
        e.preventDefault();
        mark(rows.map((v) => v.id));
      }
    };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  });
  useEffect(() => {
    let safe = true;
    setHistory([]);
    if (selected)
      edit<{ history: Version[] }>(selected.id)
        .then((v) => {
          if (safe) setHistory(v.history);
        })
        .catch(() => warn('Version history unavailable.'));
    return () => {
      safe = false;
    };
  }, [selected]);
  function store(list: Group[]) {
    save(list);
    localStorage.setItem('clipper-groups', JSON.stringify(list));
  }
  function add(to: string, ids: string[]) {
    store(folders.map((g) => (g.name === to ? { ...g, ids: [...new Set([...g.ids, ...ids])] } : g)));
    mark([]);
  }
  async function run(ids: string[]) {
    busy(true);
    warn('');
    try {
      for (const id of ids) await api.analyzeVideo(id);
      mark([]);
      show(undefined);
    } catch (err) {
      warn((err as Error).message);
    } finally {
      busy(false);
      refresh();
    }
  }
  return (
    <div className="v-page">
      <div className="v-heading">
        <div>
          <small>
            Library / {videos.length} sources ·{' '}
            {(videos.reduce((a, b) => a + b.file_size_bytes, 0) / 1048576).toFixed(1)} MiB
          </small>
          <h1>Media library</h1>
        </div>
        <button className="v-primary" aria-label="Upload media" onClick={open}>
          ＋ Upload media
        </button>
      </div>
      <div className="v-tools">
        <div className="v-search">
          <Search />
          <input
            placeholder="Search footage   /"
            aria-label="Search library"
            ref={search}
            value={query}
            onChange={(e) => filter(e.target.value)}
          />
        </div>
        <select aria-label="Sort media" value={sort} onChange={(e) => order(e.target.value)}>
          {['Newest', 'Oldest', 'Title', 'Longest'].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
        {grid && (
          <input
            aria-label="Thumbnail size"
            type="range"
            min="190"
            max="480"
            value={size}
            onChange={(e) => zoom(+e.target.value)}
          />
        )}
        <button aria-label="Grid view" aria-pressed={grid} onClick={() => toggle(true)}>
          <LayoutGrid />
        </button>
        <button aria-label="List view" aria-pressed={!grid} onClick={() => toggle(false)}>
          <List />
        </button>
      </div>
      <div className="v-tools v-filters">
        {smart.concat(folders.map((f) => f.name)).map((n) => (
          <button
            key={n}
            aria-pressed={status === n}
            onClick={() => setStatus(n)}
            onDragOver={(ev) => {
              if (!smart.includes(n)) ev.preventDefault();
            }}
            onDrop={(ev) => {
              ev.preventDefault();
              const id = ev.dataTransfer.getData('text/clipper');
              if (videos.some((v) => v.id === id)) add(n, checked.includes(id) ? checked : [id]);
            }}
          >
            {!smart.includes(n) && <Folder />}
            {n}
          </button>
        ))}
        <button onClick={() => adding(true)}>
          <FolderPlus /> Collection
        </button>
        <button onClick={() => mark(rows.map((v) => v.id))}>Select all</button>
      </div>
      {create && (
        <form
          className="v-tools"
          onSubmit={(ev) => {
            ev.preventDefault();
            if (!name.trim() || [...smart, ...folders.map((f) => f.name)].includes(name.trim()))
              return warn('Enter a unique collection name.');
            store([...folders, { name: name.trim(), ids: checked }]);
            adding(false);
            mark([]);
            rename('');
            warn('');
          }}
        >
          <input
            autoFocus
            placeholder="Collection name"
            maxLength={45}
            value={name}
            onChange={(ev) => rename(ev.target.value)}
          />
          <button>Create collection</button>
          <button type="button" onClick={() => adding(false)}>
            Cancel
          </button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
      {!rows.length && (
        <div className="v-empty">
          <Film />
          {videos.length
            ? 'No matches. Change the filters or drop sources onto this collection.'
            : 'Start with a video you own.'}
          <button onClick={open}>Upload an authorized master</button>
        </div>
      )}
      <div
        className={grid ? 'v-grid library-grid' : 'v-list'}
        style={{ '--thumb': size + 'px' } as React.CSSProperties}
      >
        {rows.map((v) => (
          <article
            key={v.id}
            data-checked={checked.includes(v.id)}
            draggable
            onDragStart={(ev) => ev.dataTransfer.setData('text/clipper', v.id)}
            onContextMenu={(ev) => {
              ev.preventDefault();
              show(v);
            }}
          >
            <button className="v-item" onClick={(ev) => (ev.shiftKey ? choose(v.id) : show(v))}>
              <Preview v={v} />
              <span>
                <b>{v.title || v.filename}</b>
                <small>
                  {v.width} × {v.height} · {v.fps} fps
                </small>
              </span>
              <span className="v-state">{v.status}</span>
            </button>
            <button
              className="v-check"
              aria-label={'Select ' + v.title}
              aria-pressed={checked.includes(v.id)}
              onClick={() => choose(v.id)}
            >
              {checked.includes(v.id) && <Check />}
            </button>
            <button className="v-menu" aria-label={'Actions for ' + v.title} onClick={() => show(v)}>
              <MoreHorizontal />
            </button>
          </article>
        ))}
      </div>
      {!!checked.length && (
        <div className="v-batch v-tools">
          <b>{checked.length} selected</b>
          <button disabled={working} onClick={() => run(checked)}>
            Analyze
          </button>
          <button disabled={working} onClick={() => organize(true)}>
            Fingerprint
          </button>
          <input
            aria-label="Bulk label"
            maxLength={60}
            placeholder="Label"
            value={tag}
            onChange={(e) => setTag(e.target.value)}
            style={{ width: 108 }}
          />
          <button disabled={working || !tag.trim()} onClick={() => organize(false)}>
            Apply label
          </button>
          <select
            aria-label="Add to collection"
            value=""
            onChange={(ev) => (ev.target.value === '+' ? adding(true) : add(ev.target.value, checked))}
          >
            <option value="" disabled>
              Add to…
            </option>
            <option value="+">New collection</option>
            {folders.map((f) => (
              <option key={f.name}>{f.name}</option>
            ))}
          </select>
          {!smart.includes(status) && (
            <button
              onClick={() => {
                store(
                  folders.map((g) =>
                    g.name === status ? { ...g, ids: g.ids.filter((id) => !checked.includes(id)) } : g,
                  ),
                );
                mark([]);
              }}
            >
              Remove from collection
            </button>
          )}
          <button aria-label="Clear selection" onClick={() => mark([])}>
            <X />
          </button>
        </div>
      )}
      {selected && (
        <Drawer name="Source details" close={() => show(undefined)}>
          <video controls playsInline src={media(selected)} poster={poster(selected)} />
          <h3>{selected.title}</h3>
          {catalog[selected.id] && (
            <p>
              {catalog[selected.id].label} · {catalog[selected.id].generated} generated shorts ·{' '}
              {catalog[selected.id].edits} assembly versions ·{' '}
              {duplicates(selected.id)
                ? 'Exact duplicate'
                : catalog[selected.id].digest
                  ? 'Fingerprint recorded'
                  : 'Not fingerprinted'}
            </p>
          )}
          <p>
            {selected.width} × {selected.height} / {selected.fps} fps ·{' '}
            {(selected.file_size_bytes / 1048576).toFixed(1)} MiB
          </p>
          <p>
            {selected.status} · {selected.source_type}
          </p>
          <button className="v-primary" onClick={() => cut(selected.id)}>
            Open timeline <ArrowUpRight />
          </button>
          <button onClick={() => analyze(selected.id)}>Open analyzer</button>
          <button disabled={working} onClick={() => run([selected.id])}>
            Re-analyze
          </button>
          <h3>Version history</h3>
          {history.length ? (
            history.map((v) => (
              <p key={v.revision}>
                v{v.revision} · {new Date(v.created).toLocaleString()}{' '}
                {!!v.ready && (
                  <a href={'/api/edit/' + selected.id + '/' + v.revision + '/export'}>Download</a>
                )}
              </p>
            ))
          ) : (
            <p>No saved edits yet.</p>
          )}
          {error && <p role="alert">{error}</p>}
          <button
            onClick={async () => {
              if (confirm('Permanently delete this source and its generated media?')) {
                try {
                  await api.deleteVideo(selected.id);
                  show(undefined);
                  refresh();
                } catch {
                  warn('Unable to delete this source.');
                }
              }
            }}
          >
            Delete source
          </button>
        </Drawer>
      )}
    </div>
  );
}
