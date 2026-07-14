/**
 * LineagePanel - Three-level progressive disclosure for VERITY confidence
 *
 * Level 1 (Summary): Confidence range bar, source agreement badge, What's Missing card
 * Level 2 (Detail): Plain-language timeline of steps with categories and durations
 * Level 3 (Auditor): Technical DAG + mass function diagnostics (toggle, default OFF)
 *
 * Plus OSDU Activity tab (unchanged).
 */

import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { X, RefreshCw, RotateCcw, ChevronDown, ChevronRight, Monitor, Cloud, Rocket, Info } from 'lucide-react';
import {
  ReactFlow,
  Controls,
  Background,
  useNodesState,
  useEdgesState,
  type Node,
  type Edge,
  Position,
  BackgroundVariant,
  Handle,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import type {
  LineageData, LineageNode, LineageSummary,
  ConflictBadge, Recommendation,
} from '../types/chat';
import { OSDUActivityTab } from './OSDUActivityTab';

interface LineagePanelProps {
  isOpen: boolean;
  onClose: () => void;
  panelWidth?: number;
  conversationId: string;
  liveData?: LineageData | null;
}

type PanelTab = 'verity' | 'osdu';
type ViewMode = 'summary' | 'technical';

// Template -> display color mapping
const TEMPLATE_COLORS: Record<string, string> = {
  operator_query: '#7dd3fc',
  metadata_query: '#6b7280',
  seismic_extraction: '#3b82f6',
  amplitude_analysis: '#8b5cf6',
  spatial_analysis: '#06b6d4',
  coherence_check: '#14b8a6',
  snr_computation: '#f59e0b',
  log_extraction: '#10b981',
  well_seismic_tie: '#ec4899',
  formation_pick: '#f97316',
  interpretation: '#a855f7',
  validation: '#6366f1',
  remediation: '#ef4444',
  confidence_score: '#22c55e',
};

const GROUP_LABELS: Record<string, string> = {
  seismic_view: 'Seismic',
  seismic_attribute: 'Attribute',
  well_data: 'Well',
  well_tie: 'Tie',
  interpretation: 'Interp',
  external: 'Operator',
};

// Category badge colors
const CATEGORY_COLORS: Record<string, string> = {
  'Operator': '#7dd3fc',
  'Seismic Data': '#3b82f6',
  'Quality Check': '#f59e0b',
  'Well Data': '#10b981',
  'Interpretation': '#a855f7',
  'Other': '#6b7280',
};

function getConfidenceLevel(belief: number): { label: string; color: string } {
  if (belief >= 0.7) return { label: 'HIGH', color: '#22c55e' };
  if (belief >= 0.4) return { label: 'MODERATE', color: '#f59e0b' };
  return { label: 'LOW', color: '#ef4444' };
}

// ---------------------------------------------------------------------------
// Tooltip component
// ---------------------------------------------------------------------------

function Tooltip({ text, children }: { text: string; children: React.ReactNode }) {
  const [show, setShow] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const [align, setAlign] = useState<'center' | 'left' | 'right'>('center');

  const handleEnter = () => {
    setShow(true);
    // Decide alignment based on position within the panel
    if (ref.current) {
      const rect = ref.current.getBoundingClientRect();
      const parentPanel = ref.current.closest('[data-lineage-panel]');
      if (parentPanel) {
        const panelRect = parentPanel.getBoundingClientRect();
        const spaceLeft = rect.left - panelRect.left;
        const spaceRight = panelRect.right - rect.right;
        if (spaceLeft < 100) setAlign('left');
        else if (spaceRight < 100) setAlign('right');
        else setAlign('center');
      }
    }
  };

  const positionStyle = align === 'left'
    ? { left: 0 }
    : align === 'right'
    ? { right: 0 }
    : { left: '50%', transform: 'translateX(-50%)' };

  return (
    <div
      ref={ref}
      style={{ position: 'relative', display: 'inline-flex' }}
      onMouseEnter={handleEnter}
      onMouseLeave={() => setShow(false)}
    >
      {children}
      {show && (
        <div style={{
          position: 'absolute', bottom: '100%', ...positionStyle,
          marginBottom: '6px', padding: '8px 12px', backgroundColor: '#1e2530',
          border: '1px solid #3a4149', borderRadius: '6px', fontSize: '11px',
          color: '#b1bac4', maxWidth: '280px', width: 'max-content', zIndex: 100,
          lineHeight: '1.4', pointerEvents: 'none', whiteSpace: 'pre-line',
        }}>
          {text}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Level 1: Summary View
// ---------------------------------------------------------------------------

function ConfidenceRangeBar({ belief, plausibility }: { belief: number; plausibility: number }) {
  const level = getConfidenceLevel(belief);
  const belPct = Math.round(belief * 100);
  const plPct = Math.round(plausibility * 100);

  return (
    <Tooltip text="Evidence Support: how well the measured data backs this interpretation. Two things are graded — whether the underlying tool outputs cross quality thresholds, and whether the interpretation's claims stay within what those numbers permit. If the AI overstates what the data shows, this number drops. Left edge is the minimum support; right edge is the maximum possible if remaining uncertainty breaks favorably; the gap is value of additional data.">
      <div style={{ width: '100%' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px' }}>
          <span style={{ fontSize: '20px', fontWeight: 700, color: level.color, fontFamily: 'monospace' }}>
            Evidence Support:&nbsp; {belPct}% &mdash; {plPct}%
          </span>
        </div>
        <div style={{
          width: '100%', height: '12px', backgroundColor: '#1e2530',
          borderRadius: '6px', overflow: 'hidden', position: 'relative',
        }}>
          {/* Plausibility range (lighter) */}
          <div style={{
            position: 'absolute', left: 0, top: 0, height: '100%',
            width: `${plPct}%`, backgroundColor: `${level.color}33`,
            borderRadius: '6px',
          }} />
          {/* Belief range (solid) */}
          <div style={{
            position: 'absolute', left: 0, top: 0, height: '100%',
            width: `${belPct}%`, backgroundColor: level.color,
            borderRadius: '6px', transition: 'width 0.3s ease',
          }} />
        </div>
      </div>
    </Tooltip>
  );
}

function SourceAgreementBadge({ badge }: { badge?: ConflictBadge }) {
  if (!badge) return null;
  const colors: Record<string, { bg: string; fg: string }> = {
    green: { bg: '#22c55e22', fg: '#22c55e' },
    yellow: { bg: '#f59e0b22', fg: '#f59e0b' },
    red: { bg: '#ef444422', fg: '#ef4444' },
  };
  const c = colors[badge.level] || colors.green;

  // Build tooltip: generic explanation + specific conflict detail if available
  const baseTooltips: Record<string, string> = {
    green: 'All evidence sources (seismic, well data, attributes) point in the same direction.',
    yellow: 'Some evidence sources give conflicting signals.',
    red: 'Evidence sources significantly conflict. Interpretation may be unreliable.',
  };
  let tooltipText = baseTooltips[badge.level] || '';
  if (badge.detail) {
    tooltipText += `\n\nConflict: ${badge.detail}`;
  }

  return (
    <Tooltip text={tooltipText}>
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: '2px' }}>
        <span style={{
          fontSize: '12px', padding: '4px 10px', borderRadius: '12px',
          backgroundColor: c.bg, color: c.fg, fontWeight: 600,
        }}>
          {badge.label}
        </span>
        {badge.detail && (
          <span style={{
            fontSize: '11px', color: c.fg, opacity: 0.9,
            paddingLeft: '4px', lineHeight: '1.4',
          }}>
            {badge.detail}
          </span>
        )}
      </div>
    </Tooltip>
  );
}

function WhatsMissingCard({ recommendations }: { recommendations?: Recommendation[] }) {
  if (!recommendations || recommendations.length === 0) return null;

  const impactColors: Record<string, string> = {
    high: '#22c55e',
    moderate: '#f59e0b',
    low: '#6b7280',
  };

  return (
    <Tooltip text="These additional data sources would most reduce uncertainty in this interpretation.">
      <div style={{
        backgroundColor: '#2c323a', borderRadius: '8px', padding: '12px',
        border: '1px solid #3a414944', width: '100%',
      }}>
        <div style={{
          fontSize: '12px', fontWeight: 600, color: '#9ca3af',
          marginBottom: '8px', display: 'flex', alignItems: 'center', gap: '6px',
        }}>
          <Info size={14} />
          What's Missing
        </div>
        <div style={{ fontSize: '12px', color: '#b1bac4' }}>
          Could be strengthened by:
        </div>
        {recommendations.map((rec, i) => (
          <div key={i} style={{ marginTop: '8px', padding: '4px 0' }}>
            <div style={{
              display: 'flex', justifyContent: 'space-between', alignItems: 'center',
            }}>
              <span style={{ fontSize: '12px', fontWeight: 600, color: '#cedfe7' }}>{rec.action}</span>
              <span style={{
                fontSize: '10px', padding: '2px 6px', borderRadius: '4px',
                backgroundColor: `${impactColors[rec.impact] || '#6b7280'}22`,
                color: impactColors[rec.impact] || '#6b7280',
                fontWeight: 600, flexShrink: 0,
              }}>
                {rec.impact} (+{rec.expected_boost}%)
              </span>
            </div>
            {rec.reason && (
              <div style={{ fontSize: '11px', color: '#6b7280', marginTop: '2px', lineHeight: '1.4' }}>
                {rec.reason}
              </div>
            )}
          </div>
        ))}
      </div>
    </Tooltip>
  );
}

function SelfCorrectionIndicator({ remediation }: { remediation?: { visible: boolean; label: string } }) {
  if (!remediation?.visible) return null;
  return (
    <Tooltip text="VERITY detected an issue in the AI's response and automatically corrected it before showing you the result.">
      <div style={{
        display: 'flex', alignItems: 'center', gap: '6px',
        padding: '8px 12px', backgroundColor: '#f59e0b11',
        border: '1px solid #f59e0b33', borderRadius: '8px',
        fontSize: '12px', color: '#f59e0b',
      }}>
        <span style={{ fontWeight: 600 }}>{remediation.label}</span>
      </div>
    </Tooltip>
  );
}

function DisbeliefBanner({ disbelief }: { disbelief?: { visible: boolean; label: string } }) {
  if (!disbelief?.visible) return null;
  return (
    <div style={{
      padding: '6px 12px', backgroundColor: '#ef444411',
      border: '1px solid #ef444433', borderRadius: '8px',
      fontSize: '12px', color: '#ef4444',
    }}>
      {disbelief.label}
    </div>
  );
}

function SummaryView({ summary }: { summary: LineageSummary }) {
  const belief = summary.belief ?? 0;
  const plausibility = summary.plausibility ?? 0;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
      <ConfidenceRangeBar belief={belief} plausibility={plausibility} />
      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
        <SourceAgreementBadge badge={summary.conflict_badge} />
        <Tooltip text={`Based on ${summary.node_count} independent measurements. Higher means more evidence supports this interpretation.`}>
          <span style={{ fontSize: '11px', color: '#6b7280' }}>
            {summary.node_count} steps
          </span>
        </Tooltip>
      </div>
      <DisbeliefBanner disbelief={summary.disbelief} />
      <SelfCorrectionIndicator remediation={summary.remediation} />
      <WhatsMissingCard recommendations={summary.recommendations} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Level 2: Detail View (Timeline)
// ---------------------------------------------------------------------------

function ComputeTierIcon({ tier }: { tier?: string }) {
  const style = { color: '#6b7280', flexShrink: 0 };
  switch (tier) {
    case 'cloud': return <Cloud size={14} style={style} />;
    case 'hpc': return <Rocket size={14} style={style} />;
    default: return <Monitor size={14} style={style} />;
  }
}

function TimelineStep({ node }: { node: LineageNode }) {
  const [expanded, setExpanded] = useState(false);
  const color = TEMPLATE_COLORS[node.template_id] || '#6b7280';
  const level = getConfidenceLevel(node.belief);
  const categoryColor = CATEGORY_COLORS[node.category || 'Other'] || '#6b7280';
  const belPct = Math.round(node.belief * 100);

  return (
    <div style={{
      borderLeft: `2px solid ${color}`,
      paddingLeft: '12px',
      marginLeft: '8px',
      paddingBottom: '12px',
    }}>
      <div
        style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}
        onClick={() => setExpanded(!expanded)}
      >
        {/* Timeline dot */}
        <div style={{
          width: '10px', height: '10px', borderRadius: '50%',
          backgroundColor: level.color, marginLeft: '-18px', flexShrink: 0,
          border: '2px solid #1a1f27',
        }} />
        {expanded ? <ChevronDown size={14} style={{ color: '#6b7280' }} /> : <ChevronRight size={14} style={{ color: '#6b7280' }} />}
        <span style={{ fontSize: '13px', fontWeight: 600, color: '#cedfe7', flex: 1 }}>
          {node.plain_name || node.name}
        </span>
        <span style={{
          fontSize: '10px', padding: '2px 6px', borderRadius: '4px',
          backgroundColor: `${categoryColor}22`, color: categoryColor, fontWeight: 500,
        }}>
          {node.category || GROUP_LABELS[node.evidence_group] || node.evidence_group}
        </span>
        <ComputeTierIcon tier={node.compute_tier} />
        <span style={{
          fontSize: '12px', fontFamily: 'monospace', fontWeight: 600,
          color: level.color,
        }}>
          {belPct}%
        </span>
      </div>

      {expanded && (
        <div style={{
          marginTop: '8px', padding: '8px 12px',
          backgroundColor: '#2c323a', borderRadius: '6px',
          fontSize: '12px',
        }}>
          {node.status === 'remediated' && (
            <div style={{
              fontSize: '11px', color: '#f59e0b', padding: '4px 8px',
              backgroundColor: '#f59e0b11', borderRadius: '4px', marginBottom: '6px',
            }}>
              Auto-corrected during processing
            </div>
          )}

          {/* Reasoning: show diagnostics steps in plain language */}
          {node.diagnostics?.steps && node.diagnostics.steps.length > 0 ? (
            <div style={{ marginBottom: '8px' }}>
              {node.diagnostics.steps.map((step: string, i: number) => (
                <div key={i} style={{
                  fontSize: '12px', color: '#b1bac4',
                  lineHeight: '1.6', paddingLeft: '4px',
                  borderLeft: '2px solid #3a4149',
                  marginBottom: '4px', paddingTop: '2px', paddingBottom: '2px',
                  marginLeft: '2px',
                }}>
                  {step}
                </div>
              ))}
            </div>
          ) : (
            <div style={{ color: '#6b7280', marginBottom: '6px', fontStyle: 'italic' }}>
              No computation details available
            </div>
          )}

          {/* Validation rules sub-list (interpretation nodes) */}
          {(node.diagnostics as any)?.validation_rules && (
            <div style={{
              marginBottom: '8px', padding: '6px 8px',
              backgroundColor: '#1e2530', borderRadius: '4px',
            }}>
              <div style={{
                fontSize: '10px', color: '#6b7280', marginBottom: '6px',
                textTransform: 'uppercase', letterSpacing: '0.5px',
              }}>
                Validation Rules
              </div>
              {((node.diagnostics as any).validation_rules as Array<{ passed: boolean; message: string }>).map((rule, i) => (
                <div key={i} style={{
                  display: 'flex', alignItems: 'flex-start', gap: '6px',
                  fontSize: '11px', lineHeight: '1.5', color: '#b1bac4',
                }}>
                  <span style={{
                    color: rule.passed ? '#22c55e' : '#f59e0b',
                    flexShrink: 0, marginTop: '1px',
                  }}>
                    {rule.passed ? '\u2713' : '\u2717'}
                  </span>
                  <span>{rule.message}</span>
                </div>
              ))}
            </div>
          )}

          {/* Result line */}
          {node.diagnostics?.result && (
            <div style={{
              fontSize: '12px', fontWeight: 600,
              color: node.belief > 0 ? level.color : '#6b7280',
              padding: '4px 8px', backgroundColor: '#21262d', borderRadius: '4px',
              marginBottom: '8px',
            }}>
              {node.diagnostics.result}
            </div>
          )}

          {/* Key stats from tool results */}
          {node.extracted_stats && Object.keys(node.extracted_stats).length > 0 && (
            <div style={{
              padding: '6px 8px', backgroundColor: '#1e2530',
              borderRadius: '4px', marginTop: '4px',
            }}>
              <div style={{ fontSize: '10px', color: '#6b7280', marginBottom: '4px', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
                Measured Values
              </div>
              {Object.entries(node.extracted_stats).map(([key, val]) => (
                <div key={key} style={{
                  fontSize: '11px', fontFamily: 'monospace', color: '#8b949e',
                  lineHeight: '1.5',
                }}>
                  {key}: <span style={{ color: '#cedfe7' }}>
                    {typeof val === 'object' ? JSON.stringify(val) : String(val)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function DetailTimeline({ nodes }: { nodes: LineageNode[] }) {
  if (nodes.length === 0) return null;

  return (
    <div style={{ marginTop: '16px' }}>
      <div style={{
        fontSize: '12px', fontWeight: 600, color: '#9ca3af',
        textTransform: 'uppercase', letterSpacing: '0.5px',
        marginBottom: '12px',
      }}>
        Evidence Timeline
      </div>
      {nodes.map((node) => (
        <TimelineStep key={node.id} node={node} />
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Level 3: Auditor View (existing DAG — unchanged)
// ---------------------------------------------------------------------------

function ConfidenceBar({ value, color, width = 120 }: { value: number; color: string; width?: number }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
      <div style={{
        width: `${width}px`, height: '8px', backgroundColor: '#1e2530',
        borderRadius: '4px', overflow: 'hidden',
      }}>
        <div style={{
          width: `${value * 100}%`, height: '100%', backgroundColor: color,
          borderRadius: '4px', transition: 'width 0.3s ease',
        }} />
      </div>
      <span style={{ fontSize: '12px', color: '#9ca3af', fontFamily: 'monospace' }}>
        {(value * 100).toFixed(1)}%
      </span>
    </div>
  );
}

function SummaryCard({ label, value, subtext, color }: {
  label: string; value: string; subtext?: string; color: string;
}) {
  return (
    <div style={{
      backgroundColor: '#2c323a', borderRadius: '8px', padding: '12px',
      border: `1px solid ${color}33`, flex: 1, minWidth: '100px',
    }}>
      <div style={{ fontSize: '11px', color: '#9ca3af', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
        {label}
      </div>
      <div style={{ fontSize: '20px', fontWeight: 700, color, marginTop: '4px', fontFamily: 'monospace' }}>
        {value}
      </div>
      {subtext && (
        <div style={{ fontSize: '11px', color: '#6b7280', marginTop: '2px' }}>{subtext}</div>
      )}
    </div>
  );
}

function DAGFlowNode({ data }: { data: any }) {
  const node: LineageNode = data.lineageNode;
  const isSelected = data.isSelected;
  const color = TEMPLATE_COLORS[node.template_id] || '#6b7280';
  const level = getConfidenceLevel(node.belief);

  return (
    <div style={{
      backgroundColor: isSelected ? '#3a4550' : '#2c323a',
      border: `2px solid ${isSelected ? color : '#3a4149'}`,
      borderRadius: '8px',
      padding: '8px 12px',
      minWidth: '180px',
      maxWidth: '240px',
    }}>
      <Handle type="target" position={Position.Top} style={{ background: '#6b7280' }} />
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: '6px' }}>
        <div style={{
          width: '8px', height: '8px', borderRadius: '50%',
          backgroundColor: color, flexShrink: 0, marginTop: '5px',
        }} />
        <div style={{
          fontSize: '12px', fontWeight: 600, color: '#cedfe7',
          whiteSpace: 'normal', wordBreak: 'break-word',
          lineHeight: 1.3, flex: 1,
        }}>
          {node.name}
        </div>
      </div>
      <div style={{ display: 'flex', gap: '6px', marginTop: '4px', alignItems: 'center' }}>
        <span style={{
          fontSize: '9px', padding: '1px 5px', borderRadius: '3px',
          backgroundColor: `${color}22`, color, fontWeight: 500,
        }}>
          {GROUP_LABELS[node.evidence_group] || node.evidence_group}
        </span>
        <span style={{
          fontSize: '11px', color: level.color, fontFamily: 'monospace', fontWeight: 600,
        }}>
          {(node.belief * 100).toFixed(0)}%
        </span>
        {node.status === 'remediated' && (
          <span style={{
            fontSize: '9px', padding: '1px 5px', borderRadius: '3px',
            backgroundColor: '#ef444422', color: '#ef4444',
          }}>
            rem
          </span>
        )}
      </div>
      <Handle type="source" position={Position.Bottom} style={{ background: '#6b7280' }} />
    </div>
  );
}

const nodeTypes = { dagNode: DAGFlowNode };

function NodeDetail({ node }: { node: LineageNode }) {
  const color = TEMPLATE_COLORS[node.template_id] || '#6b7280';
  const level = getConfidenceLevel(node.belief);
  const diag = node.diagnostics;
  const stats = node.extracted_stats;

  return (
    <div style={{
      backgroundColor: '#1e2530', borderRadius: '8px', padding: '16px',
      border: `1px solid ${color}44`,
    }}>
      <div style={{ fontSize: '14px', fontWeight: 700, color: '#cedfe7', marginBottom: '12px' }}>
        {node.name}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', fontSize: '12px' }}>
        <div>
          <span style={{ color: '#6b7280' }}>Template: </span>
          <span style={{ color: '#cedfe7' }}>{node.template_id}</span>
        </div>
        <div>
          <span style={{ color: '#6b7280' }}>Evidence: </span>
          <span style={{ color }}>{GROUP_LABELS[node.evidence_group] || node.evidence_group}</span>
        </div>
        <div>
          <span style={{ color: '#6b7280' }}>Status: </span>
          <span style={{ color: node.status === 'remediated' ? '#ef4444' : '#22c55e' }}>
            {node.status}
          </span>
        </div>
        <div>
          <span style={{ color: '#6b7280' }}>Conflict K: </span>
          <span style={{
            color: node.conflict_k >= 0.15 ? '#f59e0b' : '#cedfe7', fontFamily: 'monospace',
          }}>
            {node.conflict_k.toFixed(3)}
          </span>
        </div>
      </div>

      <div style={{ marginTop: '12px' }}>
        <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '4px' }}>Belief</div>
        <ConfidenceBar value={node.belief} color={level.color} width={200} />
      </div>
      <div style={{ marginTop: '8px' }}>
        <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '4px' }}>Plausibility</div>
        <ConfidenceBar value={node.plausibility} color="#3b82f6" width={200} />
      </div>

      {diag && (
        <div style={{
          marginTop: '12px', padding: '10px', backgroundColor: '#161b22',
          borderRadius: '6px', border: '1px solid #30363d',
        }}>
          <div style={{
            fontSize: '11px', fontWeight: 600, color: '#9ca3af',
            textTransform: 'uppercase', letterSpacing: '0.5px', marginBottom: '8px',
          }}>
            Mass Function Computation
          </div>
          {diag.inputs && Object.keys(diag.inputs).length > 0 && (
            <div style={{ marginBottom: '8px' }}>
              <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '4px' }}>Inputs:</div>
              {Object.entries(diag.inputs).map(([key, val]) => (
                <div key={key} style={{
                  fontSize: '12px', fontFamily: 'monospace', color: '#cedfe7',
                  paddingLeft: '8px', lineHeight: '1.6',
                }}>
                  <span style={{ color: '#8b949e' }}>{key}:</span>{' '}
                  <span style={{ color: '#58a6ff' }}>
                    {typeof val === 'object' ? JSON.stringify(val) : String(val)}
                  </span>
                </div>
              ))}
            </div>
          )}
          {diag.steps && diag.steps.length > 0 && (
            <div style={{ marginBottom: '8px' }}>
              <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '4px' }}>Steps:</div>
              {diag.steps.map((step: string, i: number) => (
                <div key={i} style={{
                  fontSize: '11px', fontFamily: 'monospace', color: '#b1bac4',
                  paddingLeft: '8px', lineHeight: '1.6',
                }}>
                  {step}
                </div>
              ))}
            </div>
          )}
          <div style={{
            fontSize: '12px', fontFamily: 'monospace', fontWeight: 600,
            color: node.belief > 0 ? level.color : '#6b7280',
            padding: '4px 8px', backgroundColor: '#21262d', borderRadius: '4px',
          }}>
            {diag.result}
          </div>
        </div>
      )}

      {/* Validation rules (interpretation/validation nodes) */}
      {(diag as any)?.validation_rules && (
        <div style={{
          marginTop: '8px', padding: '8px', backgroundColor: '#161b22',
          borderRadius: '6px', border: '1px solid #30363d',
        }}>
          <div style={{ fontSize: '11px', fontWeight: 600, color: '#6b7280', marginBottom: '6px' }}>
            Validation Rules
          </div>
          {((diag as any).validation_rules as Array<{ passed: boolean; message: string }>).map((rule, i) => (
            <div key={i} style={{
              display: 'flex', alignItems: 'flex-start', gap: '6px',
              fontSize: '11px', fontFamily: 'monospace', lineHeight: '1.5', color: '#b1bac4',
            }}>
              <span style={{
                color: rule.passed ? '#22c55e' : '#f59e0b',
                flexShrink: 0,
              }}>
                {rule.passed ? '\u2713' : '\u2717'}
              </span>
              <span>{rule.message}</span>
            </div>
          ))}
        </div>
      )}

      {stats && Object.keys(stats).length > 0 && (
        <div style={{
          marginTop: '8px', padding: '8px', backgroundColor: '#161b22',
          borderRadius: '6px', border: '1px solid #30363d',
        }}>
          <div style={{ fontSize: '11px', fontWeight: 600, color: '#6b7280', marginBottom: '4px' }}>
            Extracted Stats
          </div>
          {Object.entries(stats).map(([key, val]) => (
            <div key={key} style={{
              fontSize: '11px', fontFamily: 'monospace', color: '#8b949e',
              paddingLeft: '8px', lineHeight: '1.5',
            }}>
              {key}: <span style={{ color: '#cedfe7' }}>
                {typeof val === 'object' ? JSON.stringify(val) : String(val)}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// DAG layout
// ---------------------------------------------------------------------------

function layoutDAG(
  lineageNodes: LineageNode[],
  edges: { parent_id: string; child_id: string }[],
  selectedNodeId: string | null,
): { flowNodes: Node[]; flowEdges: Edge[] } {
  const childrenOf: Record<string, string[]> = {};
  const parentCount: Record<string, number> = {};

  for (const n of lineageNodes) {
    childrenOf[n.id] = [];
    parentCount[n.id] = 0;
  }
  for (const e of edges) {
    if (childrenOf[e.parent_id]) {
      childrenOf[e.parent_id].push(e.child_id);
    }
    if (e.child_id in parentCount) {
      parentCount[e.child_id]++;
    }
  }

  const layers: Record<string, number> = {};
  const queue: string[] = [];

  for (const n of lineageNodes) {
    if (parentCount[n.id] === 0) {
      layers[n.id] = 0;
      queue.push(n.id);
    }
  }

  while (queue.length > 0) {
    const current = queue.shift()!;
    for (const child of (childrenOf[current] || [])) {
      const newLayer = (layers[current] || 0) + 1;
      if (newLayer > (layers[child] || 0)) {
        layers[child] = newLayer;
      }
      parentCount[child]--;
      if (parentCount[child] <= 0) {
        queue.push(child);
      }
    }
  }

  const layerGroups: Record<number, LineageNode[]> = {};
  for (const n of lineageNodes) {
    const layer = layers[n.id] || 0;
    if (!layerGroups[layer]) layerGroups[layer] = [];
    layerGroups[layer].push(n);
  }

  const NODE_WIDTH = 220;
  const NODE_HEIGHT = 80;
  const H_GAP = 40;
  const V_GAP = 96;

  const flowNodes: Node[] = [];
  const maxLayers = Math.max(...Object.keys(layerGroups).map(Number), 0);

  for (let layer = 0; layer <= maxLayers; layer++) {
    const group = layerGroups[layer] || [];
    const totalWidth = group.length * NODE_WIDTH + (group.length - 1) * H_GAP;
    const startX = -totalWidth / 2;

    group.forEach((node, idx) => {
      flowNodes.push({
        id: node.id,
        type: 'dagNode',
        position: {
          x: startX + idx * (NODE_WIDTH + H_GAP),
          y: layer * (NODE_HEIGHT + V_GAP),
        },
        data: {
          lineageNode: node,
          isSelected: selectedNodeId === node.id,
        },
      });
    });
  }

  const flowEdges: Edge[] = edges.map((e, i) => ({
    id: `edge-${i}`,
    source: e.parent_id,
    target: e.child_id,
    style: { stroke: '#4a5568', strokeWidth: 2 },
    animated: false,
  }));

  return { flowNodes, flowEdges };
}

// ---------------------------------------------------------------------------
// Auditor Tab (Technical View — Level 3)
// ---------------------------------------------------------------------------

function AuditorView({
  lineageData,
  selectedNodeId,
  setSelectedNodeId,
}: {
  lineageData: LineageData;
  selectedNodeId: string | null;
  setSelectedNodeId: (id: string | null) => void;
}) {
  const summary = lineageData.summary;
  const nodes = lineageData.nodes;
  const belief = summary?.belief ?? 0;
  const level = getConfidenceLevel(belief);

  const { flowNodes: initialNodes, flowEdges: initialEdges } = useMemo(
    () => layoutDAG(nodes, lineageData.edges, selectedNodeId),
    [nodes, lineageData.edges, selectedNodeId],
  );

  const [flowNodes, setFlowNodes, onNodesChange] = useNodesState(initialNodes);
  const [flowEdges, setFlowEdges, onEdgesChange] = useEdgesState(initialEdges);

  useEffect(() => {
    const { flowNodes: updated, flowEdges: updatedEdges } = layoutDAG(
      nodes, lineageData.edges, selectedNodeId,
    );
    setFlowNodes(updated);
    setFlowEdges(updatedEdges);
  }, [nodes, lineageData.edges, selectedNodeId]);

  const onNodeClick = useCallback((_: any, node: Node) => {
    setSelectedNodeId(selectedNodeId === node.id ? null : node.id);
  }, [selectedNodeId, setSelectedNodeId]);

  const selectedNode = nodes.find(n => n.id === selectedNodeId);

  return (
    <>
      {/* Technical summary cards */}
      <div style={{ display: 'flex', gap: '8px', marginBottom: '12px', flexWrap: 'wrap' }}>
        <SummaryCard label="Evidence Support" value={`${(belief * 100).toFixed(0)}% \u2014 ${((summary.plausibility ?? 0) * 100).toFixed(0)}%`} color={level.color} />
        <SummaryCard
          label="Conflict"
          value={(summary.conflict_k ?? 0).toFixed(3)}
          subtext={summary.conflict_badge?.detail || ((summary.conflict_k ?? 0) >= 0.15 ? 'Sources disagree' : 'Sources agree')}
          color={(summary.conflict_k ?? 0) >= 0.15 ? '#f59e0b' : '#22c55e'}
        />
        <SummaryCard
          label="Ignorance"
          value={`${((summary.ignorance ?? 0) * 100).toFixed(1)}%`}
          subtext="Addressable with more data"
          color="#6b7280"
        />
      </div>

      {/* Combined Evidence Support Bar */}
      <div style={{
        backgroundColor: '#2c323a', borderRadius: '8px', padding: '12px 16px',
        marginBottom: '12px', border: '1px solid #3a4149',
      }}>
        <div style={{
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
          marginBottom: '8px',
        }}>
          <span style={{ fontSize: '12px', color: '#9ca3af' }}>Combined Evidence Support</span>
          <span style={{
            fontSize: '13px', fontWeight: 700, color: level.color, fontFamily: 'monospace',
          }}>
            Bel: {(belief * 100).toFixed(1)}% | Pl: {((summary.plausibility ?? 0) * 100).toFixed(1)}%
          </span>
        </div>
        <ConfidenceBar value={belief} color={level.color} width={300} />
        <div style={{
          display: 'flex', justifyContent: 'space-between', marginTop: '6px',
          fontSize: '11px', color: '#6b7280',
        }}>
          <span>{summary.node_count} activities</span>
          <span>{summary.hops ?? 0} hops</span>
          <span>{summary.remediation_count ?? 0} remediated</span>
        </div>
      </div>

      {/* Interactive DAG */}
      <div style={{
        height: `${Math.min(Math.max(nodes.length * 80, 200), 400)}px`,
        backgroundColor: '#161b22', borderRadius: '8px',
        border: '1px solid #30363d', marginBottom: '12px',
        overflow: 'hidden',
      }}>
        <ReactFlow
          nodes={flowNodes}
          edges={flowEdges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onNodeClick={onNodeClick}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.3 }}
          proOptions={{ hideAttribution: true }}
          minZoom={0.3}
          maxZoom={2}
          style={{ background: '#161b22' }}
        >
          <Controls
            showInteractive={false}
            style={{ bottom: 8, left: 8 }}
          />
          <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="#30363d" />
        </ReactFlow>
      </div>

      {/* Selected node detail */}
      {selectedNode && <NodeDetail node={selectedNode} />}
    </>
  );
}

// ---------------------------------------------------------------------------
// VERITY Tab — combines all three levels
// ---------------------------------------------------------------------------

function VerityTab({
  lineageData,
  selectedNodeId,
  setSelectedNodeId,
  viewMode,
}: {
  lineageData: LineageData;
  selectedNodeId: string | null;
  setSelectedNodeId: (id: string | null) => void;
  viewMode: ViewMode;
}) {
  if (viewMode === 'technical') {
    return (
      <AuditorView
        lineageData={lineageData}
        selectedNodeId={selectedNodeId}
        setSelectedNodeId={setSelectedNodeId}
      />
    );
  }

  // Summary view (default): Level 1 + Level 2
  return (
    <>
      <SummaryView summary={lineageData.summary} />
      <DetailTimeline nodes={lineageData.nodes} />
    </>
  );
}

// ---------------------------------------------------------------------------
// Main Panel
// ---------------------------------------------------------------------------

export const LineagePanel: React.FC<LineagePanelProps> = ({
  isOpen,
  onClose,
  panelWidth = 50,
  conversationId,
  liveData,
}) => {
  const [activeTab, setActiveTab] = useState<PanelTab>('verity');
  const [viewMode, setViewMode] = useState<ViewMode>('summary');
  const [lineageData, setLineageData] = useState<LineageData | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const fetchLineage = async () => {
    if (!conversationId) return;
    setIsLoading(true);
    setError(null);
    try {
      const resp = await fetch(`/api/chat/${conversationId}/lineage`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      setLineageData(data);
    } catch (e: any) {
      setError(e.message || 'Failed to fetch lineage');
    } finally {
      setIsLoading(false);
    }
  };

  const resetDAG = async () => {
    if (!conversationId) return;
    const confirmed = window.confirm(
      'Reset the VERITY DAG and start fresh?\n\n' +
      'Activity records already synced to AWS EDI will be retained ' +
      'in the platform — only the local session state is cleared.'
    );
    if (!confirmed) return;
    try {
      const resp = await fetch(`/api/chat/${conversationId}/lineage`, { method: 'DELETE' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      setLineageData(null);
      setSelectedNodeId(null);
    } catch (e: any) {
      setError(e.message || 'Failed to reset DAG');
    }
  };

  // Use live SSE data when available; fall back to fetch when panel opens idle
  useEffect(() => {
    if (liveData) {
      setLineageData(liveData);
    } else if (isOpen) {
      fetchLineage();
    }
  }, [isOpen, conversationId, liveData]);

  if (!isOpen) return null;

  const summary = lineageData?.summary;
  const nodes = lineageData?.nodes || [];
  const belief = summary?.belief ?? 0;
  const level = getConfidenceLevel(belief);

  return (
    <div data-lineage-panel style={{
      position: 'fixed', top: 0, right: 0,
      width: `${panelWidth}%`, height: '100vh',
      backgroundColor: '#1a1f27', borderLeft: '1px solid #3a4149',
      display: 'flex', flexDirection: 'column', zIndex: 50,
    }}>
      {/* Header */}
      <div style={{
        padding: '12px 16px', borderBottom: '1px solid #3a4149',
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        backgroundColor: '#2c323a',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <span style={{ fontSize: '15px', fontWeight: 700, color: '#cedfe7' }}>
            VERITY Lineage
          </span>
          {summary && summary.node_count > 0 && (
            <span style={{
              fontSize: '11px', padding: '2px 8px', borderRadius: '10px',
              backgroundColor: `${level.color}22`, color: level.color, fontWeight: 600,
            }}>
              {level.label}
            </span>
          )}
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
          {/* View mode toggle */}
          {activeTab === 'verity' && nodes.length > 0 && (
            <button
              onClick={() => setViewMode(viewMode === 'summary' ? 'technical' : 'summary')}
              style={{
                padding: '4px 10px', fontSize: '11px',
                backgroundColor: viewMode === 'technical' ? '#3b82f622' : 'transparent',
                color: viewMode === 'technical' ? '#58a6ff' : '#6b7280',
                border: '1px solid #3a4149', borderRadius: '4px',
                cursor: 'pointer', fontWeight: 500,
              }}
              title={viewMode === 'summary' ? 'Switch to Technical View' : 'Switch to Summary View'}
            >
              {viewMode === 'summary' ? 'Technical View' : 'Summary View'}
            </button>
          )}
          <button
            onClick={fetchLineage}
            style={{
              padding: '4px', backgroundColor: 'transparent', border: 'none',
              color: '#9ca3af', cursor: 'pointer', borderRadius: '4px',
            }}
            title="Refresh lineage"
          >
            <RefreshCw size={16} className={isLoading ? 'animate-spin' : ''} />
          </button>
          <button
            onClick={resetDAG}
            style={{
              padding: '4px', backgroundColor: 'transparent', border: 'none',
              color: '#9ca3af', cursor: 'pointer', borderRadius: '4px',
            }}
            title="Reset DAG (start fresh)"
          >
            <RotateCcw size={16} />
          </button>
          <button
            onClick={onClose}
            aria-label="Close lineage panel"
            title="Close"
            style={{
              padding: '4px', backgroundColor: 'transparent', border: 'none',
              color: '#9ca3af', cursor: 'pointer', borderRadius: '4px',
            }}
          >
            <X size={16} />
          </button>
        </div>
      </div>

      {/* Tab bar */}
      <div style={{
        display: 'flex', borderBottom: '1px solid #3a4149',
        backgroundColor: '#2c323a', padding: '0 16px',
      }}>
        {(['verity', 'osdu'] as PanelTab[]).map((tab) => (
          <button
            key={tab}
            onClick={() => setActiveTab(tab)}
            aria-label={tab === 'verity' ? 'VERITY tab' : 'AWS EDI tab'}
            data-testid={tab === 'verity' ? 'lineage-tab-verity' : 'lineage-tab-osdu'}
            style={{
              padding: '10px 16px',
              fontSize: '13px',
              fontWeight: activeTab === tab ? 600 : 400,
              color: activeTab === tab ? '#cedfe7' : '#6b7280',
              backgroundColor: 'transparent',
              border: 'none',
              borderBottom: activeTab === tab ? '2px solid #58a6ff' : '2px solid transparent',
              cursor: 'pointer',
              transition: 'all 0.2s',
            }}
          >
            {tab === 'verity' ? (
              'VERITY'
            ) : (
              <span style={{
                display: 'inline-flex', flexDirection: 'column', alignItems: 'center',
                gap: '2px', verticalAlign: 'middle',
              }}>
                <img
                  src="/edi-logo.png"
                  alt="AWS EDI"
                  title="AWS Energy Data Insights"
                  style={{ height: '32px' }}
                />
                <span style={{ fontSize: '10px', fontWeight: 600, letterSpacing: '0.5px' }}>
                  AWS EDI
                </span>
              </span>
            )}
          </button>
        ))}
      </div>

      {/* Content */}
      <div data-testid="lineage-panel-scroll" style={{ flex: 1, overflow: 'auto', padding: '16px' }}>
        {isLoading && activeTab === 'verity' && (
          <div style={{ textAlign: 'center', padding: '40px', color: '#6b7280' }}>
            Loading lineage...
          </div>
        )}

        {error && activeTab === 'verity' && (
          <div style={{
            padding: '12px', backgroundColor: '#ef444422', borderRadius: '8px',
            color: '#ef4444', fontSize: '13px',
          }}>
            {error}
          </div>
        )}

        {activeTab === 'verity' && !isLoading && !error && nodes.length === 0 && (
          <div style={{ textAlign: 'center', padding: '40px', color: '#6b7280', fontSize: '13px' }}>
            No lineage data yet. Send a query with seismic tool calls to build a VERITY DAG.
          </div>
        )}

        {activeTab === 'verity' && !isLoading && lineageData && nodes.length > 0 && (
          <VerityTab
            lineageData={lineageData}
            selectedNodeId={selectedNodeId}
            setSelectedNodeId={setSelectedNodeId}
            viewMode={viewMode}
          />
        )}

        {activeTab === 'osdu' && (
          <OSDUActivityTab conversationId={conversationId} />
        )}
      </div>
    </div>
  );
};
