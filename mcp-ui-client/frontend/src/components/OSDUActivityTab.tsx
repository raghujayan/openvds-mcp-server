/**
 * OSDUActivityTab - OSDU Activity records with provenance and filtering
 *
 * Shows each activity's four provenance dimensions:
 *   What: specific description of the action
 *   Who: actor (MCP tool, Claude, Rule Engine)
 *   Inputs/Outputs: data references with URIs
 *   Why: the operator query that triggered the chain
 *
 * Three category filters: Tool Evidence | AI Validation | Scoring
 */

import React, { useState, useEffect } from 'react';
import { RefreshCw, ExternalLink, Copy, Check, Cloud, CloudOff, ChevronDown, ChevronRight, Filter } from 'lucide-react';
import { OSDUActivityData, OSDUActivityNode } from '../types/chat';

const TEMPLATE_COLORS: Record<string, string> = {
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
  remediation: '#f43f5e',
  confidence_score: '#22c55e',
};

const SYNC_STATUS_STYLES: Record<string, { bg: string; color: string; label: string }> = {
  synced: { bg: '#22c55e22', color: '#22c55e', label: 'Synced' },
  pending: { bg: '#f59e0b22', color: '#f59e0b', label: 'Pending' },
  failed: { bg: '#ef444422', color: '#ef4444', label: 'Failed' },
  disabled: { bg: '#6b728022', color: '#6b7280', label: 'Disabled' },
};

const CATEGORY_STYLES: Record<string, { bg: string; color: string; label: string }> = {
  tool_evidence: { bg: '#22c55e18', color: '#22c55e', label: 'Tool Evidence' },
  ai_validation: { bg: '#a855f718', color: '#a855f7', label: 'AI Validation' },
  scoring: { bg: '#6b728018', color: '#9ca3af', label: 'Scoring' },
};

type CategoryFilter = 'all' | 'tool_evidence' | 'ai_validation' | 'scoring' | 'synced_only';

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  const handleCopy = (e: React.MouseEvent) => {
    e.stopPropagation();
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  return (
    <button onClick={handleCopy}
      style={{ padding: '2px', backgroundColor: 'transparent', border: 'none',
        color: copied ? '#22c55e' : '#6b7280', cursor: 'pointer' }}
      title="Copy to clipboard">
      {copied ? <Check size={12} /> : <Copy size={12} />}
    </button>
  );
}

function DataRefList({ label, refs }: { label: string; refs?: Array<{ ref_type: string; uri: string; parameters: Record<string, any> }> }) {
  if (!refs || refs.length === 0) return null;
  return (
    <div style={{ marginTop: '6px' }}>
      <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '2px' }}>{label}:</div>
      {refs.map((ref, i) => (
        <div key={i} style={{ display: 'flex', alignItems: 'center', gap: '6px', paddingLeft: '8px', marginBottom: '2px' }}>
          <span style={{
            fontSize: '9px', padding: '1px 5px', borderRadius: '3px',
            backgroundColor: '#3b82f622', color: '#60a5fa', fontWeight: 600,
          }}>{ref.ref_type}</span>
          <code style={{ fontSize: '11px', color: '#cedfe7', fontFamily: 'monospace' }}>{ref.uri}</code>
          {ref.parameters && Object.keys(ref.parameters).length > 0 && (
            <span style={{ fontSize: '10px', color: '#6b7280' }}>
              ({Object.entries(ref.parameters).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(', ')})
            </span>
          )}
        </div>
      ))}
    </div>
  );
}

function ValidationRulesList({ rules }: { rules?: Array<{ rule_id: string; passed: boolean; message: string; tier: string }> }) {
  if (!rules || rules.length === 0) return null;
  return (
    <div style={{ marginTop: '6px' }}>
      <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '2px' }}>Validation Rules:</div>
      {rules.map((r, i) => (
        <div key={i} style={{ display: 'flex', alignItems: 'center', gap: '6px', paddingLeft: '8px', marginBottom: '1px' }}>
          <span style={{ color: r.passed ? '#22c55e' : r.tier === 'CRITICAL' ? '#ef4444' : '#f59e0b', fontSize: '11px' }}>
            {r.passed ? '\u2713' : '\u2717'}
          </span>
          <span style={{ fontSize: '11px', color: '#9ca3af', fontFamily: 'monospace' }}>{r.rule_id}</span>
          <span style={{ fontSize: '11px', color: r.passed ? '#6b7280' : '#cedfe7' }}>{r.message}</span>
        </div>
      ))}
    </div>
  );
}

