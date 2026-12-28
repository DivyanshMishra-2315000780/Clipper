import React, { useState } from 'react';
import { CheckCircle2, ExternalLink, Link2, ShieldAlert, Unlink } from 'lucide-react';
import { api } from '../api';
import { SocialAccount } from '../types';

interface Props {
  accountsData: { accounts: SocialAccount[]; oauth_config: Record<string, any> } | null;
  onRefresh: () => void;
}

export const AccountsPage: React.FC<Props> = ({ accountsData, onRefresh }) => {
  const [err, setErr] = useState('');
  const accounts = accountsData?.accounts || [];
  const oauthCfg = accountsData?.oauth_config || {};

  const handleConnect = async (platform: string) => {
    setErr('');
    try {
      const res = await api.startOAuth(platform);
      window.open(res.authorize_url, '_blank', 'width=640,height=720');
    } catch (e: any) {
      setErr(e.message);
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-panel border border-slate-800/90 rounded-xl p-5">
        <h2 className="text-base font-semibold text-white flex items-center gap-2">
          <Link2 className="w-5 h-5 text-sky-400" /> Local account connections
        </h2>
        <p className="text-xs text-slate-400 mt-1">
          These local slots are separate from hosted workspace accounts. Remote publishing stays disabled.
        </p>
      </div>

      {err && (
        <div className="bg-amber-500/15 border border-amber-500/30 text-amber-200 px-4 py-3 rounded-xl text-xs">
          {err}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {accounts.map((acct) => {
          const cfg = oauthCfg[acct.platform] || {};
          const connected = acct.status === 'connected';
          return (
            <div key={acct.id} className="bg-panel border border-slate-800/90 rounded-xl p-5 space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold text-white capitalize">{acct.platform}</h3>
                  <p className="text-xs text-slate-400">
                    {connected
                      ? `Connected as ${acct.account_name}`
                      : acct.status === 'export_only'
                        ? 'Export-Ready Spotlight Bundle Enabled'
                        : 'Not connected'}
                  </p>
                </div>
                <span
                  className={`px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                    connected
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : acct.status === 'export_only'
                        ? 'bg-sky-500/20 text-sky-300'
                        : 'bg-slate-800 text-slate-400'
                  }`}
                >
                  {acct.status}
                </span>
              </div>

              <div className="text-xs bg-slate-900/70 p-3 rounded-lg border border-slate-800 space-y-1">
                <div className="flex justify-between">
                  <span className="text-slate-400">OAuth Credentials (.env):</span>
                  <span className={cfg.configured ? 'text-emerald-400 font-semibold' : 'text-amber-400'}>
                    {cfg.configured ? 'Configured' : 'Pending Credentials'}
                  </span>
                </div>
                <p className="text-slate-500 text-[11px]">Scopes: {cfg.scopes}</p>
                <p className="text-slate-400 text-[11px]">{cfg.docs_note}</p>
              </div>

              <div className="flex gap-2">
                {!connected ? (
                  <button
                    disabled={!cfg.configured || acct.status === 'export_only'}
                    onClick={() => handleConnect(acct.platform)}
                    className="px-4 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold inline-flex items-center gap-1.5"
                  >
                    {acct.status === 'export_only'
                      ? 'Local export only'
                      : cfg.configured
                        ? 'Connect ' + acct.platform
                        : 'OAuth unavailable'}
                  </button>
                ) : (
                  <button
                    onClick={async () => {
                      await api.disconnectAccount(acct.platform);
                      onRefresh();
                    }}
                    className="px-4 py-2 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 text-xs font-semibold inline-flex items-center gap-1.5"
                  >
                    <Unlink className="w-3.5 h-3.5" /> Disconnect
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
