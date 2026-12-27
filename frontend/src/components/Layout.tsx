import React from 'react';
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
  children,
}) => {
  const isAuth = Boolean(authorization?.is_authorized && !authorization?.emergency_stopped);

  return (
    <div className="min-h-screen bg-obsidian text-slate-100 flex flex-col lg:flex-row">
      {/* Sidebar */}
      <aside className="w-full lg:w-64 bg-panel border-b lg:border-b-0 lg:border-r border-slate-800/80 flex flex-col shrink-0">
        <div className="px-5 py-4 border-b border-slate-800/80 flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-amber-400 to-orange-600 flex items-center justify-center shadow-lg shadow-amber-500/20">
            <Activity className="w-5 h-5 text-slate-950" />
          </div>
          <div>
            <h1 className="font-bold text-base tracking-tight text-white">ClipForge AI</h1>
            <p className="text-[11px] text-slate-400">Autonomous Video Studio</p>
          </div>
        </div>

        <nav className="p-3 flex lg:flex-col gap-1 overflow-x-auto lg:overflow-y-auto flex-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelectTab(item.id)}
                className={`flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium transition whitespace-nowrap ${
                  active
                    ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
                    : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/60 border border-transparent'
                }`}
              >
                <Icon className={`w-4 h-4 shrink-0 ${active ? 'text-amber-400' : 'text-slate-400'}`} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="hidden lg:block p-4 border-t border-slate-800/80 text-xs text-slate-500">
          <div className="flex items-center justify-between">
            <span>Local Engine</span>
            <span className="text-emerald-400 font-medium">SQLite + FFmpeg</span>
          </div>
          <div className="mt-1 text-[11px] text-slate-500">12h Publishing Safety Gate</div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Global Control Topbar */}
        <header className="bg-panel/90 backdrop-blur border-b border-slate-800/80 px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3 sticky top-0 z-20">
          <div className="flex items-center gap-3">
            <span className="text-sm font-semibold text-slate-200 capitalize">
              {NAV_ITEMS.find((n) => n.id === activeTab)?.label}
            </span>
            <button
              onClick={onQuickAuthorize}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border transition ${
                isAuth
                  ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30 hover:bg-emerald-500/25'
                  : authorization?.emergency_stopped
                    ? 'bg-rose-500/20 text-rose-300 border-rose-500/40 hover:bg-rose-500/30'
                    : 'bg-amber-500/15 text-amber-300 border-amber-500/30 hover:bg-amber-500/25'
              }`}
              title="Click to manage 12-hour publishing authorization"
            >
              {isAuth ? <ShieldCheck className="w-3.5 h-3.5" /> : <ShieldOff className="w-3.5 h-3.5" />}
              {isAuth
                ? `Pub Auth Active (${formatCountdown(authorization?.remaining_seconds || 0)})`
                : authorization?.emergency_stopped
                  ? 'EMERGENCY STOPPED'
                  : 'Pub Auth Expired — Click to Authorize'}
            </button>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              onClick={onTogglePause}
              className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition border ${
                globalPaused
                  ? 'bg-amber-500 text-slate-950 border-amber-400 hover:bg-amber-400'
                  : 'bg-slate-800 text-slate-200 border-slate-700 hover:bg-slate-700'
              }`}
            >
              {globalPaused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
              {globalPaused ? 'RESUME WORKERS' : 'PAUSE'}
            </button>

            <button
              onClick={onEmergencyStop}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-bold bg-rose-600 hover:bg-rose-500 text-white border border-rose-500 shadow-lg shadow-rose-900/30 transition"
            >
              <OctagonAlert className="w-3.5 h-3.5" />
              STOP PUBLISHING
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
};
