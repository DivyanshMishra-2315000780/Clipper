import React, { useEffect, useState } from 'react';
import { KeyRound, Save, Settings as SettingsIcon } from 'lucide-react';
import { api } from '../api';
import { Budget } from '../components/Budget';

interface Props {
  settingsData: any;
  presets: any;
  onRefresh: () => void;
}

export const SettingsPage: React.FC<Props> = ({ settingsData, presets, onRefresh }) => {
  const [appPrefs, setAppPrefs] = useState<Record<string, any>>({});
  const [envDraft, setEnvDraft] = useState<Record<string, string>>({});
  const [search, find] = useState('');
  const match = (words: string) => words.toLowerCase().includes(search.trim().toLowerCase());
  const resources = match(
    'render custom threads media resources responsiveness background processing balanced parallel',
  );
  const production = match(
    'clips shorts target duration production preferences publish schedule automation captions',
  );
  const providers = match(
    'AI keys providers oauth credentials model thumbnail whisper speech language server youtube',
  );
  const [savedMsg, setSavedMsg] = useState('');

  useEffect(() => {
    if (settingsData?.app_settings) {
      setAppPrefs(settingsData.app_settings);
    }
    if (settingsData?.runtime_config) {
      setEnvDraft((prev) => ({
        LLM_PROVIDER: settingsData.runtime_config.llm_provider || 'local_heuristic',
        LLM_MODEL: settingsData.runtime_config.llm_model || '',
        OLLAMA_BASE_URL: settingsData.runtime_config.ollama_base_url || 'http://127.0.0.1:11434',
        THUMBNAIL_PROVIDER: settingsData.runtime_config.thumbnail_provider || 'frame_studio',
        WHISPER_MODEL: settingsData.runtime_config.whisper_model || 'base',
        ...prev,
      }));
    }
  }, [settingsData]);

  const secretsStatus = settingsData?.secrets_status || {};

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavedMsg('');
    // Strip blank secret fields so existing .env keys aren't overwritten with empty strings
    const cleanedEnv: Record<string, string> = {};
    Object.entries(envDraft).forEach(([k, v]) => {
      if (
        v !== '' ||
        ['LLM_PROVIDER', 'LLM_MODEL', 'OLLAMA_BASE_URL', 'THUMBNAIL_PROVIDER', 'WHISPER_MODEL'].includes(k)
      ) {
        cleanedEnv[k] = v;
      }
    });
    await api.updateSettings({ app_settings: appPrefs, env_updates: cleanedEnv });
    setSavedMsg('Settings & server-side .env configuration saved.');
    onRefresh();
  };

  return (
    <form onSubmit={handleSave} className="space-y-6">
      <div className="bg-panel border border-slate-800/90 rounded-xl p-5 flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold text-white flex items-center gap-2">
            <SettingsIcon className="w-5 h-5 text-amber-400" /> Studio Preferences & Environment Configuration
          </h2>
          <p className="text-xs text-slate-400">
            API keys & OAuth secrets stay strictly server-side in `.env` and are never exposed to the browser.
          </p>
        </div>
        <button
          type="submit"
          className="px-5 py-2.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs inline-flex items-center gap-1.5"
        >
          <Save className="w-4 h-4" /> Save Settings
        </button>
      </div>

      {savedMsg && (
        <div className="bg-emerald-500/15 border border-emerald-500/30 text-emerald-200 px-4 py-2.5 rounded-xl text-xs">
          {savedMsg}
        </div>
      )}

      <input
        aria-label="Search settings"
        type="search"
        placeholder="Search settings by section or feature"
        value={search}
        onChange={(e) => find(e.target.value)}
        className="w-full bg-panel border border-slate-800 rounded-xl p-4 text-sm"
      />
      {!(resources || production || providers) && <p>No matching settings.</p>}
      {resources && <Budget />}
      {/* Production Preferences */}
      <div
        style={production ? undefined : { display: 'none' }}
        className="bg-panel border border-slate-800/90 rounded-xl p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs"
      >
        <div>
          <label className="block text-slate-400 mb-1">Daily Shorts Target</label>
          <input
            type="number"
            min={1}
            max={10}
            value={appPrefs.daily_shorts_target ?? 3}
            onChange={(e) => setAppPrefs({ ...appPrefs, daily_shorts_target: Number(e.target.value) })}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
          />
        </div>
        <div>
          <label className="block text-slate-400 mb-1">Min Story Duration (sec &ge;20)</label>
          <input
            type="number"
            min={20}
            max={90}
            value={appPrefs.preferred_min_duration ?? 25}
            onChange={(e) =>
              setAppPrefs({ ...appPrefs, preferred_min_duration: Math.max(20, Number(e.target.value)) })
            }
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
          />
        </div>
        <div>
          <label className="block text-slate-400 mb-1">Max Extended Duration (sec &le;120)</label>
          <input
            type="number"
            min={30}
            max={120}
            value={appPrefs.extended_max_duration ?? appPrefs.preferred_max_duration ?? 120}
            onChange={(e) =>
              setAppPrefs({
                ...appPrefs,
                extended_max_duration: Math.min(120, Number(e.target.value)),
                preferred_max_duration: Math.min(95, Number(e.target.value)),
              })
            }
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
          />
        </div>

        <div>
          <label className="block text-slate-400 mb-1">Default Editing Style</label>
          <select
            value={appPrefs.default_editing_style || 'podcast'}
            onChange={(e) => setAppPrefs({ ...appPrefs, default_editing_style: e.target.value })}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
          >
            {Object.entries(presets?.editing_styles || {}).map(([k, v]: [string, any]) => (
              <option key={k} value={k}>
                {v.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-slate-400 mb-1">Default Subtitle Preset</label>
          <select
            value={appPrefs.default_subtitle_preset || 'viral_podcast'}
            onChange={(e) => setAppPrefs({ ...appPrefs, default_subtitle_preset: e.target.value })}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
          >
            {Object.entries(presets?.subtitle_presets || {}).map(([k, v]: [string, any]) => (
              <option key={k} value={k}>
                {v.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-slate-400 mb-1">Language</label>
          <select
            value={appPrefs.default_language || 'en'}
            onChange={(e) => setAppPrefs({ ...appPrefs, default_language: e.target.value })}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
          >
            <option value="en">English</option>
            <option value="hi">Hindi</option>
            <option value="hinglish">Hinglish</option>
            <option value="mixed">Mixed Hindi-English</option>
          </select>
        </div>

        <div>
          <label className="block text-slate-400 mb-1">Video Quality</label>
          <select
            value={appPrefs.video_quality || '1080p'}
            onChange={(e) => setAppPrefs({ ...appPrefs, video_quality: e.target.value })}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
          >
            <option value="1080p">1080p Full HD</option>
            <option value="720p">720p Fast Render</option>
          </select>
        </div>

        <div>
          <label className="block text-slate-400 mb-1">Chunk Duration (seconds)</label>
          <input
            type="number"
            min={120}
            max={1800}
            value={appPrefs.chunk_seconds ?? 600}
            onChange={(e) => setAppPrefs({ ...appPrefs, chunk_seconds: Number(e.target.value) })}
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
          />
        </div>

        <div>
          <label className="block text-slate-400 mb-1">Storage Directory</label>
          <input
            disabled
            value={settingsData?.runtime_config?.storage_root || './storage'}
            className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-slate-400 font-mono"
          />
        </div>
      </div>

      {/* AI Providers & Server-side API Keys */}
      <div
        style={providers ? undefined : { display: 'none' }}
        className="bg-panel border border-slate-800/90 rounded-xl p-5 space-y-4 text-xs"
      >
        <h3 className="text-sm font-semibold text-white flex items-center gap-2">
          <KeyRound className="w-4 h-4 text-sky-400" /> AI Model Providers & Credentials (.env)
        </h3>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div>
            <label className="block text-slate-400 mb-1">LLM Provider</label>
            <select
              value={envDraft.LLM_PROVIDER || 'local_heuristic'}
              onChange={(e) => setEnvDraft({ ...envDraft, LLM_PROVIDER: e.target.value })}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
            >
              <option value="local_heuristic">Local Heuristic (Zero API Key)</option>
              <option value="ollama">Local Ollama (e.g. llama3.1 / llava)</option>
              <option value="openai">OpenAI (GPT-4o / Vision)</option>
              <option value="gemini">Google Gemini</option>
              <option value="anthropic">Anthropic Claude</option>
              <option value="openai_compatible">OpenAI-Compatible (LM Studio / vLLM)</option>
            </select>
          </div>
          <div>
            <label className="block text-slate-400 mb-1">LLM Model Override</label>
            <input
              value={envDraft.LLM_MODEL || ''}
              onChange={(e) => setEnvDraft({ ...envDraft, LLM_MODEL: e.target.value })}
              placeholder="e.g. gpt-4o-mini or gemini-2.0-flash"
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
            />
          </div>
          <div>
            <label className="block text-slate-400 mb-1">Whisper Speech Model</label>
            <select
              value={envDraft.WHISPER_MODEL || 'base'}
              onChange={(e) => setEnvDraft({ ...envDraft, WHISPER_MODEL: e.target.value })}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
            >
              <option value="tiny">tiny (Fastest)</option>
              <option value="base">base (Balanced)</option>
              <option value="small">small (Higher Accuracy)</option>
              <option value="medium">medium (Best Multilingual)</option>
            </select>
          </div>
          <div>
            <label className="block text-slate-400 mb-1">Ollama Base URL</label>
            <input
              value={envDraft.OLLAMA_BASE_URL || 'http://127.0.0.1:11434'}
              onChange={(e) => setEnvDraft({ ...envDraft, OLLAMA_BASE_URL: e.target.value })}
              placeholder="http://127.0.0.1:11434"
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white font-mono"
            />
          </div>
          <div>
            <label className="block text-slate-400 mb-1">Thumbnail Generator</label>
            <select
              value={envDraft.THUMBNAIL_PROVIDER || 'frame_studio'}
              onChange={(e) => setEnvDraft({ ...envDraft, THUMBNAIL_PROVIDER: e.target.value })}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
            >
              <option value="frame_studio">Local OpenCV + PIL Frame Studio</option>
              <option value="openai">OpenAI DALL-E 3</option>
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 pt-2">
          {[
            'OPENAI_API_KEY',
            'GEMINI_API_KEY',
            'ANTHROPIC_API_KEY',
            'YOUTUBE_API_KEY',
            'YOUTUBE_CLIENT_ID',
            'YOUTUBE_CLIENT_SECRET',
            'INSTAGRAM_CLIENT_ID',
            'INSTAGRAM_CLIENT_SECRET',
            'TIKTOK_CLIENT_KEY',
            'TIKTOK_CLIENT_SECRET',
          ].map((k) => {
            const st = secretsStatus[k];
            return (
              <div key={k}>
                <label className="flex justify-between text-slate-400 mb-1">
                  <span>{k}</span>
                  <span className={st?.configured ? 'text-emerald-400' : 'text-slate-500'}>
                    {st?.configured ? st.masked : 'Not set'}
                  </span>
                </label>
                <input
                  type="password"
                  value={envDraft[k] || ''}
                  onChange={(e) => setEnvDraft({ ...envDraft, [k]: e.target.value })}
                  placeholder={st?.configured ? 'Leave blank to keep existing' : 'Enter secret key'}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-white"
                />
              </div>
            );
          })}
        </div>
      </div>
    </form>
  );
};
