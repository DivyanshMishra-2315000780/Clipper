import React, { useEffect, useRef, useState } from 'react';
import { Resources } from './Resources';
import { Brand } from './Brand';
import { PanelLeft, Search, Bell, Sun, Moon, X, Layers } from 'lucide-react';
import './studio.css';
import './workspace.css';
import './surfaces.css';
import { Ellipsis, House } from 'lucide-react';

import {
  Activity,
  BarChart3,
  Brain,
  Clapperboard,
  Compass,
  Film,
  LayoutDashboard,
  Link2,
  OctagonAlert,
  Pause,
  Play,
  Send,
  Settings,
  ShieldCheck,
  ShieldOff,
  UploadCloud,
} from 'lucide-react';
import { AuthorizationStatus, NavTab } from '../types';

interface LayoutProps {
  jobs: any[];
  videos: any[];
  activity: any[];
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  globalPaused: boolean;
  onTogglePause: () => void;
  onEmergencyStop: () => void;
  authorization: AuthorizationStatus | null;
  onQuickAuthorize: () => void;
  children: React.ReactNode;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: React.ComponentType<any> }> = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'upload', label: 'Upload Videos', icon: UploadCloud },
  { id: 'analyzer', label: 'AI Video Analyzer', icon: Brain },
  { id: 'shorts', label: 'Shorts Studio', icon: Clapperboard },
  { id: 'longform', label: 'Long-form Studio', icon: Film },
  { id: 'discovery', label: 'Video Discovery', icon: Compass },
  { id: 'publishing', label: 'Publishing Queue', icon: Send },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
  { id: 'accounts', label: 'Connected Accounts', icon: Link2 },
  { id: 'settings', label: 'Settings', icon: Settings },
];

