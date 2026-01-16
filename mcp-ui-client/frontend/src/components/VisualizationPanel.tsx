import React, { useState } from 'react';
import { X, Sliders, ChevronDown, ChevronUp } from 'lucide-react';
import { SeismicCanvas, SliceData } from './3d/SeismicCanvas';
import { SliceControls, SurveyBounds } from './3d/SliceControls';

interface VisualizationPanelProps {
  isOpen: boolean;
  onClose: () => void;
  slices: SliceData[];
  surveyBounds: SurveyBounds | null;
  onSliceChange: (type: 'inline' | 'crossline' | 'time', value: number) => void;
  isLoadingSlice?: boolean;
  activeSliceType?: 'inline' | 'crossline' | 'time' | null;
  panelWidth?: number; // percentage width
}

export const VisualizationPanel: React.FC<VisualizationPanelProps> = ({ 
  isOpen, 
  onClose, 
  slices,
  surveyBounds,
  onSliceChange,
  isLoadingSlice = false,
  activeSliceType = null,
  panelWidth = 50
}) => {
  const [showControls, setShowControls] = useState(false);
  
  if (!isOpen) return null;

  return (
    <div style={{
      position: 'fixed',
      top: '64px', // Below header
      right: 0,
      bottom: 0,
      width: `${panelWidth}%`,
      backgroundColor: '#1a1d21',
      borderLeft: '1px solid rgba(255, 255, 255, 0.1)',
      zIndex: 40,
      display: 'flex',
      flexDirection: 'column'
    }}>
      {/* Panel Header */}
      <div style={{
        padding: '8px 16px',
        borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        backgroundColor: '#2c323a'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span style={{ color: '#cedfe7', fontWeight: 600, fontSize: '14px' }}>3D View</span>
          <span style={{ 
            backgroundColor: '#3a4149', 
            padding: '2px 8px', 
            borderRadius: '12px', 
            fontSize: '11px', 
            color: '#9ca3af' 
          }}>
            {slices.length} Slices
          </span>
          {isLoadingSlice && (
            <span style={{
              backgroundColor: '#3b82f6',
              padding: '2px 8px',
              borderRadius: '12px',
              fontSize: '11px',
              color: 'white',
              animation: 'pulse 1.5s infinite'
            }}>
              Loading...
            </span>
          )}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
          {/* Slice Controls Toggle */}
          {surveyBounds && (
            <button 
              onClick={() => setShowControls(!showControls)}
              style={{
                background: showControls ? '#1976d2' : 'none',
                border: '1px solid rgba(255, 255, 255, 0.2)',
                color: showControls ? '#fff' : '#9ca3af',
                cursor: 'pointer',
                padding: '4px 8px',
                borderRadius: '4px',
                display: 'flex',
                alignItems: 'center',
                gap: '4px',
                fontSize: '12px',
                transition: 'all 0.2s'
              }}
              title={showControls ? 'Hide slice controls' : 'Show slice controls'}
            >
              <Sliders size={14} />
              Controls
              {showControls ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
            </button>
          )}
          <button 
            onClick={onClose}
            style={{
              background: 'none',
              border: 'none',
              color: '#9ca3af',
              cursor: 'pointer',
              padding: '4px',
              borderRadius: '4px',
              display: 'flex'
            }}
          >
            <X size={18} />
          </button>
        </div>
      </div>

      {/* Main Content Area */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        {/* 3D Canvas Container */}
        <div style={{ flex: 1, position: 'relative', minHeight: 0 }}>
          {slices.length > 0 ? (
            <SeismicCanvas slices={slices} />
          ) : (
            <div style={{ 
              height: '100%', 
              display: 'flex', 
              flexDirection: 'column',
              alignItems: 'center', 
              justifyContent: 'center', 
              color: '#6b7280',
              padding: '20px',
              textAlign: 'center'
            }}>
              <div style={{ fontSize: '48px', marginBottom: '16px' }}>🧊</div>
              <p>No seismic slices loaded.</p>
              <p style={{ fontSize: '13px', marginTop: '8px' }}>
                Ask to "Show inline X" or "Extract crossline Y" to visualize data.
              </p>
            </div>
          )}
        </div>

        {/* Slice Controls - Collapsible Bottom Panel */}
        {showControls && surveyBounds && (
          <div style={{
            borderTop: '1px solid rgba(255, 255, 255, 0.1)',
            padding: '12px',
            backgroundColor: '#1f2937',
            animation: 'slideUp 0.2s ease-out'
          }}>
            <SliceControls
              surveyBounds={surveyBounds}
              onSliceChange={onSliceChange}
              isLoading={isLoadingSlice}
              activeSliceType={activeSliceType}
            />
          </div>
        )}
      </div>

      <style>{`
        @keyframes pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.5; }
        }
        @keyframes slideUp {
          from { 
            opacity: 0;
            transform: translateY(10px);
          }
          to { 
            opacity: 1;
            transform: translateY(0);
          }
        }
      `}</style>
    </div>
  );
};
