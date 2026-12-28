import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useNavigate,
  useParams,
  useSearchParams,
} from 'react-router-dom';
import { QueryClient, QueryClientProvider, useInfiniteQuery, useQuery } from '@tanstack/react-query';
import {
  AlertCircle,
  ArrowRight,
  Building2,
  Check,
  ChevronRight,
  CirclePause,
  Globe,
  KeyRound,
  LogOut,
  Moon,
  RefreshCw,
  Scissors,
  ShieldCheck,
  Sun,
  Tv,
  Youtube,
} from 'lucide-react';
import { accounts, ApiError, Destination, rehearsal, Workspace, workspaces } from './client';
import Distribution from './Distribution';
import { Brand } from '../components/Brand';
import './tenant.css';

const cache = new QueryClient({
  defaultOptions: { queries: { retry: false, gcTime: 0, refetchInterval: 30000, networkMode: 'always' } },
});
const validId = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;
const signInErrors: Record<string, string> = {
  expired: 'Your sign-in request expired. Start again from your workspace link.',
  unavailable: 'The identity service is temporarily unavailable. Try again.',
  denied: 'Sign-in failed. Use an identity with access to this workspace.',
};

function SignIn({ wid }: { wid?: string }) {
  const [params] = useSearchParams();
  const [input, setInput] = useState(wid || '');
  const error = signInErrors[params.get('error') || ''];
  return (
    <main className="sign-in panel">
      <div className="identity">
        <KeyRound size={28} className="accent" /> Secure workspace
      </div>
      <h1>Sign in to Clipper</h1>
      <p>Use your organization’s identity provider to manage your channels and publishing schedule.</p>
      {error && <p role="alert">{error}</p>}
      <form method="post" action={'/auth/login/' + encodeURIComponent(input.trim())}>
        <label htmlFor="workspace-id">Workspace ID</label>
        <input
          id="workspace-id"
          required
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="ID from your workspace link"
          spellCheck={false}
          autoComplete="off"
        />
        <button className="primary" disabled={!validId.test(input.trim())}>
          Continue to sign in <ArrowRight size={17} />
        </button>
      </form>
    </main>
  );
}

function Offline({ refresh }: { refresh: () => void }) {
  return (
    <div className="panel empty" role="alert">
      <AlertCircle /> Couldn’t reach the workspace service. Check your connection.
      <button onClick={refresh}>
        <RefreshCw size={16} /> Retry
      </button>
    </div>
  );
}

const states = {
  connected: 'Connected',
  revoked: 'Access revoked',
  reconnect_required: 'Reconnect required',
};

function Icon({ account }: { account: Destination }) {
  return (
    <span className={'provider ' + account.provider}>
      {account.provider === 'youtube' ? (
        <Youtube aria-label="YouTube" size={22} />
      ) : (
        <Tv aria-label={account.provider} size={20} />
      )}
    </span>
  );
}

function AccountDetails({ account, controls }: { account: Destination; controls: boolean }) {
  return (
    <section className="panel details" aria-live="polite">
      <div className="identity">
        <Icon account={account} />
        <div>
          <span className="overline">{account.provider}</span>
          <h2>{account.label || account.external_id}</h2>
        </div>
      </div>
      <dl>
        <div>
          <dt>Connection</dt>
          <dd className={account.state === 'connected' ? 'accent' : 'warning'}>
            {account.state === 'connected' ? <Check /> : <AlertCircle />}
            {states[account.state]}
          </dd>
        </div>
        <div>
          <dt>External ID</dt>
          <dd>
            <code>{account.external_id}</code>
          </dd>
        </div>
        <div>
          <dt>Timezone</dt>
          <dd>
            <Globe />
            {account.timezone}
          </dd>
        </div>
        <div>
          <dt>Account schedule</dt>
          <dd>
            <CirclePause />
            {account.paused ? 'Paused' : 'Not paused'}
          </dd>
        </div>
      </dl>
      <div className="note">
        <ShieldCheck size={20} />
        <p>
          {!controls && 'Read-only access. '}
          {account.state !== 'connected' && 'An administrator must reconnect this account before use. '}
          Live publishing is disabled.
        </p>
      </div>
    </section>
  );
}

