import React, { useState, useCallback, useEffect } from 'react';

interface ResizableSplitterProps {
  isOpen: boolean;
  currentWidth: number; // current right panel width percentage
  minWidth: number; // percentage
  maxWidth: number; // percentage
  onWidthChange: (width: number) => void;
}

/**
 * A draggable vertical splitter for resizing panels
 */
export const ResizableSplitter: React.FC<ResizableSplitterProps> = ({
  isOpen,
  currentWidth,
  minWidth,
  maxWidth,
  onWidthChange
}) => {
  const [isDragging, setIsDragging] = useState(false);

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    setIsDragging(true);
  }, []);

  const handleMouseMove = useCallback((e: MouseEvent) => {
    if (!isDragging) return;
    
    const windowWidth = window.innerWidth;
    const mouseX = e.clientX;
    
    // Calculate right panel width as percentage (panel is on the right)
    const rightPanelWidth = ((windowWidth - mouseX) / windowWidth) * 100;
    
    // Clamp to min/max
    const clampedWidth = Math.min(maxWidth, Math.max(minWidth, rightPanelWidth));
    
    onWidthChange(clampedWidth);
  }, [isDragging, minWidth, maxWidth, onWidthChange]);

  const handleMouseUp = useCallback(() => {
    setIsDragging(false);
  }, []);

  // Add global mouse event listeners when dragging
  useEffect(() => {
    if (isDragging) {
      document.addEventListener('mousemove', handleMouseMove);
      document.addEventListener('mouseup', handleMouseUp);
      document.body.style.cursor = 'col-resize';
      document.body.style.userSelect = 'none';
    }
    
    return () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
  }, [isDragging, handleMouseMove, handleMouseUp]);

  if (!isOpen) return null;

  // Position splitter at the left edge of the right panel
  const splitterLeft = `calc(100% - ${currentWidth}%)`;

  return (
    <div
      onMouseDown={handleMouseDown}
      style={{
        position: 'fixed',
        top: '88px',
        bottom: 0,
        left: splitterLeft,
        width: '6px',
        marginLeft: '-3px', // Center on the boundary
        cursor: 'col-resize',
        backgroundColor: isDragging ? '#1976d2' : 'transparent',
        zIndex: 50,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        transition: isDragging ? 'none' : 'left 0.15s ease'
      }}
      onMouseEnter={(e) => {
        if (!isDragging) {
          e.currentTarget.style.backgroundColor = 'rgba(25, 118, 210, 0.5)';
        }
      }}
      onMouseLeave={(e) => {
        if (!isDragging) {
          e.currentTarget.style.backgroundColor = 'transparent';
        }
      }}
    >
      {/* Visual grip indicator */}
      <div style={{
        width: '4px',
        height: '48px',
        backgroundColor: isDragging ? '#fff' : 'rgba(255, 255, 255, 0.4)',
        borderRadius: '2px',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        alignItems: 'center',
        gap: '4px'
      }}>
        <div style={{ width: '2px', height: '2px', backgroundColor: 'rgba(255,255,255,0.7)', borderRadius: '50%' }} />
        <div style={{ width: '2px', height: '2px', backgroundColor: 'rgba(255,255,255,0.7)', borderRadius: '50%' }} />
        <div style={{ width: '2px', height: '2px', backgroundColor: 'rgba(255,255,255,0.7)', borderRadius: '50%' }} />
        <div style={{ width: '2px', height: '2px', backgroundColor: 'rgba(255,255,255,0.7)', borderRadius: '50%' }} />
      </div>
    </div>
  );
};

export default ResizableSplitter;
