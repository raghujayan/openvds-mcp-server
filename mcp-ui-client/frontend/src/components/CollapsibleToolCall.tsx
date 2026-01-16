/**
 * CollapsibleToolCall - Compact expandable component for tool execution details
 */

import React, { useState } from 'react';
import { ChevronDown, ChevronRight, Clock, CheckCircle, XCircle, Loader, Wrench } from 'lucide-react';

interface CollapsibleToolCallProps {
  name: string;
  input: any;
  status?: 'executing' | 'completed' | 'error';
  duration?: number;
  preview?: string;
  compact?: boolean;
}

export const CollapsibleToolCall: React.FC<CollapsibleToolCallProps> = ({ 
  name, 
  input, 
  status = 'completed',
  duration,
  preview,
  compact = true
}) => {
  const [isExpanded, setIsExpanded] = useState(false);

  const getStatusIcon = () => {
    const size = compact ? 'w-2.5 h-2.5' : 'w-3 h-3';
    switch (status) {
      case 'executing':
        return <Loader className={`${size} animate-spin`} style={{ color: '#dcb426' }} />;
      case 'completed':
        return <CheckCircle className={size} style={{ color: '#4caf50' }} />;
      case 'error':
        return <XCircle className={size} style={{ color: '#f44336' }} />;
      default:
        return null;
    }
  };

  const getStatusColor = () => {
    switch (status) {
      case 'executing':
        return { borderColor: 'rgba(220, 180, 38, 0.3)', backgroundColor: 'rgba(220, 180, 38, 0.02)' };
      case 'completed':
        return { borderColor: 'rgba(76, 175, 80, 0.2)', backgroundColor: 'rgba(76, 175, 80, 0.02)' };
      case 'error':
        return { borderColor: 'rgba(244, 67, 54, 0.3)', backgroundColor: 'rgba(244, 67, 54, 0.02)' };
      default:
        return { borderColor: 'rgba(255, 255, 255, 0.06)', backgroundColor: 'rgba(0, 0, 0, 0.1)' };
    }
  };

  const formatValue = (value: any): string => {
    if (value === null || value === undefined) return 'null';
    if (typeof value === 'boolean') return value ? 'true' : 'false';
    if (typeof value === 'number') return value.toString();
    if (typeof value === 'string') return value;
    if (Array.isArray(value)) return JSON.stringify(value);
    if (typeof value === 'object') return JSON.stringify(value);
    return String(value);
  };

  return (
    <div 
      className="border rounded mb-1 overflow-hidden transition-all"
      style={getStatusColor()}
    >
      <div
        className="flex items-center cursor-pointer hover:opacity-90 transition-opacity"
        onClick={() => setIsExpanded(!isExpanded)}
        style={{ 
          backgroundColor: 'rgba(0, 0, 0, 0.06)',
          padding: compact ? '4px 8px' : '8px 12px'
        }}
      >
        <div className="flex items-center gap-1.5 flex-1 min-w-0">
          {getStatusIcon()}
          <span 
            className="font-medium truncate" 
            style={{ 
              color: '#60a5fa',
              fontSize: compact ? '10px' : '12px'
            }}
          >
            {name}
          </span>
          {status === 'executing' && (
            <span 
              className="animate-pulse flex-shrink-0" 
              style={{ color: '#dcb426', fontSize: '9px' }}
            >
              ...
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5 flex-shrink-0">
          {duration !== undefined && (
            <div 
              className="flex items-center gap-0.5" 
              style={{ color: '#9ca3af', fontSize: '9px' }}
            >
              <Clock className="w-2 h-2" />
              <span>{(duration / 1000).toFixed(1)}s</span>
            </div>
          )}
          {isExpanded ? (
            <ChevronDown className="w-2.5 h-2.5" style={{ color: '#9ca3af' }} />
          ) : (
            <ChevronRight className="w-2.5 h-2.5" style={{ color: '#9ca3af' }} />
          )}
        </div>
      </div>

      {isExpanded && (
        <div className="px-2 pb-2" style={{ borderTop: '1px solid rgba(255, 255, 255, 0.03)' }}>
          {input && Object.keys(input).length > 0 && (
            <div className="mt-1.5">
              <div className="font-medium mb-0.5" style={{ color: '#9ca3af', fontSize: '9px' }}>
                Parameters
              </div>
              <div 
                className="rounded p-1.5 font-mono"
                style={{ backgroundColor: 'rgba(0, 0, 0, 0.2)', fontSize: '9px' }}
              >
                {Object.entries(input).map(([key, value]) => (
                  <div key={key} className="flex mb-0.5 last:mb-0">
                    <span style={{ color: '#60a5fa', minWidth: '80px', flexShrink: 0 }}>
                      {key}:
                    </span>
                    <span style={{ color: '#cedfe7', wordBreak: 'break-all', whiteSpace: 'pre-wrap' }}>
                      {formatValue(value)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {preview && (
            <div className="mt-1.5">
              <div className="font-medium mb-0.5" style={{ color: '#4caf50', fontSize: '9px' }}>
                Result
              </div>
              <div 
                className="rounded p-1.5 font-mono overflow-x-auto"
                style={{ 
                  backgroundColor: 'rgba(76, 175, 80, 0.06)',
                  color: '#cedfe7',
                  maxHeight: '100px',
                  overflowY: 'auto',
                  fontSize: '9px'
                }}
              >
                <pre style={{ margin: 0, whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>
                  {preview}
                </pre>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

interface ToolsSectionProps {
  toolCalls: Array<{
    id: string;
    name: string;
    input: any;
    status: string;
    startTime?: number;
    preview?: string;
    duration?: number;
  }>;
}

export const ToolsSection: React.FC<ToolsSectionProps> = ({ toolCalls }) => {
  const [isExpanded, setIsExpanded] = useState(false);
  
  const completedCount = toolCalls.filter(tc => tc.status === 'completed').length;
  const hasExecuting = toolCalls.some(tc => tc.status === 'executing');
  
  return (
    <div style={{
      borderTop: '1px solid rgba(206, 223, 231, 0.12)',
      paddingTop: '6px',
      marginTop: '4px'
    }}>
      {/* Master Toggle Header - Single line */}
      <div
        onClick={() => setIsExpanded(!isExpanded)}
        style={{
          display: 'flex',
          alignItems: 'center',
          cursor: 'pointer',
          padding: '3px 0',
          marginBottom: '4px'
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px', flex: 1 }}>
          <Wrench className="w-2.5 h-2.5 flex-shrink-0" style={{ color: '#9ca3af' }} />
          <span style={{ 
            fontSize: '10px', 
            fontWeight: 600, 
            color: '#9ca3af',
            textTransform: 'uppercase',
            letterSpacing: '0.3px'
          }}>
            Tools
          </span>
          <span style={{
            fontSize: '9px',
            color: hasExecuting ? '#dcb426' : '#4caf50',
            backgroundColor: hasExecuting ? 'rgba(220, 180, 38, 0.12)' : 'rgba(76, 175, 80, 0.12)',
            padding: '0px 5px',
            borderRadius: '6px',
            fontWeight: 500
          }}>
            {completedCount}/{toolCalls.length}
          </span>
          {hasExecuting && (
            <Loader className="w-2.5 h-2.5 animate-spin flex-shrink-0" style={{ color: '#dcb426' }} />
          )}
        </div>
        {isExpanded ? (
          <ChevronDown className="w-2.5 h-2.5 flex-shrink-0" style={{ color: '#9ca3af' }} />
        ) : (
          <ChevronRight className="w-2.5 h-2.5 flex-shrink-0" style={{ color: '#9ca3af' }} />
        )}
      </div>
      
      {/* Tool List - Collapsible */}
      {isExpanded && (
        <div style={{ maxHeight: '250px', overflowY: 'auto', paddingRight: '2px' }}>
          {toolCalls.map((tc, i) => (
            <CollapsibleToolCall
              key={i}
              name={tc.name}
              input={tc.input}
              status={tc.status as 'executing' | 'completed' | 'error'}
              duration={tc.duration}
              preview={tc.preview}
              compact={true}
            />
          ))}
        </div>
      )}
      
      {/* Compact summary when collapsed */}
      {!isExpanded && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '3px' }}>
          {toolCalls.map((tc, i) => (
            <span
              key={i}
              style={{
                fontSize: '9px',
                padding: '1px 5px',
                borderRadius: '3px',
                backgroundColor: tc.status === 'completed' 
                  ? 'rgba(76, 175, 80, 0.1)' 
                  : tc.status === 'executing'
                    ? 'rgba(220, 180, 38, 0.1)'
                    : 'rgba(244, 67, 54, 0.1)',
                color: tc.status === 'completed' 
                  ? '#4caf50' 
                  : tc.status === 'executing'
                    ? '#dcb426'
                    : '#f44336',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '3px'
              }}
            >
              {tc.status === 'completed' ? '✓' : tc.status === 'executing' ? '⋯' : '✗'}
              {tc.name}
            </span>
          ))}
        </div>
      )}
    </div>
  );
};
