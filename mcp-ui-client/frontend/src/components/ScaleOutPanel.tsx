import React, { useState, useEffect, useRef } from 'react';
import { X, Maximize2, Minimize2, RefreshCw, ExternalLink } from 'lucide-react';

interface ScaleOutPanelProps {
  isOpen: boolean;
  onClose: () => void;
  panelWidth?: number; // percentage width
}

/**
 * ScaleOutPanel - Embeds ScaleOut Launcher workflow builder UI via reverse proxy
 */
export const ScaleOutPanel: React.FC<ScaleOutPanelProps> = ({
  isOpen,
  onClose,
  panelWidth = 50
}) => {
  const [isLoading, setIsLoading] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement>(null);

  // ScaleOut URLs - proxy through backend to handle auth
  const PROXY_URL = `${import.meta.env.VITE_API_URL || 'http://localhost:8000'}/scaleout/`;
  const EXTERNAL_URL = 'https://aws-tanmoy-hackathon.cloud.bluware.com';

  useEffect(() => {
    if (isOpen) {
      setIsLoading(true);
    }
  }, [isOpen]);

  const handleIframeLoad = () => {
    setIsLoading(false);
    // Note: Cross-origin restrictions prevent parent-level patching.
    // Popup interception is handled by scripts injected via the backend proxy.
  };

  const handleRefresh = () => {
    setIsLoading(true);
    if (iframeRef.current) {
      iframeRef.current.src = iframeRef.current.src;
    }
  };

  const handleOpenExternal = () => {
    window.open(EXTERNAL_URL, '_blank');
  };

  if (!isOpen) return null;

  const panelStyle: React.CSSProperties = isFullscreen ? {
    position: 'fixed',
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    zIndex: 100,
    backgroundColor: '#2c323a'
  } : {
    position: 'fixed',
    top: '88px',
    right: 0,
    bottom: 0,
    width: `${panelWidth}%`,
    backgroundColor: '#2c323a',
    borderLeft: '1px solid rgba(255, 255, 255, 0.1)',
    zIndex: 40,
    display: 'flex',
    flexDirection: 'column'
  };

  return (
    <div style={panelStyle}>
      {/* Panel Header */}
      <div style={{
        padding: '8px 16px',
        borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        backgroundColor: '#2c323a',
        flexShrink: 0
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span style={{ color: '#cedfe7', fontWeight: 600, fontSize: '15px' }}>⚡ ScaleOut Workflows</span>
          {isLoading && (
            <span style={{
              backgroundColor: '#3b82f6',
              padding: '2px 8px',
              borderRadius: '12px',
              fontSize: '11px',
              color: 'white'
            }}>
              Loading...
            </span>
          )}
        </div>
        <div style={{ display: 'flex', gap: '4px' }}>
          <button
            onClick={handleRefresh}
            style={{
              background: 'none',
              border: 'none',
              color: '#9ca3af',
              cursor: 'pointer',
              padding: '6px',
              borderRadius: '4px',
              display: 'flex'
            }}
            title="Refresh"
          >
            <RefreshCw size={16} />
          </button>
          <button
            onClick={handleOpenExternal}
            style={{
              background: 'none',
              border: 'none',
              color: '#9ca3af',
              cursor: 'pointer',
              padding: '6px',
              borderRadius: '4px',
              display: 'flex'
            }}
            title="Open in ScaleOut"
          >
            <ExternalLink size={16} />
          </button>
          <button
            onClick={() => setIsFullscreen(!isFullscreen)}
            style={{
              background: 'none',
              border: 'none',
              color: '#9ca3af',
              cursor: 'pointer',
              padding: '6px',
              borderRadius: '4px',
              display: 'flex'
            }}
            title={isFullscreen ? "Exit fullscreen" : "Fullscreen"}
          >
            {isFullscreen ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
          </button>
          <button
            onClick={onClose}
            style={{
              background: 'none',
              border: 'none',
              color: '#9ca3af',
              cursor: 'pointer',
              padding: '6px',
              borderRadius: '4px',
              display: 'flex'
            }}
          >
            <X size={18} />
          </button>
        </div>
      </div>

      {/* ScaleOut iframe - served through backend proxy */}
      <div style={{
        flex: 1,
        position: 'relative',
        overflow: 'hidden'
      }}>
        {isLoading && (
          <div style={{
            position: 'absolute',
            top: '50%',
            left: '50%',
            transform: 'translate(-50%, -50%)',
            textAlign: 'center',
            zIndex: 10,
            color: '#cedfe7'
          }}>
            <div style={{
              width: '40px',
              height: '40px',
              border: '3px solid #3a4149',
              borderTopColor: '#1976d2',
              borderRadius: '50%',
              animation: 'spin 1s linear infinite',
              margin: '0 auto 16px'
            }} />
            <div>Loading ScaleOut...</div>
          </div>
        )}

        <iframe
          ref={iframeRef}
          src={PROXY_URL}
          style={{
            width: '100%',
            height: '100%',
            border: 'none',
            opacity: isLoading ? 0.3 : 1,
            transition: 'opacity 0.3s'
          }}
          title="ScaleOut Workflow Builder"
          onLoad={handleIframeLoad}
        />
      </div>

      {/* Footer */}
      <div style={{
        padding: '6px 16px',
        borderTop: '1px solid rgba(255, 255, 255, 0.1)',
        backgroundColor: '#2c323a',
        fontSize: '11px',
        color: '#6b7280',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center'
      }}>
        <span>💡 Create and manage seismic processing workflows</span>
        <span>ScaleOut v4.1.0</span>
      </div>

      <style>{`
        @keyframes spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
      `}</style>
    </div>
  );
};

export default ScaleOutPanel;
