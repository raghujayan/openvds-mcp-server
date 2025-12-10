import React from 'react';
import { X } from 'lucide-react';
import { SeismicCanvas, SliceData } from './3d/SeismicCanvas';

interface VisualizationPanelProps {
  isOpen: boolean;
  onClose: () => void;
  slices: SliceData[];
}

export const VisualizationPanel: React.FC<VisualizationPanelProps> = ({ isOpen, onClose, slices }) => {
  if (!isOpen) return null;

  return (
    <div style={{
      position: 'fixed',
      top: '64px', // Below header
      right: 0,
      bottom: 0,
      width: '50%', // Split screen width
      backgroundColor: '#1a1d21',
      borderLeft: '1px solid rgba(255, 255, 255, 0.1)',
      zIndex: 40,
      display: 'flex',
      flexDirection: 'column'
    }}>
      {/* Panel Header */}
      <div style={{
        padding: '12px 16px',
        borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        backgroundColor: '#2c323a'
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <span style={{ color: '#cedfe7', fontWeight: 600 }}>3D Visualization</span>
          <span style={{ 
            backgroundColor: '#3a4149', 
            padding: '2px 8px', 
            borderRadius: '12px', 
            fontSize: '12px', 
            color: '#9ca3af' 
          }}>
            {slices.length} Slices
          </span>
        </div>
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
          <X size={20} />
        </button>
      </div>

      {/* 3D Canvas Container */}
      <div style={{ flex: 1, position: 'relative' }}>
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
    </div>
  );
};