function Rehearsal({ wid, expire }: { wid: string; expire: () => void }) {
  const result = useQuery({
    queryKey: ['rehearsal', wid],
    queryFn: ({ signal }) => rehearsal(wid, signal),
  });
  const error = result.error;
  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) expire();
  }, [error, expire]);
  if (error instanceof ApiError && [401, 403, 404].includes(error.status)) return null;
  if (error)
    return (
      <div className="panel rehearsal" role="alert">
        Could not load the migration report. <button onClick={() => result.refetch()}>Retry report</button>
      </div>
    );
  const report = result.data;
  if (!report) return null;
  const issues =
    report.missing_assets || report.skipped_slots || report.unassigned_posts || report.paused_accounts;
  return (
    <details className="panel rehearsal">
      <summary>
        Migration rehearsal
        <span className={issues ? 'warning' : 'accent'}>
          {issues ? 'Review required' : 'Two passes matched'}
        </span>
      </summary>
      <p>
        Both passes matched on {new Date(report.recorded_at).toLocaleString()}. Publishing stays off. Verify
        rights and reconnect imported accounts before use.
      </p>
      <dl>
        <div>
          <dt>Source videos</dt>
          <dd>{report.sources}</dd>
        </div>
        <div>
          <dt>Editor projects</dt>
          <dd>{report.projects}</dd>
        </div>
        <div>
          <dt>Asset references</dt>
          <dd>{report.assets}</dd>
        </div>
        <div>
          <dt>Missing assets</dt>
          <dd className={report.missing_assets ? 'warning' : ''}>{report.missing_assets}</dd>
        </div>
        <div>
          <dt>Skipped accounts</dt>
          <dd>{report.skipped_slots}</dd>
        </div>
        <div>
          <dt>Paused accounts</dt>
          <dd>{report.paused_accounts}</dd>
        </div>
        <div>
          <dt>Unassigned posts</dt>
          <dd>{report.unassigned_posts}</dd>
        </div>
      </dl>
      {issues > 0 && (
        <p>Ask the migration operator to review the private manifest before switching systems.</p>
      )}
    </details>
  );
}

function Catalog({ workspace, expire }: { workspace: Workspace; expire: () => void }) {
  const [selected, select] = useState('');
  const [search, filter] = useState('');
  useEffect(() => {
    const focus = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        document.getElementById('channel-search')?.focus();
      }
    };
    window.addEventListener('keydown', focus);
    return () => window.removeEventListener('keydown', focus);
  }, []);
  const result = useInfiniteQuery({
    queryKey: ['accounts', workspace.id],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) => accounts(workspace.id, pageParam, signal),
    getNextPageParam: (page) => page.next_cursor,
  });
  const error = result.error;
  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) expire();
  }, [error, expire]);
  if (result.isPending)
    return (
      <div role="status">
        <Brand loading /> Loading accounts…
      </div>
    );
  if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
    return (
      <div role="alert" className="panel empty">
        {error.message}
        {error.status === 403 && workspace.role !== 'billing' && (
          <form method="post" action={'/auth/login/' + workspace.id}>
            <button>Sign in again</button>
          </form>
        )}
      </div>
    );
  }
  if (error && !result.isFetchNextPageError) return <Offline refresh={() => result.refetch()} />;
  const items = result.data?.pages.flatMap((p) => p.items) || [];
  const matches = items.filter((item) =>
    [item.provider, item.external_id, item.label]
      .join(' ')
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
  const active = items.find((a) => a.id === selected) || items[0];
  const controls = workspace.distribution && (
    <Distribution workspace={workspace} selected={active?.id} expire={expire} />
  );
  const report = ['owner', 'administrator'].includes(workspace.role) ? (
    <Rehearsal wid={workspace.id} expire={expire} />
  ) : null;
  if (!active)
    return (
      <>
        <section className="panel empty">
          <Tv /> No destinations in this workspace yet.
        </section>
        {controls}
        {report}
      </>
    );
  return (
    <>
      <div className="catalog">
        <section className="panel list">
          <div className="list-title">
            <h2>Destinations</h2>
            <button
              onClick={() => result.refetch()}
              disabled={result.isFetching}
              aria-label="Refresh accounts"
            >
              <RefreshCw size={16} />
            </button>
          </div>
          <input
            id="channel-search"
            type="search"
            value={search}
            onChange={(e) => filter(e.target.value)}
            aria-label="Filter loaded channels"
            placeholder="Filter loaded channels"
            onKeyDown={(e) => {
              if (e.key === 'Enter' && matches.length) {
                select(matches[0].id);
                filter('');
              }
              if (e.key === 'Escape') filter('');
            }}
          />
          {!matches.length && <p>No matches in loaded accounts.</p>}
          {matches.map((account) => (
            <button
              key={account.id}
              className="row"
              aria-pressed={active.id === account.id}
              onClick={() => select(account.id)}
            >
              <Icon account={account} />
              <span className="summary">
                <strong>{account.label || account.external_id}</strong>
                <small>
                  {account.provider} · {account.external_id}
                </small>
              </span>
              <ChevronRight size={16} />
            </button>
          ))}
          {result.isFetchNextPageError && <p role="alert">Couldn’t load the next page.</p>}
          {result.hasNextPage && (
            <button className="more" onClick={() => result.fetchNextPage()} disabled={result.isFetching}>
              {result.isFetchingNextPage
                ? 'Loading…'
                : result.isFetchNextPageError
                  ? 'Retry page'
                  : 'Load more'}
            </button>
          )}
        </section>
        <AccountDetails key={active.id} account={active} controls={workspace.distribution} />
      </div>
      {controls}
      {report}
    </>
  );
}

