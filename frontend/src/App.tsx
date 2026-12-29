import React, { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { Layout } from './components/Layout';
const AccountsPage = lazy(() => import('./pages/AccountsPage').then((m) => ({ default: m.AccountsPage })));
const AnalyticsPage = lazy(() => import('./pages/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage })));
const AnalyzerPage = lazy(() => import('./pages/AnalyzerPage').then((m) => ({ default: m.AnalyzerPage })));
const DashboardPage = lazy(() => import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })));
const DiscoveryPage = lazy(() => import('./pages/DiscoveryPage').then((m) => ({ default: m.DiscoveryPage })));
const LongformStudioPage = lazy(() =>
  import('./pages/LongformStudioPage').then((m) => ({ default: m.LongformStudioPage })),
);
const PublishingQueuePage = lazy(() =>
  import('./pages/PublishingQueuePage').then((m) => ({ default: m.PublishingQueuePage })),
);
const SettingsPage = lazy(() => import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })));
const ShortsStudioPage = lazy(() =>
  import('./pages/ShortsStudioPage').then((m) => ({ default: m.ShortsStudioPage })),
);
const UploadPage = lazy(() => import('./pages/UploadPage').then((m) => ({ default: m.UploadPage })));
import { NavTab } from './types';

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>(() =>
    location.hash === '#shorts' ? 'shorts' : 'dashboard',
  );
  useEffect(() => {
    const sync = () => setActiveTab(location.hash === '#shorts' ? 'shorts' : 'dashboard');
    window.addEventListener('hashchange', sync);
    return () => window.removeEventListener('hashchange', sync);
  }, []);
  const [selectedVideoId, setSelectedVideoId] = useState<string>('');
  const [dashboard, setDashboard] = useState<any>(null);
  const [videos, setVideos] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [clips, setClips] = useState<any[]>([]);
  const [longform, setLongform] = useState<any[]>([]);
  const [discovery, setDiscovery] = useState<any[]>([]);
  const [publishQueue, setPublishQueue] = useState<any[]>([]);
  const [accountsData, setAccountsData] = useState<any>(null);
  const [analytics, setAnalytics] = useState<any>(null);
  const [settingsData, setSettingsData] = useState<any>(null);
  const [presets, setPresets] = useState<any>(null);

  const [offline, setOffline] = useState(false);
  const refreshAll = useCallback(async () => {
    try {
      const [dash, vids, jbs, clps, lf, pub, accts, ana, stg] = await Promise.all([
        api.dashboard(),
        api.listVideos(),
        api.listJobs(),
        api.listClips(),
        api.listLongform(),
        api.listPublishQueue(),
        api.listAccounts(),
        api.getAnalytics(),
        api.getSettings(),
      ]);
      setOffline(false);
      setDashboard(dash);
      setVideos(vids);
      setJobs(jbs);
      setClips(clps);
      setLongform(lf);
      setPublishQueue(pub);
      setAccountsData(accts);
      setAnalytics(ana);
      setSettingsData(stg);
      if (!selectedVideoId && vids.length > 0) {
        setSelectedVideoId(vids[0].id);
      }
    } catch {
      setOffline(true);
    }
  }, [selectedVideoId]);

  useEffect(() => {
    api
      .getPresets()
      .then(setPresets)
      .catch(() => {});
    api
      .getDiscovery()
      .then(setDiscovery)
      .catch(() => {});
    refreshAll();
  }, [refreshAll]);
  useEffect(() => {
    const timer = setInterval(
      async () => {
        if (document.hidden) return;
        if (offline || jobs.some((j) => ['queued', 'running', 'processing', 'pending'].includes(j.status)))
          return refreshAll();
        try {
          const next = await api.listJobs();
          if (JSON.stringify(next) !== JSON.stringify(jobs)) await refreshAll();
          else setDashboard(await api.dashboard());
        } catch {
          setOffline(true);
        }
      },
      jobs.some((j) => ['queued', 'running'].includes(j.status)) ? 3500 : 15000,
    );
    return () => clearInterval(timer);
  }, [refreshAll, jobs, offline]);

  const handleTogglePause = async () => {
    await api.togglePause();
    refreshAll();
  };

  const handleEmergencyStop = async () => {
    await api.emergencyStop();
    refreshAll();
  };

  return (
    <Layout
      jobs={jobs}
      videos={videos}
      activity={dashboard?.recent_activity || []}
      activeTab={activeTab}
      onSelectTab={(t) => {
        if (location.hash && t !== 'shorts') history.replaceState(null, '', '/studio');
        setActiveTab(t);
        if (t === 'discovery') {
          api
            .getDiscovery()
            .then(setDiscovery)
            .catch(() => {});
        }
      }}
      globalPaused={Boolean(dashboard?.global_paused)}
      onTogglePause={handleTogglePause}
      onEmergencyStop={handleEmergencyStop}
      authorization={dashboard?.authorization || null}
      onQuickAuthorize={() => setActiveTab('publishing')}
    >
      {offline && (
        <div className="offline" role="alert">
          Studio data unavailable. Check the local API. <button onClick={refreshAll}>Try again</button>
        </div>
      )}
      <Suspense fallback={<p role="status">Opening workspace...</p>}>
        {activeTab === 'dashboard' && (
          <DashboardPage
            accounts={accountsData?.accounts || []}
            queue={publishQueue}
            jobs={jobs}
            items={discovery}
            metrics={analytics?.metrics || []}
            clips={clips}
            videos={videos}
            data={dashboard}
            onRefresh={refreshAll}
            onNavigate={setActiveTab}
          />
        )}
        {activeTab === 'upload' && (
          <UploadPage
            cut={(id) => {
              sessionStorage.setItem('studio-source', id);
              setActiveTab('shorts');
            }}
            videos={videos}
            jobs={jobs}
            onRefresh={refreshAll}
            onOpenAnalyzer={(id) => {
              setSelectedVideoId(id);
              setActiveTab('analyzer');
            }}
          />
        )}
        {activeTab === 'analyzer' && (
          <AnalyzerPage
            videos={videos}
            selectedVideoId={selectedVideoId}
            onSelectVideo={setSelectedVideoId}
            onRefresh={refreshAll}
            onNavigate={setActiveTab}
          />
        )}
        {activeTab === 'shorts' && (
          <ShortsStudioPage
            clips={clips}
            videos={videos}
            jobs={jobs}
            presets={presets}
            onRefresh={refreshAll}
          />
        )}
        {activeTab === 'longform' && (
          <LongformStudioPage videos={videos} projects={longform} presets={presets} onRefresh={refreshAll} />
        )}
        {activeTab === 'discovery' && (
          <DiscoveryPage
            videos={videos}
            analyze={(id) => {
              setSelectedVideoId(id);
              setActiveTab('analyzer');
            }}
            items={discovery}
            onRefresh={() => {
              api
                .getDiscovery()
                .then(setDiscovery)
                .catch(() => {});
              refreshAll();
            }}
          />
        )}
        {activeTab === 'publishing' && (
          <PublishingQueuePage
            queue={publishQueue}
            authorization={dashboard?.authorization || null}
            onRefresh={refreshAll}
          />
        )}
        {activeTab === 'analytics' && <AnalyticsPage analytics={analytics} onRefresh={refreshAll} />}
        {activeTab === 'accounts' && <AccountsPage accountsData={accountsData} onRefresh={refreshAll} />}
        {activeTab === 'settings' && (
          <SettingsPage settingsData={settingsData} presets={presets} onRefresh={refreshAll} />
        )}
      </Suspense>
    </Layout>
  );
}

export default App;
