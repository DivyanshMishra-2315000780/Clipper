import React, { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { Layout } from './components/Layout';
import { AccountsPage } from './pages/AccountsPage';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { AnalyzerPage } from './pages/AnalyzerPage';
import { DashboardPage } from './pages/DashboardPage';
import { DiscoveryPage } from './pages/DiscoveryPage';
import { LongformStudioPage } from './pages/LongformStudioPage';
import { PublishingQueuePage } from './pages/PublishingQueuePage';
import { SettingsPage } from './pages/SettingsPage';
import { ShortsStudioPage } from './pages/ShortsStudioPage';
import { UploadPage } from './pages/UploadPage';
import { NavTab } from './types';

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('dashboard');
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
      // Backend still warming up
    }
  }, [selectedVideoId]);

  useEffect(() => {
    api.getPresets().then(setPresets).catch(() => {});
    api.getDiscovery().then(setDiscovery).catch(() => {});
    refreshAll();
    const timer = setInterval(refreshAll, 4000);
    return () => clearInterval(timer);
  }, [refreshAll]);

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
      activeTab={activeTab}
      onSelectTab={(t) => {
        setActiveTab(t);
        if (t === 'discovery') {
          api.getDiscovery().then(setDiscovery).catch(() => {});
        }
      }}
      globalPaused={Boolean(dashboard?.global_paused)}
      onTogglePause={handleTogglePause}
      onEmergencyStop={handleEmergencyStop}
      authorization={dashboard?.authorization || null}
      onQuickAuthorize={() => setActiveTab('publishing')}
    >
      {activeTab === 'dashboard' && (
        <DashboardPage data={dashboard} onRefresh={refreshAll} onNavigate={setActiveTab} />
      )}
      {activeTab === 'upload' && (
        <UploadPage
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
      {activeTab === 'shorts' && <ShortsStudioPage clips={clips} presets={presets} onRefresh={refreshAll} />}
      {activeTab === 'longform' && (
        <LongformStudioPage videos={videos} projects={longform} presets={presets} onRefresh={refreshAll} />
      )}
      {activeTab === 'discovery' && (
        <DiscoveryPage
          items={discovery}
          onRefresh={() => {
            api.getDiscovery().then(setDiscovery).catch(() => {});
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
      {activeTab === 'settings' && <SettingsPage settingsData={settingsData} presets={presets} onRefresh={refreshAll} />}
    </Layout>
  );
}

export default App;
