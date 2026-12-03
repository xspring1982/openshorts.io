import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    AlertTriangle, Check, ChevronDown, Cpu, Eye, EyeOff, Key, Loader2,
    RefreshCw, Server, Sparkles, Trash2, Zap,
} from 'lucide-react';
import { apiFetch } from '../lib/api';

/**
 * Settings → AI model.
 *
 * The provider/key live on the *server* (POST /api/models). The old card kept
 * the Gemini key in localStorage and sent it on every upload, so one stale
 * browser silently overrode a valid `.env` and survived every restart. Saving
 * here fixes that: every job and every CLI run reads the same settings.
 */
export default function ModelSettings({ initialApiKey = '', onSaved }) {
    const [cfg, setCfg] = useState(null);
    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState('');

    const [provider, setProvider] = useState('gemini');
    const [baseUrl, setBaseUrl] = useState('');
    const [model, setModel] = useState('');
    const [apiKey, setApiKey] = useState('');
    const [geminiKey, setGeminiKey] = useState('');
    const [geminiModel, setGeminiModel] = useState('');
    const [vision, setVision] = useState('auto');

    const [showKey, setShowKey] = useState(false);
    const [showGemini, setShowGemini] = useState(false);
    const [showAdvanced, setShowAdvanced] = useState(false);

    const [models, setModels] = useState([]);
    const [fetchingModels, setFetchingModels] = useState(false);
    const [testing, setTesting] = useState(false);
    const [testResult, setTestResult] = useState(null);
    const [saving, setSaving] = useState(false);
    const [notice, setNotice] = useState('');
    const [error, setError] = useState('');

    const presets = cfg?.presets || [];
    const preset = useMemo(
        () => presets.find((p) => p.id === provider) || presets[0] || null,
        [presets, provider]);

    const isGemini = preset?.kind === 'gemini';
    const hasSavedKey = Boolean(cfg?.saved?.has_api_key);
    const hasServerGemini = Boolean(cfg?.gemini?.hasKey);
    const needsKey = preset ? preset.needs_key : true;

    const hydrate = useCallback((data) => {
        if (!data) return;
        setCfg(data);
        const saved = data.saved || {};
        const pid = saved.provider || data.provider || 'gemini';
        const chosen = (data.presets || []).find((p) => p.id === pid) || {};
        setProvider(pid);
        setBaseUrl(saved.provider ? (saved.base_url || chosen.base_url || '')
            : (data.baseUrl || chosen.base_url || ''));
        setModel(saved.provider ? (saved.model || chosen.default_model || '')
            : (data.model || chosen.default_model || ''));
        setGeminiModel(saved.gemini_model || data.gemini?.model || '');
        setVision(saved.vision || data.vision || 'auto');
        setApiKey('');
        setGeminiKey('');
        setModels([]);
        setTestResult(null);
        // One-time migration: if the server has no key yet, offer the browser
        // key that was already working (it is never read again after Save).
        if (!saved.provider && !data.configured && pid === 'gemini' && initialApiKey) {
            setApiKey(initialApiKey);
        }
    }, [initialApiKey]);

    const load = useCallback(async () => {
        setLoading(true);
        setLoadError('');
        try {
            const res = await apiFetch('/api/models');
            if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`);
            hydrate(await res.json());
        } catch (e) {
            setLoadError(e.message || 'Could not load model settings.');
        } finally {
            setLoading(false);
        }
    }, [hydrate]);

    useEffect(() => { load(); }, [load]);

    const pickProvider = (pid) => {
        const next = presets.find((p) => p.id === pid);
        const prev = presets.find((p) => p.id === provider);
        setProvider(pid);
        setModels([]);
        setTestResult(null);
        setNotice('');
        setError('');
        setApiKey('');
        // Only move the default base URL/model when the user had not typed a
        // custom one (otherwise switching provider would wipe their endpoint).
        const baseIsDefault = !baseUrl || baseUrl === prev?.base_url || baseUrl === next?.base_url;
        const modelIsDefault = !model || model === prev?.default_model || model === next?.default_model;
        if (baseIsDefault) setBaseUrl(next?.base_url || '');
        if (modelIsDefault) setModel(next?.default_model || '');
    };

    const payload = (extra = {}) => {
        const body = {
            provider,
            base_url: baseUrl.trim(),
            model: model.trim(),
            vision,
            gemini_model: geminiModel.trim(),
            ...extra,
        };
        const key = apiKey.trim();
        if (key) body.api_key = key;
        const gkey = geminiKey.trim();
        if (gkey) body.gemini_key = gkey;
        return body;
    };

    const save = async () => {
        setSaving(true);
        setError('');
        setNotice('');
        try {
            const res = await apiFetch('/api/models', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload()),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
            hydrate(data.config);
            setNotice('Saved on the server — new jobs use this model immediately.');
            onSaved?.(data.config);
        } catch (e) {
            setError(e.message || 'Could not save.');
        } finally {
            setSaving(false);
        }
    };

    const reset = async () => {
        setSaving(true);
        setError('');
        setNotice('');
        try {
            const res = await apiFetch('/api/models', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ reset: true }),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
            hydrate(data.config);
            setNotice('Reverted to the server’s .env configuration.');
            onSaved?.(data.config);
        } catch (e) {
            setError(e.message || 'Could not reset.');
        } finally {
            setSaving(false);
        }
    };

    const fetchModels = async () => {
        setFetchingModels(true);
        setError('');
        try {
            const res = await apiFetch('/api/models/list', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload()),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
            setModels(data.models || []);
            if (!data.models?.length) setError('The endpoint returned no models.');
            else if (!model.trim()) setModel(data.models[0]);
        } catch (e) {
            setError(e.message || 'Could not list models.');
        } finally {
            setFetchingModels(false);
        }
    };

    const test = async () => {
        setTesting(true);
        setTestResult(null);
        setError('');
        try {
            const res = await apiFetch('/api/models/test', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload()),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
            setTestResult(data);
        } catch (e) {
            setTestResult({ ok: false, error: e.message || 'Test failed.' });
        } finally {
            setTesting(false);
        }
    };

    if (loading) {
        return (
            <div className="card p-6 mb-2 flex items-center gap-3 text-sm text-muted animate-fade">
                <Loader2 size={16} className="animate-spin text-brass" /> Loading model settings…
            </div>
        );
    }

    if (loadError) {
        return (
            <div className="card p-6 mb-2 animate-fade">
                <div className="flex items-center gap-2 text-sm text-danger">
                    <AlertTriangle size={16} /> {loadError}
                </div>
            </div>
        );
    }

    const sourceBadge = cfg?.source === 'server'
        ? 'Saved on this server'
        : cfg?.source === 'env'
            ? 'Using .env'
            : 'Not configured';

    return (
        <div className="card p-4 sm:p-6 mb-2 animate-fade">
            <div className="flex flex-wrap items-start justify-between gap-3 mb-5">
                <div className="flex items-start gap-3">
                    <div className="w-9 h-9 rounded-input bg-paper3 flex items-center justify-center shrink-0">
                        <Cpu size={16} className="text-brass" />
                    </div>
                    <div>
                        <h2 className="text-base font-medium text-ink lowercase">AI model</h2>
                        <p className="text-xs text-muted leading-relaxed mt-1">
                            Chooses the model that picks clips, writes hooks and (optionally) reads frames.
                            Any OpenAI-compatible server, Anthropic, or Gemini — no vendor lock-in.
                        </p>
                    </div>
                </div>
                <span className={cfg?.configured ? 'badge-ok' : 'badge-warn'}>
                    {cfg?.configured ? <><Check size={11} /> ready</> : 'needs setup'}
                </span>
            </div>

            {/* effective state */}
            <div className="rounded-input border border-rule bg-paper3/40 px-3 py-2.5 mb-5 text-xs text-muted flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="text-ink2 font-medium">{cfg?.providerLabel}</span>
                <span className="text-rule">·</span>
                <code className="text-ink2">{cfg?.model || 'default model'}</code>
                <span className="text-rule">·</span>
                <span>{sourceBadge}</span>
                {cfg?.gemini?.hasKey && (
                    <>
                        <span className="text-rule">·</span>
                        <span className="inline-flex items-center gap-1">
                            <Sparkles size={11} className="text-brass" /> frame analysis on
                        </span>
                    </>
                )}
            </div>

            {/* provider grid */}
            <p className="eyebrow mb-2">Provider</p>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 mb-5">
                {presets.map((p) => {
                    const selected = p.id === provider;
                    return (
                        <button
                            key={p.id}
                            type="button"
                            onClick={() => pickProvider(p.id)}
                            title={p.note || p.label}
                            className={`text-left px-3 py-2.5 rounded-input border transition-colors ${
                                selected
                                    ? 'border-brass bg-brass/10 text-ink'
                                    : 'border-rule bg-paper hover:border-rule2 text-ink2'
                            }`}
                        >
                            <span className="block text-sm font-medium truncate">{p.label}</span>
                            <span className="block readout mt-0.5">
                                {p.kind === 'gemini' ? 'native' : p.kind === 'anthropic' ? 'messages api' : 'openai-compatible'}
                            </span>
                        </button>
                    );
                })}
            </div>

            {/* fields */}
            <div className="space-y-4">
                <div>
                    <label className="block text-xs text-muted mb-1.5">
                        {isGemini ? 'Gemini API key' : 'API key'}
                        {!needsKey && <span className="text-muted"> (optional for this provider)</span>}
                    </label>
                    <div className="relative">
                        <input
                            type={showKey ? 'text' : 'password'}
                            value={apiKey}
                            onChange={(e) => { setApiKey(e.target.value); setNotice(''); }}
                            placeholder={hasSavedKey
                                ? `Saved: ${cfg?.apiKeyMasked} — type to replace`
                                : (preset?.key_hint || 'API key')}
                            className="input-field pr-12 font-mono"
                            autoComplete="off"
                            spellCheck="false"
                        />
                        <button
                            type="button"
                            onClick={() => setShowKey((v) => !v)}
                            className="absolute right-3 top-1/2 -translate-y-1/2 text-muted hover:text-ink transition-colors"
                            aria-label={showKey ? 'hide key' : 'show key'}
                        >
                            {showKey ? <EyeOff size={16} /> : <Eye size={16} />}
                        </button>
                    </div>
                    <div className="flex items-center justify-between gap-2 mt-1.5">
                        <p className="text-[11px] text-muted">
                            Stored only on this server (0600 file). Never sent back to the browser.
                        </p>
                        {hasSavedKey && needsKey && (
                            <button
                                type="button"
                                onClick={async () => {
                                    setApiKey('');
                                    setSaving(true);
                                    setError('');
                                    try {
                                        const res = await apiFetch('/api/models', {
                                            method: 'POST',
                                            headers: { 'Content-Type': 'application/json' },
                                            body: JSON.stringify({ ...payload(), api_key: '', clear_api_key: true }),
                                        });
                                        const data = await res.json().catch(() => ({}));
                                        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
                                        hydrate(data.config);
                                        setNotice('Saved key removed.');
                                        onSaved?.(data.config);
                                    } catch (e) {
                                        setError(e.message || 'Could not remove the key.');
                                    } finally {
                                        setSaving(false);
                                    }
                                }}
                                className="text-[11px] text-danger hover:underline shrink-0"
                            >
                                remove key
                            </button>
                        )}
                    </div>
                </div>

                {!isGemini && (
                    <div>
                        <label className="block text-xs text-muted mb-1.5">Base URL</label>
                        <input
                            type="url"
                            value={baseUrl}
                            onChange={(e) => { setBaseUrl(e.target.value); setNotice(''); }}
                            placeholder="https://api.example.com/v1"
                            className="input-field font-mono"
                            spellCheck="false"
                        />
                    </div>
                )}

                <div>
                    <div className="flex items-center justify-between gap-2 mb-1.5">
                        <label className="block text-xs text-muted">Model</label>
                        <button
                            type="button"
                            onClick={fetchModels}
                            disabled={fetchingModels}
                            className="text-[11px] text-brass hover:underline inline-flex items-center gap-1 disabled:opacity-50"
                        >
                            <RefreshCw size={11} className={fetchingModels ? 'animate-spin' : ''} />
                            {fetchingModels ? 'fetching…' : 'fetch models'}
                        </button>
                    </div>
                    <input
                        type="text"
                        value={model}
                        onChange={(e) => { setModel(e.target.value); setNotice(''); }}
                        placeholder={preset?.default_model || 'model id'}
                        className="input-field font-mono"
                        list={models.length ? 'model-options' : undefined}
                        spellCheck="false"
                    />
                    {models.length > 0 && (
                        <datalist id="model-options">
                            {models.map((m) => <option key={m} value={m} />)}
                        </datalist>
                    )}
                    {models.length > 0 && (
                        <p className="text-[11px] text-muted mt-1">
                            {models.length} model{models.length === 1 ? '' : 's'} available — start typing or pick one.
                        </p>
                    )}
                </div>

                {/* advanced */}
                <button
                    type="button"
                    onClick={() => setShowAdvanced((v) => !v)}
                    className="flex items-center gap-1.5 text-xs text-muted hover:text-ink transition-colors"
                >
                    <ChevronDown size={14} className={`transition-transform ${showAdvanced ? 'rotate-180' : ''}`} />
                    Frame analysis &amp; advanced
                </button>

                {showAdvanced && (
                    <div className="rounded-input border border-rule bg-paper3/30 p-4 space-y-4">
                        <div>
                            <label className="block text-xs text-muted mb-1.5">
                                Who reads video frames (layout, burned-in subtitles, screen detection)
                            </label>
                            <select
                                value={vision}
                                onChange={(e) => setVision(e.target.value)}
                                className="input-field"
                            >
                                <option value="auto">Auto — Gemini when available, otherwise this provider</option>
                                <option value="gemini">Gemini only (most reliable)</option>
                                <option value="provider">This provider (needs vision support)</option>
                            </select>
                            <p className="text-[11px] text-muted mt-1.5 leading-relaxed">
                                Silent videos and thumbnails still require a Gemini key. Text-only models
                                (most Llama/DeepSeek variants) cannot read frames: keep Auto.
                            </p>
                        </div>

                        {!isGemini && (
                            <div>
                                <label className="block text-xs text-muted mb-1.5">
                                    Gemini key for frame analysis (optional)
                                    {hasServerGemini && <span className="text-ok"> · saved</span>}
                                </label>
                                <div className="relative">
                                    <input
                                        type={showGemini ? 'text' : 'password'}
                                        value={geminiKey}
                                        onChange={(e) => { setGeminiKey(e.target.value); setNotice(''); }}
                                        placeholder={hasServerGemini ? `Saved: ${cfg?.gemini?.masked}` : 'AQ… or AIza…'}
                                        className="input-field pr-12 font-mono"
                                        autoComplete="off"
                                        spellCheck="false"
                                    />
                                    <button
                                        type="button"
                                        onClick={() => setShowGemini((v) => !v)}
                                        className="absolute right-3 top-1/2 -translate-y-1/2 text-muted hover:text-ink transition-colors"
                                        aria-label={showGemini ? 'hide key' : 'show key'}
                                    >
                                        {showGemini ? <EyeOff size={16} /> : <Eye size={16} />}
                                    </button>
                                </div>
                            </div>
                        )}

                        <div>
                            <label className="block text-xs text-muted mb-1.5">Gemini model (frame analysis)</label>
                            <input
                                type="text"
                                value={geminiModel}
                                onChange={(e) => setGeminiModel(e.target.value)}
                                placeholder="gemini-flash-lite-latest"
                                className="input-field font-mono"
                                spellCheck="false"
                            />
                        </div>
                    </div>
                )}
            </div>

            {error && (
                <div className="mt-4 rounded-input border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger flex items-start gap-2">
                    <AlertTriangle size={14} className="mt-0.5 shrink-0" />
                    <span className="break-words min-w-0">{error}</span>
                </div>
            )}

            {testResult && (
                <div className={`mt-4 rounded-input border px-3 py-2 text-xs flex items-start gap-2 ${
                    testResult.ok
                        ? 'border-ok/40 bg-ok/10 text-ok'
                        : 'border-danger/40 bg-danger/10 text-danger'
                }`}>
                    {testResult.ok ? <Zap size={14} className="mt-0.5 shrink-0" /> : <AlertTriangle size={14} className="mt-0.5 shrink-0" />}
                    <span className="break-words min-w-0">
                        {testResult.ok
                            ? <>Connected — <b>{testResult.model}</b> replied in {testResult.latencyMs} ms.</>
                            : testResult.error}
                    </span>
                </div>
            )}

            {notice && (
                <div className="mt-4 rounded-input border border-ok/40 bg-ok/10 px-3 py-2 text-xs text-ok flex items-center gap-2">
                    <Check size={14} /> {notice}
                </div>
            )}

            <div className="flex flex-wrap items-center gap-2 mt-5">
                <button onClick={save} disabled={saving} className="btn-primary py-2 px-5 text-sm">
                    {saving ? <Loader2 size={15} className="animate-spin" /> : <Server size={15} />}
                    {saving ? 'saving…' : 'Save to server'}
                </button>
                <button onClick={test} disabled={testing} className="btn-quiet py-2 px-4 text-sm">
                    {testing ? <Loader2 size={14} className="animate-spin" /> : <Zap size={14} />}
                    {testing ? 'testing…' : 'Test connection'}
                </button>
                {cfg?.source === 'server' && (
                    <button onClick={reset} disabled={saving} className="btn-danger py-2 px-3 text-xs ml-auto">
                        <Trash2 size={13} /> Use .env instead
                    </button>
                )}
            </div>

            {preset?.docs && (
                <p className="mt-4 text-[11px] text-muted">
                    <Key size={11} className="inline -mt-0.5 mr-1" />
                    Get a key: <a href={preset.docs} target="_blank" rel="noopener noreferrer"
                        className="text-brass hover:underline">{preset.docs.replace(/^https?:\/\//, '').split('/')[0]} ↗</a>
                    <span className="mx-1.5 text-rule">·</span>
                    Changes apply to the next job; no restart needed.
                </p>
            )}
        </div>
    );
}