export function formatCountdown(sec: number): string {
  if (!sec || sec <= 0) return '00:00:00';
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = Math.floor(sec % 60);
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export const Layout: React.FC<LayoutProps> = ({
  activeTab,
  onSelectTab,
  globalPaused,
  onTogglePause,
  onEmergencyStop,
  authorization,
  onQuickAuthorize,
  jobs,
  videos,
  activity,
  children,
}) => {
  const isAuth = Boolean(authorization?.is_authorized && !authorization?.emergency_stopped);

  const [collapsed, collapse] = useState(false),
    [light, theme] = useState(localStorage.getItem('clipper-theme') === 'light');
  const [dialog, show] = useState(''),
    [term, search] = useState(''),
    [failure, error] = useState('');
  const panel = useRef<HTMLDialogElement>(null);
  const open = (view: string) => {
    search('');
    show(view);
    panel.current?.showModal();
  };
  const go = (id: NavTab) => {
    if (
      id !== activeTab &&
      document.querySelector('[data-unsaved=true]') &&
      !confirm('Leave the unsaved edit?')
    )
      return;
    panel.current?.close();
    onSelectTab(id);
    window.scrollTo(0, 0);
  };
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        open('Search');
      }
    };
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, []);
  const control = async (action: () => void) => {
    error('');
    try {
      await action();
    } catch {
      error('Control failed. Check the local service before continuing.');
    }
  };
  useEffect(() => {
    document
      .querySelector('.studio nav [aria-current]')
      ?.scrollIntoView({ block: 'nearest', inline: 'center' });
  }, [activeTab]);
  useEffect(() => {
    if (dialog === 'Search') panel.current?.querySelector('input')?.focus();
  }, [dialog]);
  const matches = (s: string) => s?.toLowerCase().includes(term.toLowerCase());
  const pending = jobs.filter((j) => !['failed', 'completed', 'cancelled'].includes(j.status));
  return (
    <div className={'studio' + (collapsed ? ' compact' : '') + (light ? ' daylight' : '')}>
      <aside>
        <a className="home-link" href="/" aria-label="Clipper home">
          <Brand />
        </a>
        <nav>
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              title={label}
              aria-label={label}
              aria-current={activeTab === id ? 'page' : undefined}
              onClick={() => go(id)}
            >
              <Icon size={18} />
              <span>{label}</span>
            </button>
          ))}
        </nav>
        <div className="local-foot">
          <Layers size={18} />
          <span>
            Local workspace<small>SQLite / FFmpeg</small>
          </span>
        </div>
      </aside>
      <div className="desk">
        <header>
          <button
            className="collapse-nav"
            aria-label="Collapse sidebar"
            aria-pressed={collapsed}
            onClick={() => collapse(!collapsed)}
          >
            <PanelLeft />
          </button>
          <strong>{NAV_ITEMS.find((n) => n.id === activeTab)?.label}</strong>
          <button className="find" aria-label="Search workspace" onClick={() => open('Search')}>
            <Search />
            <span>
              Search <kbd>Ctrl K</kbd>
            </span>
          </button>
          <button aria-label="Background jobs" onClick={() => open('Background jobs')}>
            <Activity />
            {pending.length || ''}
          </button>
          <button aria-label="Notifications" onClick={() => open('Notifications')}>
            <Bell />
          </button>
          <button
            aria-label="Studio theme"
            onClick={() => {
              localStorage.setItem('clipper-theme', light ? 'dark' : 'light');
              theme(!light);
            }}
          >
            {light ? <Moon /> : <Sun />}
          </button>
          <button
            aria-label="Publishing authorization"
            onClick={onQuickAuthorize}
            title={isAuth ? formatCountdown(authorization?.remaining_seconds || 0) : 'Check authorization'}
          >
            {isAuth ? <ShieldCheck /> : <ShieldOff />}
          </button>
          <button
            aria-label={globalPaused ? 'Resume workers' : 'Pause workers'}
            onClick={() => control(onTogglePause)}
          >
            {globalPaused ? <Play /> : <Pause />}
          </button>
          <button className="danger" onClick={() => control(onEmergencyStop)}>
            <OctagonAlert />
            {authorization?.emergency_stopped ? 'Stopped' : 'Stop publishing'}
          </button>
        </header>
        {failure && (
          <p role="alert" className="offline">
            {failure}
          </p>
        )}
        <main key={activeTab}>{children}</main>
      </div>
      <div className="mobile-tabs" role="navigation" aria-label="Quick access">
        {(
          [
            { id: 'dashboard', label: 'Home', Icon: House },
            { id: 'discovery', label: 'Discover', Icon: Compass },
            { id: 'shorts', label: 'Create', Icon: Clapperboard },
            { id: 'publishing', label: 'Publish', Icon: Send },
          ] as const
        ).map(({ id, label, Icon }) => (
          <button key={id} aria-current={activeTab === id ? 'page' : undefined} onClick={() => go(id)}>
            <Icon />
            {label}
          </button>
        ))}
        <button onClick={() => open('More')}>
          <Ellipsis />
          More
        </button>
      </div>
      <dialog ref={panel} aria-label={dialog} onClose={() => show('')}>
        <button className="float-right" aria-label="Close drawer" onClick={() => panel.current?.close()}>
          <X />
        </button>
        <h2>{dialog}</h2>
        {dialog === 'More' ? (
          NAV_ITEMS.map(({ id, label, icon: Icon }) => (
            <button key={id} onClick={() => go(id)}>
              <Icon />
              {label}
            </button>
          ))
        ) : dialog === 'Search' ? (
          <>
            <input
              autoFocus
              aria-label="Find a page or source"
              placeholder="Find a page or source"
              value={term}
              onChange={(e) => search(e.target.value)}
            />
            {NAV_ITEMS.filter((n) => matches(n.label)).map((n) => (
              <button key={n.id} onClick={() => go(n.id)}>
                {n.label}
              </button>
            ))}
            {videos
              .filter((v) => matches(v.title || v.filename))
              .slice(0, 30)
              .map((v) => (
                <button
                  key={v.id}
                  onClick={() => {
                    sessionStorage.setItem('clipper-find', v.title || v.filename);
                    go('upload');
                    window.dispatchEvent(new Event('clipper-find'));
                  }}
                >
                  {v.title || v.filename}
                </button>
              ))}
          </>
        ) : dialog === 'Background jobs' ? (
          <>
            <Resources />
            {jobs.length === 0 && <p>No jobs recorded.</p>}
            {jobs.slice(0, 40).map((j) => (
              <p key={j.id}>
                {j.stage_message || j.job_type} · {j.status}
                <progress max={100} value={j.progress} />
              </p>
            ))}
            <button onClick={() => go('upload')}>Manage jobs</button>
          </>
        ) : (
          <>
            {activity.length === 0 && <p>No new activity.</p>}
            {activity.map((a) => (
              <p key={a.id}>{a.message}</p>
            ))}
          </>
        )}
      </dialog>
    </div>
  );
};
