import React, { useState, useEffect, useCallback } from 'react';
import { X, Database, Zap, RefreshCw, Check, AlertCircle, Loader2, Settings, LogOut, Key, ExternalLink, SlidersHorizontal, Shield } from 'lucide-react';
import { ValidationRulesPanel } from './ValidationRulesPanel';
import { ThresholdPanel } from './ThresholdPanel';
import type { ThresholdConfig } from '../types/chat';

// API base URL
const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

interface DataProvider {
  id: string;
  name: string;
  type: string;
  url?: string;
  bucket?: string;
  region?: string;
  is_default?: boolean;
}

interface SettingsState {
  datahub: {
    url: string;
    default_provider_id: string | null;
  };
  scaleout: {
    url: string;
    username: string;
    password_set: boolean;
    data_provider_id: string | null;
    data_provider_url: string | null;
  };
  osdu?: {
    url: string;
    tenant_id: string;
    client_id: string;
    data_partition_id: string;
    sdms_base_path: string;
    active_profile: string;
    profiles: Record<string, {
      name: string;
      url: string;
      tenant_id: string;
      client_id: string;
      data_partition_id: string;
      has_credentials: boolean;
    }>;
  };
}

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function SettingsModal({ isOpen, onClose }: SettingsModalProps) {
  const [activeTab, setActiveTab] = useState<'datahub' | 'scaleout' | 'osdu' | 'thresholds' | 'rules'>('datahub');
  const [settings, setSettings] = useState<SettingsState | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // DataHub state
  const [datahubUrl, setDatahubUrl] = useState('');
  const [datahubProviders, setDatahubProviders] = useState<DataProvider[]>([]);
  const [selectedProvider, setSelectedProvider] = useState<string>('');
  const [testingConnection, setTestingConnection] = useState(false);
  const [connectionStatus, setConnectionStatus] = useState<'unknown' | 'connected' | 'error'>('unknown');
  const [loadingProviders, setLoadingProviders] = useState(false);
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [authLoading, setAuthLoading] = useState(false);
  const [authMethod, setAuthMethod] = useState<string>('');
  const [manualToken, setManualToken] = useState('');
  const [showInstructions, setShowInstructions] = useState(false);

  // ScaleOut state
  const [scaleoutUrl, setScaleoutUrl] = useState('');
  const [scaleoutUsername, setScaleoutUsername] = useState('');
  const [scaleoutPassword, setScaleoutPassword] = useState('');
  const [scaleoutDataProviderId, setScaleoutDataProviderId] = useState<string>('');
  const [scaleoutDataProviderUrl, setScaleoutDataProviderUrl] = useState<string>('');

  // OSDU state
  const [osduActiveProfile, setOsduActiveProfile] = useState('adme');
  const [osduProfiles, setOsduProfiles] = useState<Record<string, any>>({});
  const [osduUrl, setOsduUrl] = useState('');
  const [osduTenantId, setOsduTenantId] = useState('');
  const [osduClientId, setOsduClientId] = useState('');
  const [osduPartition, setOsduPartition] = useState('opendes');
  const [osduTestingConnection, setOsduTestingConnection] = useState(false);
  const [osduConnectionStatus, setOsduConnectionStatus] = useState<'unknown' | 'connected' | 'error'>('unknown');
  const [osduAuthenticated, setOsduAuthenticated] = useState(false);
  const [osduAuthMethod, setOsduAuthMethod] = useState<string>('');
  const [osduManualToken, setOsduManualToken] = useState('');
  const [osduAuthLoading, setOsduAuthLoading] = useState(false);

  // Thresholds state
  const [thresholds, setThresholds] = useState<ThresholdConfig | null>(null);
  const [thresholdDefaults, setThresholdDefaults] = useState<ThresholdConfig | null>(null);
  const [resettingThresholds, setResettingThresholds] = useState(false);

  // Load settings on mount
  useEffect(() => {
    if (isOpen) {
      loadSettings();
      checkAuthStatus();
      checkOsduAuthStatus();
      loadThresholds();
    }
  }, [isOpen]);

  const checkAuthStatus = async () => {
    try {
      const response = await fetch(`${API_BASE}/api/settings/datahub/auth-status`);
      if (response.ok) {
        const data = await response.json();
        setIsAuthenticated(data.authenticated);
        setAuthMethod(data.auth_method || '');
      }
    } catch (e) {
      // Ignore errors
    }
  };

  const handleLogout = async () => {
    setAuthLoading(true);
    try {
      await fetch(`${API_BASE}/api/settings/datahub/logout`, { method: 'POST' });
      setIsAuthenticated(false);
      setAuthMethod('');
      setDatahubProviders([]);
      setConnectionStatus('unknown');
      setManualToken('');
      setShowInstructions(false);
      setSuccess('Logged out from DataHub');
    } catch (e) {
      setError('Failed to logout');
    } finally {
      setAuthLoading(false);
    }
  };

  const handleOpenDataHub = () => {
    // Open DataHub in a new tab for the user to login via SSO
    const store = settings?.datahub?.url || 'https://datahub-qa-uat-1-1-31.azure.bluware.com';
    window.open(store, '_blank', 'noopener,noreferrer');
    setShowInstructions(true);
  };

  const handleManualToken = async () => {
    if (!manualToken.trim()) {
      setError('Please paste a token');
      return;
    }
    setAuthLoading(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/api/settings/datahub/cli-token`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: manualToken.trim() })
      });
      const data = await response.json();
      if (data.success) {
        setIsAuthenticated(true);
        setAuthMethod('manual');
        setManualToken('');
        setShowInstructions(false);
        setSuccess('Token set successfully');
        loadDataProviders();
      } else {
        setError(data.error || 'Failed to set token');
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to set token');
    } finally {
      setAuthLoading(false);
    }
  };

  const checkOsduAuthStatus = async () => {
    try {
      const response = await fetch(`${API_BASE}/api/settings/osdu/auth-status`);
      if (response.ok) {
        const data = await response.json();
        setOsduAuthenticated(data.authenticated);
        setOsduAuthMethod(data.method || '');
      }
    } catch (e) {
      // Ignore errors
    }
  };

  const testOsduConnection = async () => {
    setOsduTestingConnection(true);
    setOsduConnectionStatus('unknown');
    try {
      const response = await fetch(`${API_BASE}/api/settings/osdu/test`, {
        method: 'POST',
      });
      const data = await response.json();
      if (data.connected) {
        setOsduConnectionStatus('connected');
        setSuccess('Connected to AWS EDI platform');
      } else {
        setOsduConnectionStatus('error');
        setError(data.message || 'AWS EDI connection failed');
      }
    } catch (e) {
      setOsduConnectionStatus('error');
      setError(e instanceof Error ? e.message : 'AWS EDI connection test failed');
    } finally {
      setOsduTestingConnection(false);
    }
  };

  const handleOsduProfileChange = (profileName: string) => {
    setOsduActiveProfile(profileName);
    const profile = osduProfiles[profileName];
    if (profile) {
      setOsduUrl(profile.url || '');
      setOsduTenantId(profile.tenant_id || '');
      setOsduClientId(profile.client_id || '');
      setOsduPartition(profile.data_partition_id || 'opendes');
    }
  };

  const handleOsduManualToken = async () => {
    if (!osduManualToken.trim()) {
      setError('Please paste a token');
      return;
    }
    setOsduAuthLoading(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/api/settings/osdu/token`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: osduManualToken.trim() })
      });
      const data = await response.json();
      if (data.success) {
        setOsduAuthenticated(true);
        setOsduAuthMethod('ManualTokenProvider');
        setOsduManualToken('');
        setSuccess('AWS EDI token set successfully');
      } else {
        setError(data.error || 'Failed to set AWS EDI token');
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to set AWS EDI token');
    } finally {
      setOsduAuthLoading(false);
    }
  };

  const loadSettings = async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/api/settings`);
      if (!response.ok) throw new Error('Failed to load settings');
      const data = await response.json();
      setSettings(data);

      // Initialize form values
      setDatahubUrl(data.datahub.url || '');
      setSelectedProvider(data.datahub.default_provider_id || '');
      setScaleoutUrl(data.scaleout.url || '');
      setScaleoutUsername(data.scaleout.username || '');
      setScaleoutDataProviderId(data.scaleout.data_provider_id || '');
      setScaleoutDataProviderUrl(data.scaleout.data_provider_url || '');

      // Initialize OSDU values from active profile
      if (data.osdu) {
        setOsduActiveProfile(data.osdu.active_profile || 'adme');
        setOsduProfiles(data.osdu.profiles || {});
        setOsduUrl(data.osdu.url || '');
        setOsduTenantId(data.osdu.tenant_id || '');
        setOsduClientId(data.osdu.client_id || '');
        setOsduPartition(data.osdu.data_partition_id || 'opendes');
      }

      // Load DataHub providers
      if (data.datahub.url) {
        loadDataProviders();
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unknown error');
    } finally {
      setLoading(false);
    }
  };

  const loadThresholds = async () => {
    try {
      const response = await fetch(`${API_BASE}/api/settings/thresholds`);
      if (response.ok) {
        const data = await response.json();
        setThresholds(data.thresholds);
        setThresholdDefaults(data.defaults);
        // thresholds loaded fresh
      }
    } catch (e) {
      // Ignore - thresholds tab will show loading state
    }
  };

  const handleThresholdChange = (category: string, field: string, value: any) => {
    if (!thresholds) return;
    setThresholds(prev => {
      if (!prev) return prev;
      return {
        ...prev,
        [category]: {
          ...(prev as any)[category],
          [field]: value,
        },
      };
    });
    // mark unsaved
  };

  const handleResetThresholdCategory = (category: string) => {
    if (!thresholdDefaults) return;
    setThresholds(prev => {
      if (!prev) return prev;
      return {
        ...prev,
        [category]: { ...(thresholdDefaults as any)[category] },
      };
    });
    // mark unsaved
  };

  const saveThresholds = async () => {
    if (!thresholds) return;
    setSaving(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/api/settings/thresholds`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(thresholds),
      });
      if (!response.ok) throw new Error('Failed to save thresholds');
      setSuccess('Thresholds saved successfully');
      setTimeout(() => setSuccess(null), 3000);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save thresholds');
    } finally {
      setSaving(false);
    }
  };

  const resetAllThresholds = async () => {
    setResettingThresholds(true);
    setError(null);
    try {
      const response = await fetch(`${API_BASE}/api/settings/thresholds/reset`, { method: 'POST' });
      if (!response.ok) throw new Error('Failed to reset thresholds');
      await loadThresholds();
      setSuccess('Thresholds reset to SDD defaults');
      setTimeout(() => setSuccess(null), 3000);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to reset thresholds');
    } finally {
      setResettingThresholds(false);
    }
  };

  const loadDataProviders = async () => {
    setLoadingProviders(true);
    try {
      const response = await fetch(`${API_BASE}/api/settings/datahub/providers`);
      if (response.ok) {
        const data = await response.json();
        setDatahubProviders(data.providers || []);
        setConnectionStatus('connected');
      } else {
        setConnectionStatus('error');
      }
    } catch (e) {
      setConnectionStatus('error');
    } finally {
      setLoadingProviders(false);
    }
  };

  const testDataHubConnection = async () => {
    setTestingConnection(true);
    setConnectionStatus('unknown');
    try {
      const response = await fetch(`${API_BASE}/api/settings/datahub/test`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: datahubUrl })
      });
      const data = await response.json();
      if (data.connected) {
        setConnectionStatus('connected');
        setSuccess(`Connected to DataHub. Found ${data.provider_count} data providers.`);
        loadDataProviders();
      } else {
        setConnectionStatus('error');
        setError(data.error || 'Connection failed');
      }
    } catch (e) {
      setConnectionStatus('error');
      setError(e instanceof Error ? e.message : 'Connection test failed');
    } finally {
      setTestingConnection(false);
    }
  };

  const saveSettings = async () => {
    // Thresholds has its own save path
    if (activeTab === 'thresholds') {
      await saveThresholds();
      return;
    }

    setSaving(true);
    setError(null);
    setSuccess(null);

    try {
      const updatePayload: any = {};

      if (activeTab === 'datahub') {
        updatePayload.datahub = {
          url: datahubUrl,
          default_provider_id: selectedProvider || null
        };
      } else if (activeTab === 'osdu') {
        updatePayload.osdu = {
          active_profile: osduActiveProfile,
          url: osduUrl,
          tenant_id: osduTenantId,
          client_id: osduClientId,
          data_partition_id: osduPartition,
        };
      } else {
        updatePayload.scaleout = {
          url: scaleoutUrl,
          username: scaleoutUsername,
          data_provider_id: scaleoutDataProviderId,
          data_provider_url: scaleoutDataProviderUrl
        };
        if (scaleoutPassword) {
          updatePayload.scaleout.password = scaleoutPassword;
        }
      }

      const response = await fetch(`${API_BASE}/api/settings`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updatePayload)
      });

      if (!response.ok) throw new Error('Failed to save settings');

      setSuccess('Settings saved successfully');
      setTimeout(() => setSuccess(null), 3000);

      // Reload settings
      loadSettings();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save settings');
    } finally {
      setSaving(false);
    }
  };

  const handleProviderSelect = (providerId: string) => {
    setSelectedProvider(providerId);
    const provider = datahubProviders.find(p => p.id === providerId);
    if (provider) {
      // Auto-fill ScaleOut data provider if applicable
      if (provider.url) {
        setScaleoutDataProviderId(providerId);
        setScaleoutDataProviderUrl(provider.url);
      }
    }
  };

  if (!isOpen) return null;

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(0, 0, 0, 0.6)',
        zIndex: 1000,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '20px'
      }}
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        style={{
          backgroundColor: '#2c323a',
          borderRadius: '12px',
          border: '1px solid rgba(255, 255, 255, 0.1)',
          width: '100%',
          maxWidth: '640px',
          maxHeight: '90vh',
          overflow: 'hidden',
          display: 'flex',
          flexDirection: 'column'
        }}
      >
        {/* Header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '16px 20px',
            borderBottom: '1px solid rgba(255, 255, 255, 0.1)'
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Settings size={20} color="#cedfe7" />
            <h2 style={{ color: '#cedfe7', fontSize: '18px', fontWeight: 600, margin: 0 }}>
              Settings
            </h2>
          </div>
          <button
            onClick={onClose}
            aria-label="Close settings"
            title="Close"
            style={{
              background: 'none',
              border: 'none',
              padding: '4px',
              cursor: 'pointer',
              color: '#9ca3af',
              borderRadius: '4px'
            }}
          >
            <X size={20} />
          </button>
        </div>

        {/* Tabs */}
        <div
          style={{
            display: 'flex',
            borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
            backgroundColor: '#3a4149'
          }}
        >
          <button
            onClick={() => setActiveTab('datahub')}
            style={{
              flex: 1,
              padding: '12px 16px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              border: 'none',
              backgroundColor: activeTab === 'datahub' ? '#2c323a' : 'transparent',
              color: activeTab === 'datahub' ? '#cedfe7' : '#9ca3af',
              cursor: 'pointer',
              borderBottom: activeTab === 'datahub' ? '2px solid #1976d2' : '2px solid transparent',
              fontSize: '14px',
              fontWeight: 500,
              transition: 'all 0.2s'
            }}
          >
            <Database size={16} />
            DataHub
          </button>
          <button
            onClick={() => setActiveTab('scaleout')}
            style={{
              flex: 1,
              padding: '12px 16px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              border: 'none',
              backgroundColor: activeTab === 'scaleout' ? '#2c323a' : 'transparent',
              color: activeTab === 'scaleout' ? '#cedfe7' : '#9ca3af',
              cursor: 'pointer',
              borderBottom: activeTab === 'scaleout' ? '2px solid #1976d2' : '2px solid transparent',
              fontSize: '14px',
              fontWeight: 500,
              transition: 'all 0.2s'
            }}
          >
            <Zap size={16} />
            ScaleOut
          </button>
          <button
            onClick={() => setActiveTab('osdu')}
            style={{
              flex: 1,
              padding: '12px 16px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              border: 'none',
              backgroundColor: activeTab === 'osdu' ? '#2c323a' : 'transparent',
              color: activeTab === 'osdu' ? '#cedfe7' : '#9ca3af',
              cursor: 'pointer',
              borderBottom: activeTab === 'osdu' ? '2px solid #1976d2' : '2px solid transparent',
              fontSize: '14px',
              fontWeight: 500,
              transition: 'all 0.2s'
            }}
          >
            <img
              src="/edi-logo.png"
              alt="AWS EDI"
              title="AWS Energy Data Insights"
              style={{ height: '22px', verticalAlign: 'middle' }}
            />
          </button>
          <button
            onClick={() => setActiveTab('thresholds')}
            style={{
              flex: 1,
              padding: '12px 16px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              border: 'none',
              backgroundColor: activeTab === 'thresholds' ? '#2c323a' : 'transparent',
              color: activeTab === 'thresholds' ? '#cedfe7' : '#9ca3af',
              cursor: 'pointer',
              borderBottom: activeTab === 'thresholds' ? '2px solid #1976d2' : '2px solid transparent',
              fontSize: '14px',
              fontWeight: 500,
              transition: 'all 0.2s'
            }}
          >
            <SlidersHorizontal size={16} />
            Thresholds
          </button>
          <button
            onClick={() => setActiveTab('rules')}
            style={{
              flex: 1,
              padding: '12px 16px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              border: 'none',
              backgroundColor: activeTab === 'rules' ? '#2c323a' : 'transparent',
              color: activeTab === 'rules' ? '#cedfe7' : '#9ca3af',
              cursor: 'pointer',
              borderBottom: activeTab === 'rules' ? '2px solid #1976d2' : '2px solid transparent',
              fontSize: '14px',
              fontWeight: 500,
              transition: 'all 0.2s'
            }}
          >
            <Shield size={16} />
            Rules
          </button>
        </div>

        {/* Content */}
        <div style={{ flex: 1, overflow: 'auto', padding: '20px' }}>
          {loading ? (
            <div style={{ display: 'flex', justifyContent: 'center', padding: '40px' }}>
              <Loader2 size={24} className="animate-spin" color="#cedfe7" />
            </div>
          ) : (
            <>
              {/* DataHub Tab */}
              {activeTab === 'datahub' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
                  {/* Authentication Status */}
                  <div style={{
                    padding: '12px 16px',
                    backgroundColor: isAuthenticated ? 'rgba(34, 197, 94, 0.1)' : 'rgba(59, 130, 246, 0.1)',
                    border: `1px solid ${isAuthenticated ? 'rgba(34, 197, 94, 0.3)' : 'rgba(59, 130, 246, 0.3)'}`,
                    borderRadius: '8px'
                  }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                        {isAuthenticated ? (
                          <>
                            <Check size={18} color="#22c55e" />
                            <div>
                              <span style={{ color: '#22c55e', fontSize: '14px', fontWeight: 500 }}>
                                Authenticated
                              </span>
                              {authMethod && (
                                <span style={{ color: '#9ca3af', fontSize: '12px', marginLeft: '8px' }}>
                                  via {authMethod === 'manual' ? 'Bearer token' : authMethod}
                                </span>
                              )}
                            </div>
                          </>
                        ) : (
                          <>
                            <AlertCircle size={18} color="#3b82f6" />
                            <span style={{ color: '#93c5fd', fontSize: '14px' }}>
                              Login required for DataHub access
                            </span>
                          </>
                        )}
                      </div>
                      {isAuthenticated && (
                        <button
                          onClick={handleLogout}
                          disabled={authLoading}
                          style={{
                            padding: '6px 12px',
                            backgroundColor: '#4b5563',
                            border: 'none',
                            borderRadius: '6px',
                            color: '#fff',
                            fontSize: '12px',
                            cursor: authLoading ? 'not-allowed' : 'pointer',
                            display: 'flex',
                            alignItems: 'center',
                            gap: '4px'
                          }}
                        >
                          {authLoading ? <Loader2 size={12} className="animate-spin" /> : <LogOut size={12} />}
                          Logout
                        </button>
                      )}
                    </div>

                    {/* Auth method (when not authenticated) */}
                    {!isAuthenticated && (
                      <div style={{ marginTop: '12px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                        {/* Step 1: Open DataHub */}
                        <button
                          onClick={handleOpenDataHub}
                          style={{
                            padding: '10px 16px',
                            backgroundColor: '#1976d2',
                            border: 'none',
                            borderRadius: '6px',
                            color: '#fff',
                            fontSize: '13px',
                            fontWeight: 500,
                            cursor: 'pointer',
                            display: 'flex',
                            alignItems: 'center',
                            gap: '8px',
                            width: '100%',
                            justifyContent: 'center'
                          }}
                        >
                          <ExternalLink size={14} />
                          Open DataHub (login via SSO)
                        </button>

                        {/* Instructions (shown after clicking Open DataHub) */}
                        {showInstructions && (
                          <div style={{
                            padding: '12px',
                            backgroundColor: '#374151',
                            borderRadius: '8px',
                            fontSize: '12px',
                            color: '#9ca3af',
                            lineHeight: '1.6'
                          }}>
                            <p style={{ margin: '0 0 6px 0', color: '#d1d5db', fontWeight: 500, fontSize: '13px' }}>
                              After logging in to DataHub:
                            </p>
                            <ol style={{ margin: 0, paddingLeft: '16px' }}>
                              <li>Open DevTools (F12) &gt; Network tab</li>
                              <li>Refresh the DataHub page</li>
                              <li>Click any API request (e.g. <code style={{ color: '#93c5fd' }}>data-providers</code>)</li>
                              <li>Copy the <code style={{ color: '#93c5fd' }}>Authorization</code> header value (after "Bearer ")</li>
                              <li>Paste it below</li>
                            </ol>
                          </div>
                        )}

                        {/* Token input (always visible) */}
                        <div>
                          <label style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#9ca3af', fontSize: '12px', marginBottom: '6px' }}>
                            <Key size={12} />
                            Bearer Token
                          </label>
                          <div style={{ display: 'flex', gap: '8px' }}>
                            <input
                              type="password"
                              value={manualToken}
                              onChange={(e) => setManualToken(e.target.value)}
                              placeholder="Paste Bearer token here..."
                              style={{
                                flex: 1,
                                padding: '8px 10px',
                                backgroundColor: '#3a4149',
                                border: '1px solid rgba(255, 255, 255, 0.2)',
                                borderRadius: '6px',
                                color: '#f4f4f4',
                                fontSize: '13px',
                                outline: 'none'
                              }}
                              onKeyDown={(e) => e.key === 'Enter' && handleManualToken()}
                            />
                            <button
                              onClick={handleManualToken}
                              disabled={authLoading || !manualToken.trim()}
                              style={{
                                padding: '8px 14px',
                                backgroundColor: manualToken.trim() ? '#1976d2' : '#4b5563',
                                border: 'none',
                                borderRadius: '6px',
                                color: '#fff',
                                fontSize: '13px',
                                cursor: !manualToken.trim() || authLoading ? 'not-allowed' : 'pointer'
                              }}
                            >
                              {authLoading ? <Loader2 size={14} className="animate-spin" /> : 'Set'}
                            </button>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* DataHub URL */}
                  <div>
                    <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                      DataHub URL
                    </label>
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <input
                        type="text"
                        value={datahubUrl}
                        onChange={(e) => setDatahubUrl(e.target.value)}
                        placeholder="https://datahub-qa-uat-1-1-31.azure.bluware.com"
                        style={{
                          flex: 1,
                          padding: '10px 12px',
                          backgroundColor: '#3a4149',
                          border: '1px solid rgba(255, 255, 255, 0.2)',
                          borderRadius: '6px',
                          color: '#f4f4f4',
                          fontSize: '14px',
                          outline: 'none'
                        }}
                      />
                      <button
                        onClick={testDataHubConnection}
                        disabled={testingConnection || !datahubUrl}
                        style={{
                          padding: '10px 16px',
                          backgroundColor: testingConnection ? '#6b7280' : '#1976d2',
                          border: 'none',
                          borderRadius: '6px',
                          color: '#fff',
                          fontSize: '14px',
                          cursor: testingConnection ? 'not-allowed' : 'pointer',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          whiteSpace: 'nowrap'
                        }}
                      >
                        {testingConnection ? (
                          <Loader2 size={16} className="animate-spin" />
                        ) : (
                          <RefreshCw size={16} />
                        )}
                        Test
                      </button>
                    </div>
                    {connectionStatus !== 'unknown' && (
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          marginTop: '8px',
                          fontSize: '13px',
                          color: connectionStatus === 'connected' ? '#22c55e' : '#ef4444'
                        }}
                      >
                        {connectionStatus === 'connected' ? (
                          <>
                            <Check size={14} />
                            Connected - {datahubProviders.length} data providers found
                          </>
                        ) : (
                          <>
                            <AlertCircle size={14} />
                            Connection failed
                          </>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Data Providers */}
                  <div>
                    <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                      Default Data Provider
                    </label>
                    {loadingProviders ? (
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#9ca3af', fontSize: '14px' }}>
                        <Loader2 size={16} className="animate-spin" />
                        Loading providers...
                      </div>
                    ) : datahubProviders.length > 0 ? (
                      <select
                        value={selectedProvider}
                        onChange={(e) => handleProviderSelect(e.target.value)}
                        style={{
                          width: '100%',
                          padding: '10px 12px',
                          backgroundColor: '#3a4149',
                          border: '1px solid rgba(255, 255, 255, 0.2)',
                          borderRadius: '6px',
                          color: '#f4f4f4',
                          fontSize: '14px',
                          outline: 'none'
                        }}
                      >
                        <option value="">Select a data provider</option>
                        {datahubProviders.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.name} ({p.type}) {p.bucket ? `- ${p.bucket}` : ''}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <div style={{
                        backgroundColor: 'rgba(59, 130, 246, 0.1)',
                        border: '1px solid rgba(59, 130, 246, 0.3)',
                        borderRadius: '6px',
                        padding: '12px',
                        color: '#93c5fd',
                        fontSize: '13px'
                      }}>
                        <p style={{ margin: '0 0 8px 0' }}>
                          <strong>DataHub authentication required</strong>
                        </p>
                        <p style={{ margin: 0, color: '#9ca3af' }}>
                          DataHub requires OAuth login. You can still use ScaleOut by configuring the VDS Data Provider URL directly in the ScaleOut tab.
                        </p>
                      </div>
                    )}
                    <p style={{ color: '#6b7280', fontSize: '12px', marginTop: '6px' }}>
                      Select the default storage location for VDS datasets used in ScaleOut workflows.
                    </p>
                  </div>
                </div>
              )}

              {/* OSDU Tab */}
              {activeTab === 'osdu' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
                  {/* Profile Selector */}
                  {Object.keys(osduProfiles).length > 0 && (
                    <div>
                      <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                        Connection Profile
                      </label>
                      <select
                        value={osduActiveProfile}
                        onChange={(e) => handleOsduProfileChange(e.target.value)}
                        style={{
                          width: '100%',
                          padding: '10px 12px',
                          backgroundColor: '#3a4149',
                          border: '1px solid rgba(255, 255, 255, 0.2)',
                          borderRadius: '6px',
                          color: '#f4f4f4',
                          fontSize: '14px',
                          outline: 'none'
                        }}
                      >
                        {Object.entries(osduProfiles).map(([key, profile]) => (
                          <option key={key} value={key}>
                            {(profile as any).name || key} {(profile as any).has_credentials ? '(auto-auth)' : ''}
                          </option>
                        ))}
                      </select>
                      <p style={{ color: '#6b7280', fontSize: '12px', marginTop: '6px' }}>
                        {osduProfiles[osduActiveProfile]?.has_credentials
                          ? 'This profile auto-authenticates using client credentials on startup.'
                          : 'This profile requires a manual Bearer token.'}
                      </p>
                    </div>
                  )}

                  {/* OSDU Auth Status */}
                  <div style={{
                    padding: '12px 16px',
                    backgroundColor: osduAuthenticated ? 'rgba(34, 197, 94, 0.1)' : 'rgba(59, 130, 246, 0.1)',
                    border: `1px solid ${osduAuthenticated ? 'rgba(34, 197, 94, 0.3)' : 'rgba(59, 130, 246, 0.3)'}`,
                    borderRadius: '8px'
                  }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                      {osduAuthenticated ? (
                        <>
                          <Check size={18} color="#22c55e" />
                          <div>
                            <span style={{ color: '#22c55e', fontSize: '14px', fontWeight: 500 }}>
                              Authenticated
                            </span>
                            {osduAuthMethod && (
                              <span style={{ color: '#9ca3af', fontSize: '12px', marginLeft: '8px' }}>
                                via {osduAuthMethod === 'ManualTokenProvider' ? 'Bearer token' : osduAuthMethod}
                              </span>
                            )}
                          </div>
                        </>
                      ) : (
                        <>
                          <AlertCircle size={18} color="#3b82f6" />
                          <span style={{ color: '#93c5fd', fontSize: '14px' }}>
                            Authenticate to connect to AWS EDI platform
                          </span>
                        </>
                      )}
                    </div>

                    {/* Token input */}
                    {!osduAuthenticated && (
                      <div style={{ marginTop: '12px' }}>
                        <label style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#9ca3af', fontSize: '12px', marginBottom: '6px' }}>
                          <Key size={12} />
                          Bearer Token (from az cli or browser DevTools)
                        </label>
                        <div style={{ display: 'flex', gap: '8px' }}>
                          <input
                            type="password"
                            value={osduManualToken}
                            onChange={(e) => setOsduManualToken(e.target.value)}
                            placeholder="Paste AWS EDI Bearer token here..."
                            style={{
                              flex: 1,
                              padding: '8px 10px',
                              backgroundColor: '#3a4149',
                              border: '1px solid rgba(255, 255, 255, 0.2)',
                              borderRadius: '6px',
                              color: '#f4f4f4',
                              fontSize: '13px',
                              outline: 'none'
                            }}
                            onKeyDown={(e) => e.key === 'Enter' && handleOsduManualToken()}
                          />
                          <button
                            onClick={handleOsduManualToken}
                            disabled={osduAuthLoading || !osduManualToken.trim()}
                            style={{
                              padding: '8px 14px',
                              backgroundColor: osduManualToken.trim() ? '#1976d2' : '#4b5563',
                              border: 'none',
                              borderRadius: '6px',
                              color: '#fff',
                              fontSize: '13px',
                              cursor: !osduManualToken.trim() || osduAuthLoading ? 'not-allowed' : 'pointer'
                            }}
                          >
                            {osduAuthLoading ? <Loader2 size={14} className="animate-spin" /> : 'Set'}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* OSDU Platform URL */}
                  <div>
                    <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                      AWS EDI Platform URL
                    </label>
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <input
                        type="text"
                        value={osduUrl}
                        onChange={(e) => setOsduUrl(e.target.value)}
                        placeholder="https://bluwareadme.energy.azure.com"
                        style={{
                          flex: 1,
                          padding: '10px 12px',
                          backgroundColor: '#3a4149',
                          border: '1px solid rgba(255, 255, 255, 0.2)',
                          borderRadius: '6px',
                          color: '#f4f4f4',
                          fontSize: '14px',
                          outline: 'none'
                        }}
                      />
                      <button
                        onClick={testOsduConnection}
                        disabled={osduTestingConnection || !osduUrl}
                        style={{
                          padding: '10px 16px',
                          backgroundColor: osduTestingConnection ? '#6b7280' : '#1976d2',
                          border: 'none',
                          borderRadius: '6px',
                          color: '#fff',
                          fontSize: '14px',
                          cursor: osduTestingConnection ? 'not-allowed' : 'pointer',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          whiteSpace: 'nowrap'
                        }}
                      >
                        {osduTestingConnection ? (
                          <Loader2 size={16} className="animate-spin" />
                        ) : (
                          <RefreshCw size={16} />
                        )}
                        Test
                      </button>
                    </div>
                    {osduConnectionStatus !== 'unknown' && (
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                          marginTop: '8px',
                          fontSize: '13px',
                          color: osduConnectionStatus === 'connected' ? '#22c55e' : '#ef4444'
                        }}
                      >
                        {osduConnectionStatus === 'connected' ? (
                          <><Check size={14} /> Connected to AWS EDI</>
                        ) : (
                          <><AlertCircle size={14} /> Connection failed</>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Azure AD Credentials */}
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                    <div>
                      <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                        Tenant ID
                      </label>
                      <input
                        type="text"
                        value={osduTenantId}
                        onChange={(e) => setOsduTenantId(e.target.value)}
                        placeholder="Azure AD Tenant ID"
                        style={{
                          width: '100%',
                          padding: '10px 12px',
                          backgroundColor: '#3a4149',
                          border: '1px solid rgba(255, 255, 255, 0.2)',
                          borderRadius: '6px',
                          color: '#f4f4f4',
                          fontSize: '14px',
                          outline: 'none'
                        }}
                      />
                    </div>
                    <div>
                      <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                        Client ID
                      </label>
                      <input
                        type="text"
                        value={osduClientId}
                        onChange={(e) => setOsduClientId(e.target.value)}
                        placeholder="Azure AD App Client ID"
                        style={{
                          width: '100%',
                          padding: '10px 12px',
                          backgroundColor: '#3a4149',
                          border: '1px solid rgba(255, 255, 255, 0.2)',
                          borderRadius: '6px',
                          color: '#f4f4f4',
                          fontSize: '14px',
                          outline: 'none'
                        }}
                      />
                    </div>
                  </div>

                  {/* Data Partition */}
                  <div>
                    <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                      Data Partition ID
                    </label>
                    <input
                      type="text"
                      value={osduPartition}
                      onChange={(e) => setOsduPartition(e.target.value)}
                      placeholder="opendes"
                      style={{
                        width: '100%',
                        padding: '10px 12px',
                        backgroundColor: '#3a4149',
                        border: '1px solid rgba(255, 255, 255, 0.2)',
                        borderRadius: '6px',
                        color: '#f4f4f4',
                        fontSize: '14px',
                        outline: 'none'
                      }}
                    />
                    <p style={{ color: '#6b7280', fontSize: '12px', marginTop: '6px' }}>
                      AWS EDI data partition (e.g., opendes). Used for all API calls.
                    </p>
                  </div>

                  {/* Cache Management */}
                  <div style={{
                    padding: '12px 16px',
                    backgroundColor: 'rgba(255, 255, 255, 0.05)',
                    border: '1px solid rgba(255, 255, 255, 0.1)',
                    borderRadius: '8px',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                  }}>
                    <div>
                      <span style={{ color: '#cedfe7', fontSize: '14px', fontWeight: 500 }}>
                        API Cache
                      </span>
                      <p style={{ color: '#6b7280', fontSize: '12px', margin: '4px 0 0' }}>
                        Cached AWS EDI responses (60s TTL). Clear to force fresh data.
                      </p>
                    </div>
                    <button
                      onClick={async () => {
                        try {
                          const resp = await fetch(`${API_BASE}/api/settings/osdu/clear-cache`, { method: 'POST' });
                          if (resp.ok) setSuccess('AWS EDI cache cleared');
                        } catch (e) {
                          setError('Failed to clear cache');
                        }
                      }}
                      style={{
                        padding: '8px 16px',
                        backgroundColor: '#4b5563',
                        border: 'none',
                        borderRadius: '6px',
                        color: '#fff',
                        fontSize: '13px',
                        cursor: 'pointer',
                        whiteSpace: 'nowrap',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '6px',
                      }}
                    >
                      <RefreshCw size={14} />
                      Clear Cache
                    </button>
                  </div>

                  {/* Hard Reset */}
                  <div style={{
                    padding: '12px 16px',
                    backgroundColor: 'rgba(239, 68, 68, 0.08)',
                    border: '1px solid rgba(239, 68, 68, 0.25)',
                    borderRadius: '8px',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                  }}>
                    <div>
                      <span style={{ color: '#cedfe7', fontSize: '14px', fontWeight: 500 }}>
                        Hard Reset
                      </span>
                      <p style={{ color: '#6b7280', fontSize: '12px', margin: '4px 0 0' }}>
                        Force new token, clear all caches, reconfigure MCP server.
                      </p>
                    </div>
                    <button
                      onClick={async () => {
                        try {
                          setSuccess('');
                          setError('');
                          const resp = await fetch(`${API_BASE}/api/settings/osdu/hard-reset`, { method: 'POST' });
                          const data = await resp.json();
                          if (data.success) {
                            setSuccess(data.message);
                            checkOsduAuthStatus();
                          } else {
                            setError(data.message || 'Hard reset failed');
                          }
                        } catch (e) {
                          setError('Hard reset failed — check backend logs');
                        }
                      }}
                      style={{
                        padding: '8px 16px',
                        backgroundColor: '#dc2626',
                        border: 'none',
                        borderRadius: '6px',
                        color: '#fff',
                        fontSize: '13px',
                        cursor: 'pointer',
                        whiteSpace: 'nowrap',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '6px',
                        fontWeight: 500,
                      }}
                    >
                      <RefreshCw size={14} />
                      Hard Reset
                    </button>
                  </div>
                </div>
              )}

              {/* ScaleOut Tab */}
              {activeTab === 'scaleout' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
                  {/* ScaleOut URL */}
                  <div>
                    <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                      ScaleOut URL
                    </label>
                    <input
                      type="text"
                      value={scaleoutUrl}
                      onChange={(e) => setScaleoutUrl(e.target.value)}
                      placeholder="https://aws-tanmoy-hackathon.cloud.bluware.com"
                      style={{
                        width: '100%',
                        padding: '10px 12px',
                        backgroundColor: '#3a4149',
                        border: '1px solid rgba(255, 255, 255, 0.2)',
                        borderRadius: '6px',
                        color: '#f4f4f4',
                        fontSize: '14px',
                        outline: 'none'
                      }}
                    />
                  </div>

                  {/* Credentials */}
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                    <div>
                      <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                        Username
                      </label>
                      <input
                        type="text"
                        value={scaleoutUsername}
                        onChange={(e) => setScaleoutUsername(e.target.value)}
                        placeholder="scaleout"
                        style={{
                          width: '100%',
                          padding: '10px 12px',
                          backgroundColor: '#3a4149',
                          border: '1px solid rgba(255, 255, 255, 0.2)',
                          borderRadius: '6px',
                          color: '#f4f4f4',
                          fontSize: '14px',
                          outline: 'none'
                        }}
                      />
                    </div>
                    <div>
                      <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                        Password
                      </label>
                      <input
                        type="password"
                        value={scaleoutPassword}
                        onChange={(e) => setScaleoutPassword(e.target.value)}
                        placeholder={settings?.scaleout.password_set ? '••••••••' : 'Enter password'}
                        style={{
                          width: '100%',
                          padding: '10px 12px',
                          backgroundColor: '#3a4149',
                          border: '1px solid rgba(255, 255, 255, 0.2)',
                          borderRadius: '6px',
                          color: '#f4f4f4',
                          fontSize: '14px',
                          outline: 'none'
                        }}
                      />
                    </div>
                  </div>

                  {/* VDS Data Provider */}
                  <div>
                    <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                      VDS Data Provider URL
                    </label>
                    <input
                      type="text"
                      value={scaleoutDataProviderUrl}
                      onChange={(e) => setScaleoutDataProviderUrl(e.target.value)}
                      placeholder="https://bluware-vds-us-east-1.s3.us-east-1.amazonaws.com"
                      style={{
                        width: '100%',
                        padding: '10px 12px',
                        backgroundColor: '#3a4149',
                        border: '1px solid rgba(255, 255, 255, 0.2)',
                        borderRadius: '6px',
                        color: '#f4f4f4',
                        fontSize: '14px',
                        outline: 'none'
                      }}
                    />
                    <p style={{ color: '#6b7280', fontSize: '12px', marginTop: '6px' }}>
                      Base URL for VDS datasets used in ScaleOut workflows (S3 bucket or Azure container).
                    </p>
                  </div>

                  <div>
                    <label style={{ display: 'block', color: '#9ca3af', fontSize: '13px', marginBottom: '6px' }}>
                      Data Provider ID
                    </label>
                    <input
                      type="text"
                      value={scaleoutDataProviderId}
                      onChange={(e) => setScaleoutDataProviderId(e.target.value)}
                      placeholder="bluware-vds-us-east-1"
                      style={{
                        width: '100%',
                        padding: '10px 12px',
                        backgroundColor: '#3a4149',
                        border: '1px solid rgba(255, 255, 255, 0.2)',
                        borderRadius: '6px',
                        color: '#f4f4f4',
                        fontSize: '14px',
                        outline: 'none'
                      }}
                    />
                    <p style={{ color: '#6b7280', fontSize: '12px', marginTop: '6px' }}>
                      Identifier for the data provider (used for DataHub integration).
                    </p>
                  </div>
                </div>
              )}

              {/* Thresholds Tab */}
              {activeTab === 'thresholds' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                  <div style={{
                    padding: '10px 14px',
                    backgroundColor: 'rgba(59, 130, 246, 0.1)',
                    border: '1px solid rgba(59, 130, 246, 0.2)',
                    borderRadius: '8px',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                  }}>
                    <span style={{ color: '#93c5fd', fontSize: '13px' }}>
                      VERITY mass function thresholds. SDD defaults are industry-standard values.
                    </span>
                    <button
                      onClick={resetAllThresholds}
                      disabled={resettingThresholds}
                      style={{
                        padding: '6px 12px',
                        backgroundColor: '#4b5563',
                        border: 'none',
                        borderRadius: '6px',
                        color: '#fff',
                        fontSize: '12px',
                        cursor: resettingThresholds ? 'not-allowed' : 'pointer',
                        whiteSpace: 'nowrap',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '4px',
                      }}
                    >
                      {resettingThresholds ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />}
                      Reset All
                    </button>
                  </div>

                  {thresholds && thresholdDefaults ? (
                    <ThresholdPanel
                      thresholds={thresholds}
                      defaults={thresholdDefaults}
                      onChange={handleThresholdChange}
                      onResetCategory={handleResetThresholdCategory}
                    />
                  ) : (
                    <div style={{ display: 'flex', justifyContent: 'center', padding: '40px' }}>
                      <Loader2 size={24} className="animate-spin" color="#cedfe7" />
                    </div>
                  )}
                </div>
              )}

              {/* Validation Rules Tab */}
              {activeTab === 'rules' && <ValidationRulesPanel />}
            </>
          )}

          {/* Error/Success messages */}
          {error && (
            <div
              style={{
                marginTop: '16px',
                padding: '12px',
                backgroundColor: 'rgba(239, 68, 68, 0.1)',
                border: '1px solid rgba(239, 68, 68, 0.3)',
                borderRadius: '6px',
                color: '#ef4444',
                fontSize: '14px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px'
              }}
            >
              <AlertCircle size={16} />
              {error}
            </div>
          )}
          {success && (
            <div
              style={{
                marginTop: '16px',
                padding: '12px',
                backgroundColor: 'rgba(34, 197, 94, 0.1)',
                border: '1px solid rgba(34, 197, 94, 0.3)',
                borderRadius: '6px',
                color: '#22c55e',
                fontSize: '14px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px'
              }}
            >
              <Check size={16} />
              {success}
            </div>
          )}
        </div>

        {/* Footer */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'flex-end',
            gap: '12px',
            padding: '16px 20px',
            borderTop: '1px solid rgba(255, 255, 255, 0.1)',
            backgroundColor: '#3a4149'
          }}
        >
          <button
            onClick={onClose}
            style={{
              padding: '10px 20px',
              backgroundColor: 'transparent',
              border: '1px solid rgba(255, 255, 255, 0.2)',
              borderRadius: '6px',
              color: '#9ca3af',
              fontSize: '14px',
              cursor: 'pointer'
            }}
          >
            Cancel
          </button>
          <button
            onClick={saveSettings}
            disabled={saving}
            style={{
              padding: '10px 24px',
              backgroundColor: saving ? '#6b7280' : '#1976d2',
              border: 'none',
              borderRadius: '6px',
              color: '#fff',
              fontSize: '14px',
              fontWeight: 500,
              cursor: saving ? 'not-allowed' : 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '8px'
            }}
          >
            {saving ? (
              <>
                <Loader2 size={16} className="animate-spin" />
                Saving...
              </>
            ) : (
              'Save Changes'
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
