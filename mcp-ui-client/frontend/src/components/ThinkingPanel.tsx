/**
 * ThinkingPanel - Displays Claude's extended thinking/reasoning process in real-time
 */

import React, { useState, useEffect, useRef } from 'react';
import { ChevronDown, ChevronRight, Brain } from 'lucide-react';

interface ThinkingPanelProps {
  thinking: string;
  isActive: boolean;
  isExpanded?: boolean;
  onToggleExpand?: () => void;
  phase?: 'initial' | 'analyzing_results';
  previousThinking?: string[];
}

export const ThinkingPanel: React.FC<ThinkingPanelProps> = ({ 
  thinking, 
  isActive,
  isExpanded: controlledExpanded,
  onToggleExpand,
  phase = 'initial',
  previousThinking = []
}) => {
  const [internalExpanded, setInternalExpanded] = useState(false);
  const contentRef = useRef<HTMLDivElement>(null);
  
  const isExpanded = controlledExpanded !== undefined ? controlledExpanded : internalExpanded;
  const toggleExpand = onToggleExpand || (() => setInternalExpanded(!internalExpanded));

  useEffect(() => {
    if (isActive && contentRef.current && isExpanded) {
      contentRef.current.scrollTop = contentRef.current.scrollHeight;
    }
  }, [thinking, isActive, isExpanded]);

  if (!thinking && !isActive) {
    return null;
  }

  return (
    <div 
      className="border rounded my-1.5 transition-all"
      style={{ 
        backgroundColor: 'rgba(59, 130, 246, 0.08)',
        borderColor: isActive ? 'rgba(59, 130, 246, 0.4)' : 'rgba(59, 130, 246, 0.15)',
        maxHeight: '500px',
        display: 'flex',
        flexDirection: 'column'
      }}
    >
      {/* Header - Single line, compact */}
      <div
        className="flex items-center cursor-pointer hover:opacity-80 transition-opacity"
        onClick={toggleExpand}
        style={{ padding: '6px 10px' }}
      >
        <div className="flex items-center gap-1.5 flex-1 min-w-0">
          <Brain 
            className={`w-3 h-3 flex-shrink-0 ${isActive ? 'animate-pulse' : ''}`} 
            style={{ color: '#60a5fa' }} 
          />
          <span style={{ color: '#93c5fd', fontSize: '11px', fontWeight: 500 }}>
            {isActive 
              ? (phase === 'analyzing_results' ? 'Analyzing results...' : 'Thinking...') 
              : 'Thought Process'}
          </span>
          {thinking && (
            <span style={{ color: '#9ca3af', fontSize: '10px' }}>
              · {thinking.length.toLocaleString()} chars
            </span>
          )}
          {isActive && (
            <span className="flex items-center gap-1 flex-shrink-0">
              <span 
                className="w-1.5 h-1.5 rounded-full animate-pulse" 
                style={{ backgroundColor: '#60a5fa' }}
              />
            </span>
          )}
        </div>
        {isExpanded ? (
          <ChevronDown className="w-3 h-3 flex-shrink-0" style={{ color: '#9ca3af' }} />
        ) : (
          <ChevronRight className="w-3 h-3 flex-shrink-0" style={{ color: '#9ca3af' }} />
        )}
      </div>

      {/* Expandable Content */}
      {isExpanded && (
        <div 
          ref={contentRef}
          className="px-2.5 pb-2.5 thinking-scroll"
          style={{ 
            borderTop: '1px solid rgba(59, 130, 246, 0.15)',
            maxHeight: '350px',
            overflowY: 'auto',
            overflowX: 'hidden',
            scrollbarWidth: 'thin',
            scrollbarColor: 'rgba(96, 165, 250, 0.5) transparent'
          }}
        >
          {/* Previous thinking phases */}
          {previousThinking.length > 0 && (
            <div style={{ marginBottom: '8px' }}>
              {previousThinking.map((prevThink, idx) => (
                <div key={idx} style={{ marginBottom: '6px' }}>
                  <div style={{ 
                    fontSize: '10px', 
                    color: '#60a5fa', 
                    marginBottom: '3px',
                    fontWeight: 500 
                  }}>
                    Phase {idx + 1}: Initial Analysis
                  </div>
                  <div 
                    className="whitespace-pre-wrap font-mono leading-relaxed"
                    style={{ 
                      color: '#9ca3af',
                      fontSize: '10px',
                      maxHeight: '80px',
                      overflow: 'hidden',
                      borderBottom: '1px solid rgba(59, 130, 246, 0.15)',
                      paddingBottom: '6px'
                    }}
                  >
                    {prevThink.slice(0, 500)}{prevThink.length > 500 ? '...' : ''}
                  </div>
                </div>
              ))}
              {thinking && (
                <div style={{ 
                  fontSize: '10px', 
                  color: '#60a5fa', 
                  marginBottom: '3px',
                  fontWeight: 500 
                }}>
                  Phase {previousThinking.length + 1}: {phase === 'analyzing_results' ? 'Analyzing Results' : 'Continuing'}
                </div>
              )}
            </div>
          )}
          
          {/* Current thinking */}
          <div 
            className="whitespace-pre-wrap font-mono leading-relaxed"
            style={{ color: '#d1d5db', fontSize: '11px' }}
          >
            {thinking || (
              <span className="italic" style={{ color: '#6b7280' }}>
                {phase === 'analyzing_results' ? 'Processing...' : 'Analyzing...'}
              </span>
            )}
            {isActive && (
              <span 
                className="inline-block w-1.5 h-3 ml-0.5 animate-pulse" 
                style={{ backgroundColor: '#60a5fa' }}
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export default ThinkingPanel;
