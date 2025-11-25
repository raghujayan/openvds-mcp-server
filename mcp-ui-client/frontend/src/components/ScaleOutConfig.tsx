/**
 * ScaleOutConfig - Bluware ScaleOut Compute Configuration
 * Configure compute agents to run on K8 clusters (AWS/Azure)
 */

import React, { useState, useEffect, useRef } from 'react';

interface ComputeProfile {
  id: string;
  name: string;
  description: string;
  type: 'local' | 'aws' | 'azure';
  icon: string;
  enabled: boolean;
  setup_required?: boolean;
  cluster_endpoint?: string;
  status?: 'connected' | 'disconnected' | 'error';
}

interface ScaleOutConfigProps {
  onProfileChange?: (profile: ComputeProfile) => void;
}

export const ScaleOutConfig: React.FC<ScaleOutConfigProps> = ({ onProfileChange }) => {
  const [profiles, setProfiles] = useState<ComputeProfile[]>([
    {
      id: 'local',
      name: 'Local Compute',
      description: 'Run agents on local Docker container',
      type: 'local',
      icon: '💻',
      enabled: true,
      status: 'connected'
    },
    {
      id: 'aws',
      name: 'AWS EKS',
      description: 'Scale compute on AWS Kubernetes',
      type: 'aws',
      icon: '☁️',
      enabled: false,
      setup_required: true
    },
    {
      id: 'azure',
      name: 'Azure AKS',
      description: 'Scale compute on Azure Kubernetes',
      type: 'azure',
      icon: '⛅',
      enabled: false,
      setup_required: true
    }
  ]);

  const [currentProfile, setCurrentProfile] = useState<ComputeProfile>(profiles[0]);
  const [isOpen, setIsOpen] = useState(false);
  const [isSwitching, setIsSwitching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);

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

  const switchProfile = async (profileId: string) => {
    const profile = profiles.find(p => p.id === profileId);
    if (!profile) return;

    // For now, just switch locally - backend integration later
    setIsSwitching(true);
    setError(null);

    try {
      // TODO: Add API call to backend to configure compute backend
      // await fetch('/api/compute-profile/switch', { ... })

      setCurrentProfile(profile);
      setIsOpen(false);

      if (onProfileChange) {
        onProfileChange(profile);
      }

      console.log(`✓ Switched to ${profile.name} compute`);
    } catch (err: any) {
      console.error('Error switching compute profile:', err);
      setError(err.message || 'Failed to switch compute profile');
    } finally {
      setIsSwitching(false);
    }
  };

  const openSetupDialog = (profileId: string) => {
    // TODO: Open configuration dialog for AWS/Azure setup
    console.log(`Opening setup for ${profileId}`);
    alert(`Configuration for ${profileId.toUpperCase()} K8 cluster coming soon!`);
  };

  return (
    <div ref={dropdownRef} style={{ position: 'relative' }}>
      {/* ScaleOut Button */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        disabled={isSwitching}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          padding: '8px 12px',
          backgroundColor: '#1a472a',
          border: '1px solid rgba(76, 175, 80, 0.5)',
          borderRadius: '6px',
          color: '#4caf50',
          fontSize: '14px',
          fontWeight: 600,
          cursor: isSwitching ? 'wait' : 'pointer',
          transition: 'all 0.2s',
          whiteSpace: 'nowrap',
          height: '40px',
          minWidth: 'fit-content'
        }}
        onMouseEnter={(e) => {
          if (!isSwitching) {
            e.currentTarget.style.backgroundColor = '#2e5f3d';
            e.currentTarget.style.borderColor = 'rgba(76, 175, 80, 0.8)';
          }
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.backgroundColor = '#1a472a';
          e.currentTarget.style.borderColor = 'rgba(76, 175, 80, 0.5)';
        }}
      >
        <span style={{ fontSize: '14px' }}>⚡</span>
        <span style={{
          fontSize: '14px',
          fontWeight: 600,
          color: '#4caf50',
          letterSpacing: '0.3px'
        }}>
          BLUWARE SCALEOUT
        </span>
        <span style={{ fontSize: '14px', fontWeight: 500, color: '#81c784' }}>
          {currentProfile.name}
        </span>
        {isSwitching ? (
          <span style={{ fontSize: '12px', color: '#81c784' }}>⏳</span>
        ) : (
          <span style={{ fontSize: '10px', color: '#81c784' }}>▼</span>
        )}
      </button>

      {/* Dropdown Menu */}
      {isOpen && !isSwitching && (
        <div style={{
          position: 'absolute',
          top: 'calc(100% + 4px)',
          right: 0,
          backgroundColor: '#2c323a',
          border: '2px solid rgba(76, 175, 80, 0.4)',
          borderRadius: '8px',
          boxShadow: '0 4px 16px rgba(0, 0, 0, 0.5), 0 0 20px rgba(76, 175, 80, 0.15)',
          minWidth: '340px',
          zIndex: 1000,
          overflow: 'hidden'
        }}>
          {/* Header */}
          <div style={{
            padding: '16px',
            background: 'linear-gradient(135deg, #1a472a 0%, #2e5f3d 100%)',
            borderBottom: '2px solid rgba(76, 175, 80, 0.3)',
            display: 'flex',
            alignItems: 'center',
            gap: '10px'
          }}>
            <span style={{ fontSize: '24px' }}>⚡</span>
            <div>
              <div style={{
                fontSize: '16px',
                fontWeight: 700,
                color: '#4caf50',
                letterSpacing: '0.5px',
                textTransform: 'uppercase'
              }}>
                Bluware ScaleOut
              </div>
              <div style={{
                fontSize: '12px',
                color: '#81c784',
                marginTop: '2px'
              }}>
                Distributed Compute Configuration
              </div>
            </div>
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
            const isDisabled = !profile.enabled;

            return (
              <div
                key={profile.id}
                style={{
                  padding: '14px 16px',
                  backgroundColor: isActive ? 'rgba(76, 175, 80, 0.15)' : 'transparent',
                  borderBottom: '1px solid rgba(206, 223, 231, 0.1)',
                  opacity: isDisabled ? 0.6 : 1
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                  <span style={{ fontSize: '24px' }}>{profile.icon}</span>
                  <div style={{ flex: 1 }}>
                    <div style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '8px',
                      marginBottom: '4px'
                    }}>
                      <span style={{
                        fontSize: '15px',
                        fontWeight: 600,
                        color: isActive ? '#4caf50' : '#cedfe7'
                      }}>
                        {profile.name}
                      </span>
                      {isActive && (
                        <span style={{
                          fontSize: '12px',
                          color: '#4caf50',
                          backgroundColor: 'rgba(76, 175, 80, 0.2)',
                          padding: '2px 6px',
                          borderRadius: '4px',
                          fontWeight: 600
                        }}>
                          ACTIVE
                        </span>
                      )}
                    </div>
                    <div style={{
                      fontSize: '12px',
                      color: '#9ca3af',
                      marginBottom: '6px'
                    }}>
                      {profile.description}
                    </div>

                    {/* Action Buttons */}
                    <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
                      {!isActive && profile.enabled && (
                        <button
                          onClick={() => switchProfile(profile.id)}
                          style={{
                            padding: '6px 12px',
                            backgroundColor: 'rgba(76, 175, 80, 0.2)',
                            border: '1px solid rgba(76, 175, 80, 0.4)',
                            borderRadius: '4px',
                            color: '#4caf50',
                            fontSize: '12px',
                            fontWeight: 600,
                            cursor: 'pointer',
                            transition: 'all 0.2s'
                          }}
                          onMouseEnter={(e) => {
                            e.currentTarget.style.backgroundColor = 'rgba(76, 175, 80, 0.3)';
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.backgroundColor = 'rgba(76, 175, 80, 0.2)';
                          }}
                        >
                          Switch
                        </button>
                      )}
                      {profile.setup_required && (
                        <button
                          onClick={() => openSetupDialog(profile.id)}
                          style={{
                            padding: '6px 12px',
                            backgroundColor: 'rgba(33, 150, 243, 0.2)',
                            border: '1px solid rgba(33, 150, 243, 0.4)',
                            borderRadius: '4px',
                            color: '#2196f3',
                            fontSize: '12px',
                            fontWeight: 600,
                            cursor: 'pointer',
                            transition: 'all 0.2s'
                          }}
                          onMouseEnter={(e) => {
                            e.currentTarget.style.backgroundColor = 'rgba(33, 150, 243, 0.3)';
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.backgroundColor = 'rgba(33, 150, 243, 0.2)';
                          }}
                        >
                          🔧 Configure
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            );
          })}

          {/* Footer Info */}
          <div style={{
            padding: '14px 16px',
            backgroundColor: 'rgba(76, 175, 80, 0.08)',
            borderTop: '1px solid rgba(76, 175, 80, 0.2)',
            fontSize: '11px',
            color: '#81c784'
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '6px' }}>
              <span>⚡</span>
              <span style={{ fontWeight: 600 }}>ScaleOut intelligently distributes compute agents</span>
            </div>
            <div style={{ fontSize: '10px', color: '#9ca3af', lineHeight: '1.4' }}>
              Local: Runs in Docker container • Cloud: Scales on K8 cluster for intensive workloads
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
