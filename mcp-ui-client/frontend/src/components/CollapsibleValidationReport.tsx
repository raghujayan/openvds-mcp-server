/**
 * CollapsibleValidationReport - Collapsible container for VERITY validation reports
 *
 * Displays confidence scores in the always-visible header and full details on expand.
 */

import React, { useState } from 'react';

interface CollapsibleValidationReportProps {
  content: string;
  verdict: 'APPROVED' | 'WARNING' | 'REJECTED';
}

function parseVerityScores(content: string): { belief: number | null; plausibility: number | null; level: string | null } {
  // Parse "Bel: 82.7%, Pl: 99.2%" from VERITY footer
  const belMatch = content.match(/Bel:\s*([\d.]+)%/);
  const plMatch = content.match(/Pl:\s*([\d.]+)%/);
  const levelMatch = content.match(/\b(HIGH|MODERATE|LOW)\b/);
  return {
    belief: belMatch ? parseFloat(belMatch[1]) / 100 : null,
    plausibility: plMatch ? parseFloat(plMatch[1]) / 100 : null,
    level: levelMatch ? levelMatch[1] : null,
  };
}

function getConfidenceColor(level: string | null): string {
  if (level === 'HIGH') return '#22c55e';
  if (level === 'MODERATE') return '#f59e0b';
  if (level === 'LOW') return '#ef4444';
  return '#9ca3af';
}

export function CollapsibleValidationReport({ content, verdict: _verdict }: CollapsibleValidationReportProps) {
  const [isExpanded, setIsExpanded] = useState(false);
  const scores = parseVerityScores(content);
  const isVerity = scores.belief !== null;
  const confidenceColor = getConfidenceColor(scores.level);

  const colors = { bg: '#3a4149', border: isVerity ? confidenceColor + '66' : '#9ca3af', text: '#cedfe7' };

  return (
    <div style={{
      backgroundColor: '#3a4149',
      border: `1px solid ${colors.border}`,
      borderRadius: '8px',
      margin: '12px 0',
      overflow: 'hidden'
    }}>
      {/* Header - Always visible */}
      <button
        onClick={() => setIsExpanded(!isExpanded)}
        style={{
          width: '100%',
          padding: '12px 16px',
          backgroundColor: colors.bg,
          border: 'none',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          cursor: 'pointer',
          transition: 'all 0.2s',
          outline: 'none'
        }}
        onMouseEnter={(e) => {
          e.currentTarget.style.backgroundColor = '#4a5259';
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.backgroundColor = colors.bg;
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{
            width: '8px',
            height: '8px',
            borderRadius: '50%',
            backgroundColor: isVerity ? confidenceColor : colors.text,
            animation: 'pulse 2s ease-in-out infinite'
          }}></div>
          <span style={{
            fontSize: '14px',
            fontWeight: 600,
            color: colors.text
          }}>
            {isVerity ? 'VERITY' : 'Validation Report'}
          </span>
          {/* Confidence scores visible in header */}
          {isVerity && scores.belief !== null && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginLeft: '4px' }}>
              <span style={{
                fontSize: '12px', fontFamily: 'monospace', color: confidenceColor, fontWeight: 600,
              }}>
                Bel: {(scores.belief * 100).toFixed(1)}%
              </span>
              {scores.plausibility !== null && (
                <span style={{
                  fontSize: '12px', fontFamily: 'monospace', color: '#3b82f6', fontWeight: 600,
                }}>
                  Pl: {(scores.plausibility * 100).toFixed(1)}%
                </span>
              )}
              {/* Mini confidence bar */}
              <div style={{
                width: '60px', height: '6px', backgroundColor: '#1e2530',
                borderRadius: '3px', overflow: 'hidden',
              }}>
                <div style={{
                  width: `${scores.belief * 100}%`, height: '100%',
                  backgroundColor: confidenceColor, borderRadius: '3px',
                }} />
              </div>
              <span style={{
                fontSize: '10px', padding: '1px 6px', borderRadius: '8px',
                backgroundColor: confidenceColor + '22', color: confidenceColor, fontWeight: 600,
              }}>
                {scores.level}
              </span>
            </div>
          )}
        </div>
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          stroke={colors.text}
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          style={{
            transform: isExpanded ? 'rotate(180deg)' : 'rotate(0deg)',
            transition: 'transform 0.2s'
          }}
        >
          <polyline points="6 9 12 15 18 9"></polyline>
        </svg>
      </button>

      {/* Expandable content */}
      {isExpanded && (
        <div style={{
          padding: '16px',
          backgroundColor: '#3a4149',
          borderTop: `1px solid ${colors.border}`
        }}>
          <pre style={{
            fontSize: '12px',
            color: '#cedfe7',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
            margin: 0,
            fontFamily: 'monospace',
            lineHeight: '1.6'
          }}>
            {content}
          </pre>
        </div>
      )}
    </div>
  );
}
