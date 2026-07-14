/**
 * VDSProfileSelector - Quick switcher for VDS data sources
 */

import React, { useState, useEffect, useRef } from 'react';

interface VDSProfile {
  id: string;
  name: string;
  description: string;
  path: string;
  type: string;
  icon: string;
  performance: string;
  requires_vpn: boolean;
  default: boolean;
  enabled?: boolean;
  setup_required?: boolean;
  available?: boolean;
  unavailable_reason?: string;
}

interface VDSProfileSelectorProps {
  onProfileChange?: (profile: VDSProfile) => void;
}

export const VDSProfileSelector: React.FC<VDSProfileSelectorProps> = ({ onProfileChange }) => {
  const [profiles, setProfiles] = useState<VDSProfile[]>([]);
  const [currentProfile, setCurrentProfile] = useState<VDSProfile | null>(null);
  const [isOpen, setIsOpen] = useState(false);
  const [isSwitching, setIsSwitching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);

  // Load profiles on mount
  useEffect(() => {
    loadProfiles();
  }, []);

  // Close dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const loadProfiles = async () => {
    try {
      const response = await fetch('/api/vds-profiles');
      if (!response.ok) throw new Error('Failed to load profiles');

      const data = await response.json();
      setProfiles(data.profiles);

      // Find current profile — prefer saved, fall back to first connected
      const saved = data.profiles.find((p: VDSProfile) => p.id === data.current_profile);
      const firstConnected = data.profiles.find((p: VDSProfile) => p.available);
      setCurrentProfile((saved?.available ? saved : firstConnected) || saved || null);
    } catch (err) {
      console.error('Error loading VDS profiles:', err);
      setError('Failed to load VDS profiles');
    }
  };

  const switchProfile = async (profileId: string) => {
    setIsSwitching(true);
    setError(null);

    try {
      const response = await fetch('/api/vds-profiles/switch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile_id: profileId })
      });

      if (!response.ok) {
        const error = await response.json();
        throw new Error(error.detail || 'Failed to switch profile');
      }

      const data = await response.json();
      const newProfile = data.profile;

      setCurrentProfile(newProfile);
      setIsOpen(false);

      // Notify parent
      if (onProfileChange) {
        onProfileChange(newProfile);
      }

      // Show success notification (brief)
      console.log(`✓ Switched to ${newProfile.name}`);
    } catch (err: any) {
      console.error('Error switching profile:', err);
      setError(err.message || 'Failed to switch profile');
      // Keep dropdown open on error
    } finally {
      setIsSwitching(false);
    }
  };

  if (!currentProfile) {
    return null; // Loading
  }

  return (
    <div ref={dropdownRef} style={{ position: 'relative' }}>
      {/* Profile Button */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        disabled={isSwitching}
        aria-label="Source profiles selector"
        title="Subsurface data source profiles"
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          padding: '8px 12px',
          backgroundColor: '#3a4149',
          border: '1px solid rgba(206, 223, 231, 0.3)',
          borderRadius: '6px',
          color: '#cedfe7',
          fontSize: '14px',
          fontWeight: 500,
          cursor: isSwitching ? 'wait' : 'pointer',
          transition: 'all 0.2s',
          whiteSpace: 'nowrap'
        }}
        onMouseEnter={(e) => {
          if (!isSwitching) {
            e.currentTarget.style.backgroundColor = '#454d56';
            e.currentTarget.style.borderColor = 'rgba(206, 223, 231, 0.5)';
          }
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.backgroundColor = '#3a4149';
          e.currentTarget.style.borderColor = 'rgba(206, 223, 231, 0.3)';
        }}
      >
        {currentProfile.id === 'osdu' ? (
          <>
            <img
              src="/edi-logo.png"
              alt=""
              title="AWS Energy Data Insights"
              style={{ height: '22px', verticalAlign: 'middle' }}
            />
            <span>AWS EDI</span>
          </>
        ) : (
          <>
            <span>{currentProfile.icon}</span>
            <span>{currentProfile.name}</span>
          </>
        )}
        {isSwitching ? (
          <span style={{ fontSize: '12px', color: '#9ca3af' }}>⏳</span>
        ) : (
          <span style={{ fontSize: '10px', color: '#9ca3af' }}>▼</span>
        )}
      </button>

      {/* Dropdown Menu */}
      {isOpen && !isSwitching && (
        <div style={{
          position: 'absolute',
          top: 'calc(100% + 4px)',
          right: 0,
          backgroundColor: '#3a4149',
          border: '1px solid rgba(206, 223, 231, 0.3)',
          borderRadius: '8px',
          boxShadow: '0 4px 12px rgba(0, 0, 0, 0.4)',
          minWidth: '280px',
          zIndex: 1000,
          overflow: 'hidden'
        }}>
          {/* Header */}
          <div style={{
            padding: '12px 16px',
            borderBottom: '1px solid rgba(206, 223, 231, 0.2)',
            fontSize: '12px',
            fontWeight: 600,
            color: '#9ca3af',
            textTransform: 'uppercase',
            letterSpacing: '0.5px'
          }}>
            Subsurface Data Source
          </div>

          {/* Error Message */}
          {error && (
            <div style={{
              padding: '12px 16px',
              backgroundColor: 'rgba(244, 67, 54, 0.1)',
              borderBottom: '1px solid rgba(244, 67, 54, 0.3)',
              color: '#f44336',
              fontSize: '13px'
            }}>
              ⚠️ {error}
            </div>
          )}

          {/* Profile List */}
          {profiles.map((profile) => {
            const isActive = profile.id === currentProfile.id;
            // Use available field (from dynamic check) or fall back to enabled field
            const isUnavailable = profile.available === false || profile.enabled === false;
            const isDisabled = isUnavailable;

            return (
              <button
                key={profile.id}
                onClick={() => !isDisabled && switchProfile(profile.id)}
                disabled={isActive || isDisabled}
                style={{
                  width: '100%',
                  padding: '12px 16px',
                  backgroundColor: isActive ? 'rgba(25, 118, 210, 0.15)' : 'transparent',
                  border: 'none',
                  borderBottom: '1px solid rgba(206, 223, 231, 0.1)',
                  textAlign: 'left',
                  cursor: isActive ? 'default' : isDisabled ? 'not-allowed' : 'pointer',
                  transition: 'background-color 0.2s',
                  opacity: isDisabled ? 0.5 : 1
                }}
                onMouseEnter={(e) => {
                  if (!isActive && !isDisabled) {
                    e.currentTarget.style.backgroundColor = 'rgba(206, 223, 231, 0.05)';
                  }
                }}
                onMouseLeave={(e) => {
                  if (!isActive && !isDisabled) {
                    e.currentTarget.style.backgroundColor = 'transparent';
                  }
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                  {profile.id === 'osdu' ? (
                    <div style={{
                      display: 'flex', flexDirection: 'column', alignItems: 'center',
                      gap: '2px', flexShrink: 0, opacity: isUnavailable ? 0.5 : 1,
                      minWidth: '56px',
                    }}>
                      <img
                        src="/edi-logo.png"
                        alt="AWS EDI"
                        style={{ height: '40px' }}
                      />
                      <span style={{ fontSize: '9px', fontWeight: 600, color: '#9ca3af', letterSpacing: '0.5px' }}>
                        AWS EDI
                      </span>
                    </div>
                  ) : (
                    <span style={{ fontSize: '20px' }}>{profile.icon}</span>
                  )}
                  <div style={{ flex: 1 }}>
                    <div style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '8px',
                      marginBottom: '4px'
                    }}>
                      <span style={{
                        fontSize: '14px',
                        fontWeight: 500,
                        color: isActive ? '#1976d2' : isUnavailable ? '#6b7280' : '#cedfe7'
                      }}>
                        {profile.id === 'osdu' ? '' : profile.name}
                      </span>
                      {isActive && (
                        <span style={{ fontSize: '12px', color: '#4caf50' }}>✓</span>
                      )}
                      {isUnavailable && !isActive && (
                        <span style={{
                          fontSize: '10px',
                          color: '#ff9800',
                          backgroundColor: 'rgba(255, 152, 0, 0.15)',
                          padding: '2px 6px',
                          borderRadius: '4px'
                        }}>
                          Unavailable
                        </span>
                      )}
                    </div>
                    <div style={{
                      fontSize: '12px',
                      color: '#9ca3af',
                      marginBottom: '4px'
                    }}>
                      {profile.description}
                    </div>
                    <div style={{
                      fontSize: '11px',
                      color: '#6b7280',
                      fontFamily: 'monospace'
                    }}>
                      {profile.path}
                    </div>
                    {/* Show unavailable reason (VPN required, mount not available, etc.) */}
                    {isUnavailable && profile.unavailable_reason && (
                      <div style={{
                        marginTop: '4px',
                        fontSize: '11px',
                        color: '#ff9800',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '4px'
                      }}>
                        <span>⚠️</span>
                        <span>{profile.unavailable_reason}</span>
                      </div>
                    )}
                    {/* Show VPN required for available profiles that need VPN */}
                    {!isUnavailable && profile.requires_vpn && (
                      <div style={{
                        marginTop: '4px',
                        fontSize: '11px',
                        color: '#4caf50',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '4px'
                      }}>
                        <span>✓</span>
                        <span>VPN Connected</span>
                      </div>
                    )}
                    {profile.setup_required && (
                      <div style={{
                        marginTop: '4px',
                        fontSize: '11px',
                        color: '#9ca3af',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '4px'
                      }}>
                        <span>🔧</span>
                        <span>Setup Required</span>
                      </div>
                    )}
                  </div>
                </div>
              </button>
            );
          })}

          {/* Footer Info */}
          <div style={{
            padding: '12px 16px',
            backgroundColor: 'rgba(0, 0, 0, 0.2)',
            fontSize: '11px',
            color: '#6b7280'
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
              <span>💡</span>
              <span>Switching reconnects to new VDS source (no Docker restart)</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
