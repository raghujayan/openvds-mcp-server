import React, { useState, useEffect, useRef } from 'react';
import { X, Maximize2, Minimize2, RefreshCw, ExternalLink, Map, Globe } from 'lucide-react';
import { SurveyMap } from './SurveyMap';

interface MapPanelProps {
  isOpen: boolean;
  onClose: () => void;
  onSurveySelect?: (surveyId: string, surveyName: string) => void;
  onWellSelect?: (wellName: string) => void;
  panelWidth?: number; // percentage width
}

/**
 * MapPanel - Embeds Kibana Maps with header cropped out
 */
export const MapPanel: React.FC<MapPanelProps> = ({
  isOpen,
  onClose,
  onSurveySelect,
  onWellSelect,
  panelWidth = 50
}) => {
  const [isLoading, setIsLoading] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [mapMode, setMapMode] = useState<'surveys' | 'kibana'>('surveys');
  const iframeRef = useRef<HTMLIFrameElement>(null);

  // Kibana configuration
  const KIBANA_BASE_URL = 'http://localhost:5601';
  const MAP_ID = 'a05fd5b0-d6e7-11f0-abe6-e96d9705cb99';
  
  // Use hash-based URL (the one that works)
  const kibanaMapUrl = `${KIBANA_BASE_URL}/app/maps#/map/${MAP_ID}`;

  useEffect(() => {
    if (isOpen) {
      setIsLoading(true);
    }
  }, [isOpen]);

  const handleIframeLoad = () => {
    setIsLoading(false);
  };

  const handleRefresh = () => {
    setIsLoading(true);
    if (iframeRef.current) {
      iframeRef.current.src = iframeRef.current.src;
    }
  };

  const handleOpenExternal = () => {
    window.open(kibanaMapUrl, '_blank');
  };

  if (!isOpen) return null;

  // Height of Kibana header to crop (adjust if needed)
  const HEADER_CROP = 130;

  const panelStyle: React.CSSProperties = isFullscreen ? {
    position: 'fixed',
    top: 0,
    left: 0,
    right: 0,
    bottom: 0,
    zIndex: 100,
    backgroundColor: '#1a1d21'
  } : {
    position: 'fixed',
    top: '88px',
    right: 0,
    bottom: 0,
    width: `${panelWidth}%`,
    backgroundColor: '#1a1d21',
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
          <span style={{ color: '#cedfe7', fontWeight: 600, fontSize: '15px' }}>Map</span>
          {/* Mode toggle */}
          <div style={{ display: 'flex', gap: '2px', backgroundColor: '#1a1d21', borderRadius: '6px', padding: '2px' }}>
            <button
              onClick={() => setMapMode('surveys')}
              style={{
                padding: '3px 8px', borderRadius: '4px', border: 'none', cursor: 'pointer',
                fontSize: '11px', fontWeight: 600,
                backgroundColor: mapMode === 'surveys' ? '#3b82f6' : 'transparent',
                color: mapMode === 'surveys' ? '#fff' : '#6b7280',
              }}
            >
              <Map size={12} style={{ marginRight: 3, verticalAlign: 'middle' }} />
              Surveys + Wells
            </button>
            <button
              onClick={() => setMapMode('kibana')}
              style={{
                padding: '3px 8px', borderRadius: '4px', border: 'none', cursor: 'pointer',
                fontSize: '11px', fontWeight: 600,
                backgroundColor: mapMode === 'kibana' ? '#3b82f6' : 'transparent',
                color: mapMode === 'kibana' ? '#fff' : '#6b7280',
              }}
            >
              <Globe size={12} style={{ marginRight: 3, verticalAlign: 'middle' }} />
              Kibana
            </button>
          </div>
          {isLoading && mapMode === 'kibana' && (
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
            title="Open in Kibana"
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

      {/* Map Content */}
      {mapMode === 'surveys' ? (
        <div style={{ flex: 1, overflow: 'hidden' }}>
          <SurveyMap
            onSurveySelect={onSurveySelect}
            onWellSelect={onWellSelect}
            height="100%"
          />
        </div>
      ) : (
        <>
          {/* Kibana Map iframe - with header cropped */}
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
                  borderTopColor: '#6366f1',
                  borderRadius: '50%',
                  animation: 'spin 1s linear infinite',
                  margin: '0 auto 16px'
                }} />
                <div>Loading Map...</div>
              </div>
            )}

            <div style={{
              position: 'absolute',
              top: 0, left: 0, right: 0, bottom: 0,
              overflow: 'hidden'
            }}>
              <iframe
                ref={iframeRef}
                src={kibanaMapUrl}
                style={{
                  width: '100%',
                  height: `calc(100% + ${HEADER_CROP}px)`,
                  border: 'none',
                  marginTop: `-${HEADER_CROP}px`,
                  opacity: isLoading ? 0.3 : 1,
                  transition: 'opacity 0.3s'
                }}
                title="VDS Survey Map"
                onLoad={handleIframeLoad}
              />
            </div>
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
            <span>Click markers for survey details</span>
          </div>
        </>
      )}

      <style>{`
        @keyframes spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
      `}</style>
    </div>
  );
};

export default MapPanel;