function ExtractedStatsDisplay({ stats }: { stats?: Record<string, any> | null }) {
  if (!stats || Object.keys(stats).length === 0) return null;
  return (
    <div style={{ marginTop: '6px' }}>
      <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '2px' }}>Measured Values:</div>
      <div style={{
        padding: '4px 8px', backgroundColor: '#161b22', borderRadius: '4px',
        fontSize: '11px', fontFamily: 'monospace', display: 'flex', flexWrap: 'wrap', gap: '8px',
      }}>
        {Object.entries(stats).map(([k, v]) => (
          <span key={k}>
            <span style={{ color: '#6b7280' }}>{k}=</span>
            <span style={{ color: '#58a6ff' }}>{typeof v === 'number' ? v.toFixed(3) : String(v)}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

function OSDURecordCard({ node }: { node: OSDUActivityNode }) {
  const [expanded, setExpanded] = useState(false);
  const color = TEMPLATE_COLORS[node.template_id] || '#6b7280';
  const status = SYNC_STATUS_STYLES[node.sync_status] || SYNC_STATUS_STYLES.disabled;
  const catStyle = CATEGORY_STYLES[node.category || 'tool_evidence'] || CATEGORY_STYLES.tool_evidence;

  return (
    <div
      style={{
        backgroundColor: '#2c323a', borderRadius: '8px', padding: '12px',
        border: `1px solid ${expanded ? color + '44' : '#3a4149'}`,
        marginBottom: '8px', cursor: 'pointer', transition: 'border-color 0.2s',
      }}
      onClick={() => setExpanded(!expanded)}
    >
      {/* Header row */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
        {expanded ? <ChevronDown size={12} style={{ color: '#6b7280', flexShrink: 0 }} /> : <ChevronRight size={12} style={{ color: '#6b7280', flexShrink: 0 }} />}
        <div style={{
          width: '8px', height: '8px', borderRadius: '50%',
          backgroundColor: color, flexShrink: 0,
        }} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{
            fontSize: '13px', fontWeight: 600, color: '#cedfe7',
            whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
          }}>
            {node.name}
          </div>
        </div>
        {/* Category badge */}
        <span style={{
          fontSize: '9px', padding: '2px 6px', borderRadius: '3px',
          backgroundColor: catStyle.bg, color: catStyle.color, fontWeight: 600,
          flexShrink: 0,
        }}>
          {catStyle.label}
        </span>
        {/* Sync status badge */}
        <span style={{
          fontSize: '10px', padding: '2px 8px', borderRadius: '4px',
          backgroundColor: status.bg, color: status.color, fontWeight: 600,
          flexShrink: 0,
        }}>
          {status.label}
        </span>
      </div>

      {/* Description (always visible) */}
      {node.description && node.description !== node.name && (
        <div style={{
          marginTop: '4px', paddingLeft: '28px', fontSize: '12px', color: '#9ca3af',
          whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
        }}>
          {node.description}
        </div>
      )}

      {/* OSDU Record ID */}
      {node.osdu_record_id && (
        <div style={{ marginTop: '6px', paddingLeft: '28px', display: 'flex', alignItems: 'center', gap: '6px' }}>
          <code style={{
            fontSize: '11px', color: '#8b949e', fontFamily: 'monospace',
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1,
          }}>{node.osdu_record_id}</code>
          <CopyButton text={node.osdu_record_id} />
          {node.osdu_url && (
            <a href={node.osdu_url} target="_blank" rel="noopener noreferrer"
              onClick={(e) => e.stopPropagation()} style={{ color: '#58a6ff', flexShrink: 0 }}
              title="Open in AWS EDI">
              <ExternalLink size={12} />
            </a>
          )}
        </div>
      )}

      {/* Expanded provenance details */}
      {expanded && (
        <div style={{
          marginTop: '10px', padding: '10px', backgroundColor: '#1e2530',
          borderRadius: '6px', border: '1px solid #30363d',
        }}>
          {/* Who + When + Compute */}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', fontSize: '12px', marginBottom: '8px' }}>
            {(node as any).operator && (
              <div>
                <span style={{ color: '#6b7280' }}>Operator: </span>
                <span style={{ color: '#f59e0b' }}>{(node as any).operator}</span>
              </div>
            )}
            {node.actor && (
              <div>
                <span style={{ color: '#6b7280' }}>Actor: </span>
                <span style={{ color: '#cedfe7' }}>{node.actor}</span>
              </div>
            )}
            {(node as any).model_name && (
              <div>
                <span style={{ color: '#6b7280' }}>Model: </span>
                <span style={{ color: '#a855f7', fontFamily: 'monospace', fontSize: '11px' }}>{(node as any).model_name}</span>
              </div>
            )}
            {node.compute_tier && (
              <div>
                <span style={{ color: '#6b7280' }}>Compute: </span>
                <span style={{ color: '#cedfe7' }}>{node.compute_tier}</span>
              </div>
            )}
            {node.evidence_group && (
              <div>
                <span style={{ color: '#6b7280' }}>Evidence: </span>
                <span style={{ color }}>{node.evidence_group}</span>
              </div>
            )}
            {node.timestamp && (
              <div>
                <span style={{ color: '#6b7280' }}>When: </span>
                <span style={{ color: '#cedfe7' }}>{new Date(node.timestamp).toLocaleString()}</span>
              </div>
            )}
          </div>

          {/* Why (trigger query) */}
          {node.trigger_query && (
            <div style={{
              padding: '6px 8px', backgroundColor: '#161b22', borderRadius: '4px',
              marginBottom: '8px', fontSize: '12px',
            }}>
              <span style={{ color: '#6b7280' }}>Why: </span>
              <span style={{ color: '#cedfe7', fontStyle: 'italic' }}>"{node.trigger_query}"</span>
            </div>
          )}

          {/* Belief / Mass */}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px', fontSize: '12px' }}>
            <div>
              <span style={{ color: '#6b7280' }}>Belief: </span>
              <span style={{ color: '#cedfe7', fontFamily: 'monospace' }}>
                {((node.verity_extension.belief || 0) * 100).toFixed(1)}%
              </span>
            </div>
            <div>
              <span style={{ color: '#6b7280' }}>Validation: </span>
              <span style={{
                color: node.verity_extension.validation_tier === 'PASS' ? '#22c55e' :
                  node.verity_extension.validation_tier === 'CRITICAL' ? '#ef4444' : '#f59e0b',
              }}>
                {node.verity_extension.validation_tier}
              </span>
            </div>
          </div>

          {/* Mass function */}
          {node.verity_extension.mass_function && (
            <div style={{
              marginTop: '6px', padding: '4px 8px', backgroundColor: '#161b22',
              borderRadius: '4px', fontSize: '11px', fontFamily: 'monospace',
            }}>
              <span style={{ color: '#6b7280' }}>Support=</span>
              <span style={{ color: '#58a6ff' }}>{node.verity_extension.mass_function.m_h?.toFixed(3)}</span>
              <span style={{ color: '#6b7280' }}> Doubt=</span>
              <span style={{ color: '#f87171' }}>{node.verity_extension.mass_function.m_not_h?.toFixed(3)}</span>
              <span style={{ color: '#6b7280' }}> Uncertainty=</span>
              <span style={{ color: '#9ca3af' }}>{node.verity_extension.mass_function.m_theta?.toFixed(3)}</span>
            </div>
          )}

          {/* Input/Output refs */}
          <DataRefList label="Inputs" refs={node.input_refs} />
          <DataRefList label="Outputs" refs={node.output_refs} />

          {/* Extracted stats */}
          <ExtractedStatsDisplay stats={node.extracted_stats} />

          {/* Validation rules */}
          <ValidationRulesList rules={node.validation_rules} />

          {/* Parent OSDU IDs */}
          {node.parent_osdu_ids.length > 0 && (
            <div style={{ marginTop: '6px' }}>
              <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '2px' }}>
                Ancestry ({node.parent_osdu_ids.length} parent{node.parent_osdu_ids.length > 1 ? 's' : ''}):
              </div>
              {node.parent_osdu_ids.map((pid, i) => (
                <div key={i} style={{
                  fontSize: '10px', fontFamily: 'monospace', color: '#8b949e',
                  paddingLeft: '8px', lineHeight: '1.6',
                }}>
                  {pid}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

interface OSDUActivityTabProps {
  conversationId: string;
}

export const OSDUActivityTab: React.FC<OSDUActivityTabProps> = ({ conversationId }) => {
  const [data, setData] = useState<OSDUActivityData | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<CategoryFilter>('all');

  const fetchData = async () => {
    if (!conversationId) return;
    setIsLoading(true);
    setError(null);
    try {
      const resp = await fetch(`/api/chat/${conversationId}/osdu-activities`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const result = await resp.json();
      setData(result);
    } catch (e: any) {
      setError(e.message || 'Failed to fetch activities');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => { fetchData(); }, [conversationId]);

  if (isLoading) {
    return <div style={{ textAlign: 'center', padding: '40px', color: '#6b7280' }}>Loading activities...</div>;
  }

  if (error) {
    return <div style={{ padding: '12px', backgroundColor: '#ef444422', borderRadius: '8px', color: '#ef4444', fontSize: '13px' }}>{error}</div>;
  }

  if (!data || data.nodes.length === 0) {
    return (
      <div style={{ textAlign: 'center', padding: '40px', color: '#6b7280', fontSize: '13px' }}>
        {data?.sync_enabled === false ? (
          <><CloudOff size={24} style={{ marginBottom: '8px', opacity: 0.5 }} /><div>AWS EDI Activity Sync is disabled.</div></>
        ) : (
          <><Cloud size={24} style={{ marginBottom: '8px', opacity: 0.5 }} /><div>No activities yet.</div></>
        )}
      </div>
    );
  }

  // Apply filter
  const filteredNodes = data.nodes.filter(n => {
    if (filter === 'all') return true;
    if (filter === 'synced_only') return n.sync_status === 'synced';
    return n.category === filter;
  });

  const syncedCount = data.nodes.filter(n => n.sync_status === 'synced').length;
  const toolCount = data.nodes.filter(n => n.category === 'tool_evidence').length;
  const aiCount = data.nodes.filter(n => n.category === 'ai_validation').length;
  const scoreCount = data.nodes.filter(n => n.category === 'scoring').length;

  const filterButtons: { key: CategoryFilter; label: string; count: number }[] = [
    { key: 'all', label: 'All', count: data.nodes.length },
    { key: 'tool_evidence', label: 'Tools', count: toolCount },
    { key: 'ai_validation', label: 'AI', count: aiCount },
    { key: 'scoring', label: 'Scoring', count: scoreCount },
    { key: 'synced_only', label: 'Synced', count: syncedCount },
  ];

  return (
    <div>
      {/* Sync status header */}
      <div style={{
        backgroundColor: '#2c323a', borderRadius: '8px', padding: '12px 16px',
        marginBottom: '12px', border: '1px solid #3a4149',
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Cloud size={16} style={{ color: data.sync_enabled ? '#22c55e' : '#6b7280' }} />
          <span style={{ fontSize: '13px', color: '#cedfe7' }}>
            {data.sync_enabled ? 'Synced to AWS EDI' : 'Sync Disabled'}
          </span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <span style={{ fontSize: '12px', color: '#9ca3af' }}>
            {syncedCount}/{data.nodes.length} records
          </span>
          <button onClick={fetchData}
            style={{ padding: '4px', backgroundColor: 'transparent', border: 'none', color: '#9ca3af', cursor: 'pointer' }}
            title="Refresh">
            <RefreshCw size={14} />
          </button>
        </div>
      </div>

      {/* Filter bar */}
      <div style={{
        display: 'flex', gap: '4px', marginBottom: '12px', flexWrap: 'wrap',
      }}>
        <Filter size={14} style={{ color: '#6b7280', marginTop: '4px', marginRight: '4px' }} />
        {filterButtons.map(fb => (
          <button key={fb.key}
            onClick={() => setFilter(fb.key)}
            style={{
              padding: '3px 10px', borderRadius: '12px', border: 'none',
              fontSize: '11px', cursor: 'pointer', fontWeight: 500,
              backgroundColor: filter === fb.key ? '#3b82f6' : '#2c323a',
              color: filter === fb.key ? '#fff' : '#9ca3af',
            }}>
            {fb.label} ({fb.count})
          </button>
        ))}
      </div>

      {/* Record list */}
      {filteredNodes.map((node) => (
        <OSDURecordCard key={node.verity_id} node={node} />
      ))}

      {filteredNodes.length === 0 && (
        <div style={{ textAlign: 'center', padding: '20px', color: '#6b7280', fontSize: '12px' }}>
          No activities match this filter.
        </div>
      )}
    </div>
  );
};