function WorkspaceScreen() {
  const navigate = useNavigate();
  const { wid } = useParams();
  const [logoutError, setLogoutError] = useState(false);
  const [dark, setDark] = useState(() => localStorage.getItem('clipper-theme') !== 'light');
  const query = useQuery({ queryKey: ['workspaces'], queryFn: ({ signal }) => workspaces(signal) });
  const signedOut = query.error instanceof ApiError && query.error.status === 401;
  const rows = query.isSuccess ? query.data : [];
  const active = rows.find((w) => w.id === wid);
  const logout = async () => {
    try {
      const response = await fetch('/auth/logout', { method: 'POST', credentials: 'same-origin' });
      if (!response.ok) throw new Error();
      cache.clear();
      window.location.replace(wid ? '/workspaces/' + wid : '/');
    } catch {
      setLogoutError(true);
    }
  };
  useEffect(() => {
    const refresh = (event: PageTransitionEvent) => {
      if (event.persisted) location.reload();
    };
    window.addEventListener('pageshow', refresh);
    return () => window.removeEventListener('pageshow', refresh);
  }, []);
  return (
    <div className={dark ? 'app' : 'app light'}>
      <header>
        <div className="wrap bar">
          <div className="brand">
            <Brand />
          </div>
          {rows.length > 0 && (
            <label className="picker">
              <Building2 size={17} />
              <select
                aria-label="Workspace"
                value={active?.id || ''}
                onChange={(e) => navigate('/workspaces/' + e.target.value)}
              >
                {!active && (
                  <option disabled value="">
                    Select workspace
                  </option>
                )}
                {rows.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <span className="spacer" />
          <button
            aria-label="Switch color theme"
            onClick={() => {
              localStorage.setItem('clipper-theme', dark ? 'light' : 'dark');
              setDark(!dark);
            }}
          >
            {dark ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          {query.isSuccess && (
            <button onClick={logout}>
              <LogOut size={16} /> Sign out
            </button>
          )}
        </div>
      </header>
      {logoutError && (
        <p className="wrap" role="alert">
          Sign-out failed. Please try again.
        </p>
      )}
      {signedOut ? (
        <SignIn wid={wid} />
      ) : (
        <main className="wrap content">
          {query.isPending ? (
            <p role="status">Checking access…</p>
          ) : query.isError ? (
            <Offline refresh={() => query.refetch()} />
          ) : !wid && rows.length ? (
            <Navigate
              replace
              to={
                '/workspaces/' +
                rows[0].id +
                (location.search === '?connection=denied' ? location.search : '')
              }
            />
          ) : !active ? (
            <div role="alert" className="panel empty">
              You don’t have access to this workspace.
            </div>
          ) : (
            <>
              <span className="overline">
                {active.name} / {active.role}
              </span>
              <h1>Accounts</h1>
              {new URLSearchParams(location.search).get('connection') === 'denied' && (
                <p role="alert">Channel authorization failed. Check consent and channel identity.</p>
              )}
              <Catalog key={active.id} workspace={active} expire={query.refetch} />
            </>
          )}
        </main>
      )}
    </div>
  );
}

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={cache}>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<WorkspaceScreen />} />
        <Route path="/workspaces/:wid" element={<WorkspaceScreen />} />
      </Routes>
    </BrowserRouter>
  </QueryClientProvider>,
);
