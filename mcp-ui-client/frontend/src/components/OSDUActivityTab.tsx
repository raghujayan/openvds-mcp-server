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

import React, { useState, useEffect, useMemo, useCallback } from 'react';
import { RefreshCw, Copy, Check, Cloud, CloudOff, ChevronDown, ChevronRight, Filter, X, Database, ExternalLink, Search } from 'lucide-react';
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
  getNodesBounds,
  getViewportForBounds,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { toPng } from 'html-to-image';
import { OSDUActivityData, OSDUActivityNode } from '../types/chat';

// Plain-language names for evidence groups (mirrors verity/core/ui_mapping.py:71-78)
const EVIDENCE_GROUP_NAMES: Record<string, string> = {
  seismic_view: 'Seismic Data',
  seismic_attribute: 'Seismic Attributes',
  well_data: 'Well Data',
  well_tie: 'Well-Seismic Tie',
  interpretation: 'Interpretation',
  metadata: 'Metadata',
};

function evidenceGroupLabel(group: string | undefined): string {
  if (!group) return '';
  return EVIDENCE_GROUP_NAMES[group] || group.replace(/_/g, ' ');
}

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
  remediation: '#f43f5e',
  confidence_score: '#22c55e',
};

const SYNC_STATUS_STYLES: Record<string, { bg: string; color: string; label: string; tooltip: string }> = {
  synced: { bg: '#22c55e22', color: '#22c55e', label: 'Synced', tooltip: 'Successfully written to OSDU/ADME as an Activity record' },
  pending: { bg: '#f59e0b22', color: '#f59e0b', label: 'Pending', tooltip: 'Sync to OSDU/ADME is in progress or queued' },
  failed: { bg: '#ef444422', color: '#ef4444', label: 'Failed', tooltip: 'Sync to OSDU/ADME failed — check OSDU credentials and endpoint connectivity' },
  disabled: { bg: '#6b728022', color: '#6b7280', label: 'Disabled', tooltip: 'OSDU Activity Sync is turned off — enable it in Settings to write records to ADME' },
};

const CATEGORY_STYLES: Record<string, { bg: string; color: string; label: string }> = {
  operator: { bg: '#7dd3fc22', color: '#7dd3fc', label: 'Operator' },
  tool_evidence: { bg: '#22c55e18', color: '#22c55e', label: 'Tool Evidence' },
  ai_validation: { bg: '#a855f718', color: '#a855f7', label: 'AI Validation' },
  scoring: { bg: '#6b728018', color: '#9ca3af', label: 'Scoring' },
};

type CategoryFilter = 'all' | 'operator' | 'tool_evidence' | 'ai_validation' | 'scoring' | 'synced_only';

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
      <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '2px' }}>
        Validation &amp; Code-of-Practice Rules:
      </div>
      {rules.map((r, i) => (
        <div key={i} style={{ display: 'flex', alignItems: 'center', gap: '6px', paddingLeft: '8px', marginBottom: '1px' }}>
          <span style={{ color: r.passed ? '#22c55e' : r.tier === 'CRITICAL' ? '#ef4444' : '#f59e0b', fontSize: '11px' }}>
            {r.passed ? '\u2713' : '\u2717'}
          </span>
          {r.tier && (
            <span style={{
              fontSize: '9px', fontWeight: 700, letterSpacing: '0.3px',
              color: r.tier === 'CRITICAL' ? '#ef4444' : '#f59e0b',
              border: `1px solid ${r.tier === 'CRITICAL' ? '#ef4444' : '#f59e0b'}`,
              borderRadius: '3px', padding: '0 4px', textTransform: 'uppercase',
            }}>
              {r.tier}
            </span>
          )}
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

function RecordViewerModal({ recordId, onClose }: { recordId: string; onClose: () => void }) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const fetchRecord = async () => {
      setLoading(true);
      setError(null);
      try {
        const resp = await fetch('/api/tools/osdu/get-record', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ record_id: recordId }),
        });
        const json = await resp.json();
        if (json.error) {
          setError(json.error);
        } else {
          setData(json.record || json);
        }
      } catch (e: any) {
        setError(e.message || 'Failed to fetch record');
      } finally {
        setLoading(false);
      }
    };
    fetchRecord();
  }, [recordId]);

  return (
    <div
      style={{
        position: 'fixed', inset: 0, backgroundColor: 'rgba(0,0,0,0.6)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 9999,
      }}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-label="OSDU record viewer"
        style={{
          width: '720px', maxHeight: '80vh', backgroundColor: '#1e2530',
          borderRadius: '12px', border: '1px solid #3a4149', display: 'flex', flexDirection: 'column',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div style={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '12px 16px', borderBottom: '1px solid #30363d',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Database size={14} style={{ color: '#58a6ff' }} />
            <span style={{ fontSize: '13px', fontWeight: 600, color: '#cedfe7' }}>OSDU Record</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <CopyButton text={JSON.stringify(data, null, 2) || recordId} />
            <button
              onClick={onClose}
              aria-label="Close record viewer"
              title="Close"
              style={{
                padding: '4px', backgroundColor: 'transparent', border: 'none',
                color: '#6b7280', cursor: 'pointer',
              }}
            >
              <X size={16} />
            </button>
          </div>
        </div>
        {/* Record ID */}
        <div style={{ padding: '8px 16px', borderBottom: '1px solid #30363d' }}>
          <code style={{ fontSize: '11px', color: '#8b949e', fontFamily: 'monospace', wordBreak: 'break-all' }}>
            {recordId}
          </code>
        </div>
        {/* Body */}
        <div data-testid="osdu-record-body" style={{ flex: 1, overflow: 'auto', padding: '16px' }}>
          {loading && <div style={{ color: '#6b7280', fontSize: '13px' }}>Loading...</div>}
          {error && <div style={{ color: '#ef4444', fontSize: '13px' }}>{error}</div>}
          {data && (
            <pre style={{
              fontSize: '11px', fontFamily: 'monospace', color: '#cedfe7',
              whiteSpace: 'pre-wrap', wordBreak: 'break-word', margin: 0, lineHeight: 1.5,
            }}>
              {JSON.stringify(data, null, 2)}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
}

function ClickableRecordId({ recordId, fontSize = '11px', onOpen }: {
  recordId: string; fontSize?: string; onOpen?: () => void;
}) {
  const [showModal, setShowModal] = useState(false);
  const handleOpen = onOpen ?? (() => setShowModal(true));
  return (
    <>
      <code
        style={{
          fontSize, color: '#58a6ff', fontFamily: 'monospace', cursor: 'pointer',
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          textDecoration: 'underline', textDecorationColor: '#58a6ff44',
          flex: 1,
        }}
        onClick={(e) => { e.stopPropagation(); handleOpen(); }}
        title="Click to view OSDU record"
      >
        {recordId}
      </code>
      {!onOpen && showModal && <RecordViewerModal recordId={recordId} onClose={() => setShowModal(false)} />}
    </>
  );
}

function SummaryCard({ label, value, subtext, color }: {
  label: string; value: string | number; subtext?: string; color: string;
}) {
  return (
    <div style={{
      backgroundColor: '#2c323a', borderRadius: '8px', padding: '10px 12px',
      border: `1px solid ${color}33`, flex: 1, minWidth: '100px',
    }}>
      <div style={{ fontSize: '10px', color: '#9ca3af', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
        {label}
      </div>
      <div style={{ fontSize: '20px', fontWeight: 700, color, marginTop: '2px', fontFamily: 'monospace' }}>
        {value}
      </div>
      {subtext && (
        <div style={{ fontSize: '10px', color: '#6b7280', marginTop: '2px' }}>{subtext}</div>
      )}
    </div>
  );
}

function SyncProgressBar({
  syncEnabled, synced, pending, failed, total,
}: {
  syncEnabled: boolean; synced: number; pending: number; failed: number; total: number;
}) {
  if (!syncEnabled) {
    return (
      <div style={{
        padding: '10px 12px', marginBottom: '12px',
        backgroundColor: '#6b728018', borderRadius: '6px',
        fontSize: '12px', color: '#9ca3af', display: 'flex', alignItems: 'center', gap: '6px',
      }}>
        <CloudOff size={14} />
        <span>
          Activity sync is disabled &mdash; enable it in{' '}
          <span
            onClick={(e) => {
              e.stopPropagation();
              window.dispatchEvent(new CustomEvent('openSettings', { detail: { tab: 'activity_sync' } }));
            }}
            style={{
              color: '#58a6ff', textDecoration: 'underline',
              cursor: 'pointer', fontWeight: 500,
            }}
            title="Open Settings"
          >
            Settings
          </span>
          {' '}to write provenance records to AWS EDI.
        </span>
      </div>
    );
  }
  const denom = total || 1;
  const syncedPct = (synced / denom) * 100;
  const pendingPct = (pending / denom) * 100;
  const failedPct = (failed / denom) * 100;
  return (
    <div style={{ marginBottom: '12px' }}>
      <div style={{
        width: '100%', height: '8px', backgroundColor: '#1e2530',
        borderRadius: '4px', overflow: 'hidden', display: 'flex',
      }}>
        {syncedPct > 0 && <div style={{ width: `${syncedPct}%`, backgroundColor: '#22c55e' }} />}
        {pendingPct > 0 && <div style={{ width: `${pendingPct}%`, backgroundColor: '#f59e0b' }} />}
        {failedPct > 0 && <div style={{ width: `${failedPct}%`, backgroundColor: '#ef4444' }} />}
      </div>
      <div style={{ fontSize: '11px', color: '#9ca3af', marginTop: '4px' }}>
        {synced} of {total} synced to AWS EDI
        {pending > 0 && <span style={{ color: '#f59e0b' }}> &middot; {pending} pending</span>}
        {failed > 0 && <span style={{ color: '#ef4444' }}> &middot; {failed} failed</span>}
      </div>
    </div>
  );
}

function MassFunctionBar({ mass }: { mass: { m_h?: number; m_not_h?: number; m_theta?: number } }) {
  const mH = mass.m_h ?? 0;
  const mNotH = mass.m_not_h ?? 0;
  const mTheta = mass.m_theta ?? 0;
  const total = mH + mNotH + mTheta || 1;
  const hPct = (mH / total) * 100;
  const notHPct = (mNotH / total) * 100;
  const thetaPct = (mTheta / total) * 100;
  const tooltip = `m(H)=${mH.toFixed(3)}, m(\u00acH)=${mNotH.toFixed(3)}, m(\u0398)=${mTheta.toFixed(3)}`;

  return (
    <div style={{ marginTop: '6px' }} title={tooltip}>
      <div style={{
        width: '100%', height: '10px', backgroundColor: '#1e2530',
        borderRadius: '5px', overflow: 'hidden', display: 'flex',
      }}>
        {hPct > 0 && <div style={{ width: `${hPct}%`, backgroundColor: '#22c55e' }} />}
        {notHPct > 0 && <div style={{ width: `${notHPct}%`, backgroundColor: '#ef4444' }} />}
        {thetaPct > 0 && <div style={{ width: `${thetaPct}%`, backgroundColor: '#6b7280' }} />}
      </div>
      <div style={{ fontSize: '11px', color: '#9ca3af', marginTop: '3px' }}>
        <span style={{ color: '#22c55e' }}>{Math.round(hPct)}% confident</span>
        {' \u00b7 '}
        <span style={{ color: '#ef4444' }}>{Math.round(notHPct)}% against</span>
        {' \u00b7 '}
        <span style={{ color: '#9ca3af' }}>{Math.round(thetaPct)}% undetermined</span>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// OSDUSearchPanel — live OSDU Search queries from inside the app
// ---------------------------------------------------------------------------

interface OSDUSearchResult {
  id: string;
  name: string;
  createTime?: string;
  raw: Record<string, any>;
}

interface SearchPreset {
  key: string;
  label: string;
  description: string;
  buildQuery: (sessionId: string) => string;
}

const ACTIVITY_KIND = '*:*:work-product-component--Activity:*';

const SEARCH_PRESETS: SearchPreset[] = [
  {
    key: 'all',
    label: 'All VERITY records',
    description: 'Every Activity GeoAgent has written to this OSDU tenant.',
    buildQuery: () => 'data.Source:"GeoAgent/VERITY"',
  },
  {
    key: 'session',
    label: 'This session',
    description: 'Every Activity record from the current conversation.',
    buildQuery: (sid) => `data.Parameters.StringParameter:"${sid}"`,
  },
  {
    key: 'critical',
    label: 'Critical failures',
    description: 'Every record that hit a CRITICAL validation tier.',
    buildQuery: () => 'data.Parameters.StringParameter:"CRITICAL"',
  },
  {
    key: 'interpretations',
    label: 'Interpretations only',
    description: 'Every interpretation Activity across all sessions.',
    buildQuery: () => 'data.ActivityTemplateID:"*VERITY:interpretation*"',
  },
];

function OSDUSearchPanel({ sessionId }: { sessionId: string }) {
  const [expanded, setExpanded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<OSDUSearchResult[] | null>(null);
  const [totalCount, setTotalCount] = useState(0);
  const [activePreset, setActivePreset] = useState<string | null>(null);
  const [viewingRecordId, setViewingRecordId] = useState<string | null>(null);
  const [copiedPreset, setCopiedPreset] = useState<string | null>(null);

  const runPreset = async (preset: SearchPreset) => {
    setActivePreset(preset.key);
    setLoading(true);
    setError(null);
    try {
      const resp = await fetch('/api/tools/osdu/search-records', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          kind: ACTIVITY_KIND,
          query: preset.buildQuery(sessionId),
          limit: 50,
        }),
      });
      const body = await resp.json();
      if (body.error) throw new Error(body.error);
      const raw: any[] = body.results || [];
      setResults(raw.map((r) => ({
        id: r.id,
        name: r.data?.Name || r.id,
        createTime: r.createTime,
        raw: r,
      })));
      setTotalCount(body.totalCount ?? raw.length);
    } catch (e: any) {
      setError(e.message || 'Search failed');
      setResults(null);
    } finally {
      setLoading(false);
    }
  };

  const copyQuery = (preset: SearchPreset, e: React.MouseEvent) => {
    e.stopPropagation();
    navigator.clipboard.writeText(preset.buildQuery(sessionId));
    setCopiedPreset(preset.key);
    setTimeout(() => setCopiedPreset(null), 1500);
  };

  return (
    <div style={{
      marginBottom: '12px', backgroundColor: '#2c323a',
      borderRadius: '8px', border: '1px solid #3a4149',
    }}>
      {/* Header — click to expand */}
      <div
        onClick={() => setExpanded(!expanded)}
        style={{
          padding: '10px 12px', display: 'flex', alignItems: 'center',
          gap: '8px', cursor: 'pointer',
        }}
      >
        {expanded ? <ChevronDown size={12} style={{ color: '#6b7280' }} /> : <ChevronRight size={12} style={{ color: '#6b7280' }} />}
        <Search size={14} style={{ color: '#58a6ff' }} />
        <span style={{ fontSize: '13px', fontWeight: 600, color: '#cedfe7' }}>Search OSDU</span>
        <span style={{ fontSize: '11px', color: '#6b7280' }}>
          Run OSDU Search queries against the records VERITY wrote.
        </span>
      </div>

      {expanded && (
        <div style={{ padding: '0 12px 12px 12px' }}>
          {/* Preset buttons */}
          <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', marginBottom: '10px' }}>
            {SEARCH_PRESETS.map((preset) => {
              const isActive = activePreset === preset.key;
              return (
                <div
                  key={preset.key}
                  style={{
                    display: 'inline-flex', alignItems: 'stretch',
                    borderRadius: '4px', overflow: 'hidden',
                    border: `1px solid ${isActive ? '#58a6ff' : '#3a4149'}`,
                  }}
                >
                  <button
                    onClick={() => runPreset(preset)}
                    disabled={loading}
                    title={preset.description}
                    style={{
                      padding: '5px 10px', fontSize: '11px', fontWeight: 500,
                      backgroundColor: isActive ? '#58a6ff22' : '#1e2530',
                      color: isActive ? '#58a6ff' : '#cedfe7',
                      border: 'none', cursor: loading ? 'wait' : 'pointer',
                    }}
                  >
                    {preset.label}
                  </button>
                  <button
                    onClick={(e) => copyQuery(preset, e)}
                    title="Copy query to clipboard"
                    style={{
                      padding: '5px 6px', backgroundColor: '#161b22',
                      color: copiedPreset === preset.key ? '#22c55e' : '#6b7280',
                      border: 'none', borderLeft: '1px solid #3a4149',
                      cursor: 'pointer',
                    }}
                  >
                    {copiedPreset === preset.key ? <Check size={11} /> : <Copy size={11} />}
                  </button>
                </div>
              );
            })}
          </div>

          {/* Loading / error / results */}
          {loading && (
            <div style={{ fontSize: '12px', color: '#9ca3af', padding: '8px 0' }}>
              Querying OSDU Search...
            </div>
          )}
          {error && (
            <div style={{ padding: '8px', backgroundColor: '#ef444422', borderRadius: '4px', color: '#ef4444', fontSize: '12px' }}>
              {error}
            </div>
          )}
          {results && !loading && !error && (
            <div>
              <div style={{ fontSize: '11px', color: '#9ca3af', marginBottom: '6px' }}>
                {results.length === 0
                  ? 'No matching records. OSDU Search indexes asynchronously; try again in a few seconds if you just ran the session.'
                  : `${results.length}${totalCount > results.length ? ` of ${totalCount}` : ''} record${results.length === 1 ? '' : 's'}`}
              </div>
              {results.map((r) => (
                <div
                  key={r.id}
                  style={{
                    display: 'flex', alignItems: 'center', gap: '8px',
                    padding: '6px 8px', marginBottom: '4px',
                    backgroundColor: '#1e2530', borderRadius: '4px',
                    fontSize: '11px',
                  }}
                >
                  <code style={{
                    flex: 1, color: '#58a6ff', fontFamily: 'monospace',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                  }}>
                    {r.id}
                  </code>
                  <span style={{ color: '#cedfe7', flexShrink: 0 }}>{r.name}</span>
                  {r.createTime && (
                    <span style={{ color: '#6b7280', fontSize: '10px', flexShrink: 0 }}>
                      {new Date(r.createTime).toLocaleString()}
                    </span>
                  )}
                  <button
                    onClick={() => setViewingRecordId(r.id)}
                    title="View full record JSON"
                    style={{
                      padding: '2px 6px', fontSize: '10px',
                      backgroundColor: '#58a6ff22', color: '#58a6ff',
                      border: '1px solid #58a6ff55', borderRadius: '3px',
                      cursor: 'pointer',
                    }}
                  >
                    View
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
      {viewingRecordId && (
        <RecordViewerModal
          recordId={viewingRecordId}
          onClose={() => setViewingRecordId(null)}
        />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// DAG helpers — build edges from parent_osdu_ids and lay out as a top-down graph.
// Mirrors the BFS-layering logic in LineagePanel's VERITY tab; duplicated here
// so the two tabs evolve independently.
// ---------------------------------------------------------------------------

function buildOSDUEdges(
  nodes: OSDUActivityNode[],
): {
  edges: { parent_id: string; child_id: string }[];
  externalParents: Map<string, string[]>;
} {
  const osduToVerity = new Map<string, string>();
  for (const n of nodes) {
    if (n.osdu_record_id) osduToVerity.set(n.osdu_record_id, n.verity_id);
  }
  const verityIds = new Set(nodes.map((n) => n.verity_id));
  const edges: { parent_id: string; child_id: string }[] = [];
  const externalParents = new Map<string, string[]>();
  for (const n of nodes) {
    for (const pid of n.parent_osdu_ids || []) {
      const verityParent = osduToVerity.get(pid);
      if (verityParent && verityIds.has(verityParent)) {
        edges.push({ parent_id: verityParent, child_id: n.verity_id });
      } else {
        const arr = externalParents.get(n.verity_id) || [];
        arr.push(pid);
        externalParents.set(n.verity_id, arr);
      }
    }
  }
  return { edges, externalParents };
}

function layoutOSDUDAG(
  nodes: OSDUActivityNode[],
  edges: { parent_id: string; child_id: string }[],
  selectedVerityId: string | null,
  externalParents: Map<string, string[]>,
): { flowNodes: Node[]; flowEdges: Edge[] } {
  const childrenOf: Record<string, string[]> = {};
  const parentCount: Record<string, number> = {};

  for (const n of nodes) {
    childrenOf[n.verity_id] = [];
    parentCount[n.verity_id] = 0;
  }
  for (const e of edges) {
    if (childrenOf[e.parent_id]) childrenOf[e.parent_id].push(e.child_id);
    if (e.child_id in parentCount) parentCount[e.child_id]++;
  }

  const layers: Record<string, number> = {};
  const queue: string[] = [];
  for (const n of nodes) {
    if (parentCount[n.verity_id] === 0) {
      layers[n.verity_id] = 0;
      queue.push(n.verity_id);
    }
  }
  while (queue.length > 0) {
    const current = queue.shift()!;
    for (const child of childrenOf[current] || []) {
      const newLayer = (layers[current] || 0) + 1;
      if (newLayer > (layers[child] || 0)) layers[child] = newLayer;
      parentCount[child]--;
      if (parentCount[child] <= 0) queue.push(child);
    }
  }

  const layerGroups: Record<number, OSDUActivityNode[]> = {};
  for (const n of nodes) {
    const layer = layers[n.verity_id] || 0;
    if (!layerGroups[layer]) layerGroups[layer] = [];
    layerGroups[layer].push(n);
  }

  const NODE_WIDTH = 230;
  const NODE_HEIGHT = 84;
  const H_GAP = 36;
  const V_GAP = 96;

  const flowNodes: Node[] = [];
  const maxLayer = Math.max(...Object.keys(layerGroups).map(Number), 0);
  for (let layer = 0; layer <= maxLayer; layer++) {
    const group = layerGroups[layer] || [];
    const totalWidth = group.length * NODE_WIDTH + Math.max(group.length - 1, 0) * H_GAP;
    const startX = -totalWidth / 2;
    group.forEach((node, idx) => {
      flowNodes.push({
        id: node.verity_id,
        type: 'osduDagNode',
        position: {
          x: startX + idx * (NODE_WIDTH + H_GAP),
          y: layer * (NODE_HEIGHT + V_GAP),
        },
        data: {
          node,
          isSelected: selectedVerityId === node.verity_id,
          externalParentCount: externalParents.get(node.verity_id)?.length || 0,
        },
      });
    });
  }

  const flowEdges: Edge[] = edges.map((e, i) => ({
    id: `osdu-edge-${i}`,
    source: e.parent_id,
    target: e.child_id,
    style: { stroke: '#4a5568', strokeWidth: 2 },
    animated: false,
  }));

  return { flowNodes, flowEdges };
}

function OSDUFlowNode({ data }: { data: any }) {
  const node: OSDUActivityNode = data.node;
  const isSelected: boolean = data.isSelected;
  const externalParentCount: number = data.externalParentCount || 0;
  const color = TEMPLATE_COLORS[node.template_id] || '#6b7280';
  const status = SYNC_STATUS_STYLES[node.sync_status] || SYNC_STATUS_STYLES.disabled;
  const catStyle = CATEGORY_STYLES[node.category || 'tool_evidence'] || CATEGORY_STYLES.tool_evidence;

  return (
    <div
      style={{
        backgroundColor: isSelected ? '#3a4550' : '#2c323a',
        border: `2px solid ${isSelected ? color : '#3a4149'}`,
        borderRadius: '8px',
        padding: '6px 10px',
        width: '230px',
      }}
    >
      <Handle type="target" position={Position.Top} style={{ background: '#6b7280' }} />
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: '6px' }}>
        <div
          style={{
            width: '8px', height: '8px', borderRadius: '50%',
            backgroundColor: color, flexShrink: 0, marginTop: '5px',
          }}
        />
        <div
          style={{
            fontSize: '12px', fontWeight: 600, color: '#cedfe7',
            whiteSpace: 'normal', wordBreak: 'break-word',
            lineHeight: 1.3, flex: 1,
          }}
        >
          {node.name}
        </div>
      </div>
      <div style={{ display: 'flex', gap: '4px', marginTop: '5px', alignItems: 'center', flexWrap: 'wrap' }}>
        <span
          style={{
            fontSize: '9px', padding: '1px 5px', borderRadius: '3px',
            backgroundColor: catStyle.bg, color: catStyle.color, fontWeight: 600,
          }}
        >
          {catStyle.label}
        </span>
        <span
          title={status.tooltip}
          style={{
            fontSize: '9px', padding: '1px 5px', borderRadius: '3px',
            backgroundColor: status.bg, color: status.color, fontWeight: 600,
          }}
        >
          {status.label}
        </span>
        {externalParentCount > 0 && (
          <span
            title={`${externalParentCount} ancestor record(s) outside this view`}
            style={{
              fontSize: '9px', padding: '1px 5px', borderRadius: '3px',
              backgroundColor: '#6b728022', color: '#9ca3af', fontWeight: 500,
            }}
          >
            +{externalParentCount} ext
          </span>
        )}
      </div>
      <Handle type="source" position={Position.Bottom} style={{ background: '#6b7280' }} />
    </div>
  );
}

const osduNodeTypes = { osduDagNode: OSDUFlowNode };

function OSDURecordCard({ node, conversationId, onRefresh, forceExpanded = false }: {
  node: OSDUActivityNode; conversationId: string; onRefresh: () => void;
  forceExpanded?: boolean;
}) {
  const [internalExpanded, setInternalExpanded] = useState(false);
  const expanded = forceExpanded || internalExpanded;
  const setExpanded = (v: boolean) => {
    if (!forceExpanded) setInternalExpanded(v);
  };
  const [retrying, setRetrying] = useState(false);
  const [viewingRecordId, setViewingRecordId] = useState<string | null>(null);
  const color = TEMPLATE_COLORS[node.template_id] || '#6b7280';
  const status = SYNC_STATUS_STYLES[node.sync_status] || SYNC_STATUS_STYLES.disabled;
  const catStyle = CATEGORY_STYLES[node.category || 'tool_evidence'] || CATEGORY_STYLES.tool_evidence;

  const handleRetry = async (e: React.MouseEvent) => {
    e.stopPropagation();
    if (retrying) return;
    setRetrying(true);
    try {
      await fetch(
        `/api/chat/${conversationId}/osdu-activities/${node.verity_id}/retry`,
        { method: 'POST' },
      );
      onRefresh();
    } catch (_) {
      // onRefresh will show updated status regardless
    } finally {
      setRetrying(false);
    }
  };

  return (
    <div
      style={{
        backgroundColor: '#2c323a', borderRadius: '8px', padding: '12px',
        border: `1px solid ${expanded ? color + '44' : '#3a4149'}`,
        marginBottom: '8px',
        cursor: forceExpanded ? 'default' : 'pointer',
        transition: 'border-color 0.2s',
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
        <span
          title={status.tooltip}
          style={{
            fontSize: '10px', padding: '2px 8px', borderRadius: '4px',
            backgroundColor: status.bg, color: status.color, fontWeight: 600,
            flexShrink: 0, cursor: 'help',
          }}
        >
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

      {/* Sync error — surfaced immediately for failed records */}
      {node.sync_status === 'failed' && (
        <div style={{
          marginTop: '6px', paddingLeft: '28px',
          display: 'flex', alignItems: 'flex-start', gap: '8px',
        }}>
          {node.sync_error && (
            <div style={{
              flex: 1, fontSize: '11px', color: '#ef4444',
              fontFamily: 'monospace', wordBreak: 'break-word',
            }}>
              Error: {node.sync_error}
            </div>
          )}
          <button
            onClick={handleRetry}
            disabled={retrying}
            style={{
              display: 'inline-flex', alignItems: 'center', gap: '4px',
              padding: '2px 8px', fontSize: '11px', fontWeight: 500,
              backgroundColor: retrying ? '#2c323a' : '#ef444422',
              color: retrying ? '#6b7280' : '#ef4444',
              border: `1px solid ${retrying ? '#3a4149' : '#ef444455'}`,
              borderRadius: '4px', cursor: retrying ? 'wait' : 'pointer',
              flexShrink: 0,
            }}
          >
            <RefreshCw size={10} style={retrying ? { animation: 'spin 1s linear infinite' } : {}} />
            {retrying ? 'Retrying' : 'Retry'}
          </button>
        </div>
      )}

      {/* OSDU Record ID — clickable to view record JSON */}
      {node.osdu_record_id && (
        <div style={{ marginTop: '6px', paddingLeft: '28px', display: 'flex', alignItems: 'center', gap: '6px' }}>
          <ClickableRecordId
            recordId={node.osdu_record_id}
            onOpen={() => setViewingRecordId(node.osdu_record_id)}
          />
          <CopyButton text={node.osdu_record_id} />
          {node.sync_status === 'synced' && (
            <button
              onClick={(e) => { e.stopPropagation(); setViewingRecordId(node.osdu_record_id); }}
              title="Fetch this Activity record from OSDU via the authenticated backend proxy"
              style={{
                display: 'inline-flex', alignItems: 'center', gap: '3px',
                fontSize: '10px', color: '#58a6ff', border: '1px solid #58a6ff55',
                padding: '2px 6px', borderRadius: '3px', backgroundColor: '#58a6ff18',
                cursor: 'pointer',
              }}
            >
              <ExternalLink size={10} />
              View in OSDU
            </button>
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
                <span style={{ color }}>{evidenceGroupLabel(node.evidence_group)}</span>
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

          {/* Mass function — three-segment percentage bar */}
          {node.verity_extension.mass_function && (
            <MassFunctionBar mass={node.verity_extension.mass_function} />
          )}

          {/* Input/Output refs */}
          <DataRefList label="Inputs" refs={node.input_refs} />
          <DataRefList label="Outputs" refs={node.output_refs} />

          {/* Extracted stats */}
          <ExtractedStatsDisplay stats={node.extracted_stats} />

          {/* Validation rules */}
          <ValidationRulesList rules={node.validation_rules} />

          {/* Parent OSDU IDs — clickable */}
          {node.parent_osdu_ids.length > 0 && (
            <div style={{ marginTop: '6px' }}>
              <div style={{ fontSize: '11px', color: '#6b7280', marginBottom: '2px' }}>
                Ancestry ({node.parent_osdu_ids.length} parent{node.parent_osdu_ids.length > 1 ? 's' : ''}):
              </div>
              {node.parent_osdu_ids.map((pid, i) => (
                <div key={i} style={{ paddingLeft: '8px', lineHeight: '1.6' }}>
                  <ClickableRecordId recordId={pid} fontSize="10px" />
                </div>
              ))}
            </div>
          )}
        </div>
      )}
      {viewingRecordId && (
        <RecordViewerModal
          recordId={viewingRecordId}
          onClose={() => setViewingRecordId(null)}
        />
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
  const [syncingAll, setSyncingAll] = useState(false);
  const [viewMode, setViewMode] = useState<'graph' | 'list'>('graph');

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

  const handleSyncAll = async () => {
    if (syncingAll) return;
    setSyncingAll(true);
    try {
      await fetch(
        `/api/chat/${conversationId}/osdu-activities/sync-all`,
        { method: 'POST' },
      );
      await fetchData();
    } finally {
      setSyncingAll(false);
    }
  };

  // ---- DAG view state (hooks must live before any early return) -----------
  const filteredNodes = useMemo<OSDUActivityNode[]>(
    () => (data ? data.nodes.filter((n) => {
      if (filter === 'all') return true;
      if (filter === 'synced_only') return n.sync_status === 'synced';
      return n.category === filter;
    }) : []),
    [data, filter],
  );

  const { edges: dagEdges, externalParents } = useMemo(
    () => buildOSDUEdges(filteredNodes),
    [filteredNodes],
  );

  const [selectedVerityId, setSelectedVerityId] = useState<string | null>(null);

  useEffect(() => {
    if (filteredNodes.length === 0) {
      setSelectedVerityId(null);
      return;
    }
    const visible = filteredNodes.some((n) => n.verity_id === selectedVerityId);
    if (!visible) {
      setSelectedVerityId(filteredNodes[filteredNodes.length - 1].verity_id);
    }
  }, [filteredNodes, selectedVerityId]);

  const { flowNodes: initialFlowNodes, flowEdges: initialFlowEdges } = useMemo(
    () => layoutOSDUDAG(filteredNodes, dagEdges, selectedVerityId, externalParents),
    [filteredNodes, dagEdges, selectedVerityId, externalParents],
  );

  const [rfNodes, setRfNodes, onNodesChange] = useNodesState(initialFlowNodes);
  const [rfEdges, setRfEdges, onEdgesChange] = useEdgesState(initialFlowEdges);

  useEffect(() => {
    setRfNodes(initialFlowNodes);
    setRfEdges(initialFlowEdges);
  }, [initialFlowNodes, initialFlowEdges, setRfNodes, setRfEdges]);

  const onNodeClick = useCallback((_: any, node: Node) => {
    setSelectedVerityId(node.id);
  }, []);

  // ---- Right-click "Export as PNG" ----------------------------------------
  const [contextMenu, setContextMenu] = useState<{ x: number; y: number } | null>(null);

  useEffect(() => {
    if (!contextMenu) return;
    const close = () => setContextMenu(null);
    window.addEventListener('click', close);
    window.addEventListener('scroll', close, true);
    return () => {
      window.removeEventListener('click', close);
      window.removeEventListener('scroll', close, true);
    };
  }, [contextMenu]);

  const handleGraphContextMenu = (e: React.MouseEvent) => {
    if (rfNodes.length === 0) return;
    e.preventDefault();
    setContextMenu({ x: e.clientX, y: e.clientY });
  };

  const exportGraphAsPNG = async () => {
    setContextMenu(null);
    const viewport = document.querySelector(
      '.osdu-flow-root .react-flow__viewport',
    ) as HTMLElement | null;
    if (!viewport || rfNodes.length === 0) return;

    // Render at 2560x1600 logical pixels then apply pixelRatio=2 for ~5K effective resolution
    const imageWidth = 2560;
    const imageHeight = 1600;
    const bounds = getNodesBounds(rfNodes);
    const vp = getViewportForBounds(bounds, imageWidth, imageHeight, 0.3, 2, 0.15);

    try {
      const dataUrl = await toPng(viewport, {
        backgroundColor: '#161b22',
        width: imageWidth,
        height: imageHeight,
        pixelRatio: 2,
        style: {
          width: `${imageWidth}px`,
          height: `${imageHeight}px`,
          transform: `translate(${vp.x}px, ${vp.y}px) scale(${vp.zoom})`,
        },
      });
      const a = document.createElement('a');
      const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
      a.download = `osdu-lineage-${stamp}.png`;
      a.href = dataUrl;
      a.click();
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error('PNG export failed', err);
    }
  };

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
          <>
            <CloudOff size={24} style={{ marginBottom: '8px', opacity: 0.5 }} />
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', justifyContent: 'center' }}>
              <img src="/edi-logo.png" alt="AWS EDI" style={{ height: '20px' }} />
              <span>Activity Sync is disabled.</span>
            </div>
          </>
        ) : (
          <><Cloud size={24} style={{ marginBottom: '8px', opacity: 0.5 }} /><div>No activities yet.</div></>
        )}
      </div>
    );
  }

  // filteredNodes is already computed via useMemo above.
  const syncedCount = data.nodes.filter(n => n.sync_status === 'synced').length;
  const pendingCount = data.nodes.filter(n => n.sync_status === 'pending').length;
  const failedCount = data.nodes.filter(n => n.sync_status === 'failed').length;
  const operatorCount = data.nodes.filter(n => n.category === 'operator').length;
  const toolCount = data.nodes.filter(n => n.category === 'tool_evidence').length;
  const aiCount = data.nodes.filter(n => n.category === 'ai_validation').length;
  const scoreCount = data.nodes.filter(n => n.category === 'scoring').length;

  const filterButtons: { key: CategoryFilter; label: string; count: number }[] = [
    { key: 'all', label: 'All', count: data.nodes.length },
    { key: 'operator', label: 'Operator', count: operatorCount },
    { key: 'tool_evidence', label: 'Tools', count: toolCount },
    { key: 'ai_validation', label: 'AI', count: aiCount },
    { key: 'scoring', label: 'Scoring', count: scoreCount },
    { key: 'synced_only', label: 'Synced', count: syncedCount },
  ];

  return (
    <div>
      {/* Summary stats */}
      <div style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        marginBottom: '4px',
      }}>
        <div style={{ fontSize: '12px', color: '#9ca3af', display: 'flex', alignItems: 'center', gap: '6px' }}>
          <Cloud size={14} style={{ color: data.sync_enabled ? '#22c55e' : '#6b7280' }} />
          {data.sync_enabled ? (
            <>
              <img
                src="/edi-logo.png"
                alt="AWS EDI"
                title="AWS Energy Data Insights"
                style={{ height: '20px', verticalAlign: 'middle' }}
              />
              <span>Activity Sync</span>
            </>
          ) : (
            'Sync disabled'
          )}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          {/* View mode toggle: Graph vs List */}
          <div
            style={{
              display: 'inline-flex', borderRadius: '4px', overflow: 'hidden',
              border: '1px solid #3a4149',
            }}
          >
            {(['graph', 'list'] as const).map((mode) => (
              <button
                key={mode}
                onClick={() => setViewMode(mode)}
                title={mode === 'graph' ? 'Show parent-child flow' : 'Show records as a chronological list (oldest first)'}
                style={{
                  padding: '4px 10px', fontSize: '11px', fontWeight: 500,
                  backgroundColor: viewMode === mode ? '#58a6ff22' : '#1e2530',
                  color: viewMode === mode ? '#58a6ff' : '#9ca3af',
                  border: 'none', cursor: 'pointer',
                }}
              >
                {mode === 'graph' ? 'Graph' : 'List'}
              </button>
            ))}
          </div>
          {data.sync_enabled && (pendingCount > 0 || failedCount > 0) && (
            <button
              onClick={handleSyncAll}
              disabled={syncingAll}
              title="Retry sync for every un-synced record"
              style={{
                display: 'inline-flex', alignItems: 'center', gap: '4px',
                padding: '4px 10px', fontSize: '11px', fontWeight: 500,
                backgroundColor: syncingAll ? '#2c323a' : '#58a6ff22',
                color: syncingAll ? '#6b7280' : '#58a6ff',
                border: `1px solid ${syncingAll ? '#3a4149' : '#58a6ff55'}`,
                borderRadius: '4px', cursor: syncingAll ? 'wait' : 'pointer',
              }}
            >
              <RefreshCw size={11} style={syncingAll ? { animation: 'spin 1s linear infinite' } : {}} />
              {syncingAll ? 'Syncing' : 'Sync All'}
            </button>
          )}
          <button onClick={fetchData}
            style={{ padding: '4px', backgroundColor: 'transparent', border: 'none', color: '#9ca3af', cursor: 'pointer' }}
            title="Refresh">
            <RefreshCw size={14} />
          </button>
        </div>
      </div>

      {/* Session ID chip — copyable, so user can paste into OSDU Search / Postman */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: '6px',
        marginBottom: '10px', fontSize: '11px', color: '#6b7280',
      }}>
        <span>Session ID:</span>
        <code style={{
          color: '#58a6ff', fontFamily: 'monospace',
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          maxWidth: '400px',
        }}>
          {conversationId}
        </code>
        <CopyButton text={conversationId} />
      </div>

      <div style={{ display: 'flex', gap: '8px', marginBottom: '12px', flexWrap: 'wrap' }}>
        <SummaryCard
          label="Records"
          value={data.nodes.length}
          color="#58a6ff"
          subtext="activity records"
        />
        <SummaryCard
          label="Synced"
          value={syncedCount}
          color="#22c55e"
          subtext="written to AWS EDI"
        />
        {failedCount > 0 && (
          <SummaryCard
            label="Failed"
            value={failedCount}
            color="#ef4444"
            subtext="sync errors"
          />
        )}
        <SummaryCard
          label="Evidence"
          value={toolCount}
          color="#a855f7"
          subtext={`${aiCount} AI, ${scoreCount} scoring`}
        />
      </div>

      {/* Sync progress */}
      <SyncProgressBar
        syncEnabled={data.sync_enabled}
        synced={syncedCount}
        pending={pendingCount}
        failed={failedCount}
        total={data.nodes.length}
      />

      {/* Live OSDU Search */}
      {data.sync_enabled && (
        <OSDUSearchPanel sessionId={conversationId} />
      )}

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

      {/* Record view — Graph (parent→child flow) or List (chronological) */}
      {filteredNodes.length > 0 ? (
        viewMode === 'graph' ? (
          <>
            <div
              className="osdu-flow-root"
              onContextMenu={handleGraphContextMenu}
              style={{
                height: `${Math.min(Math.max(filteredNodes.length * 80, 240), 460)}px`,
                backgroundColor: '#161b22', borderRadius: '8px',
                border: '1px solid #30363d', marginBottom: '12px',
                overflow: 'hidden',
              }}
            >
              <ReactFlow
                nodes={rfNodes}
                edges={rfEdges}
                onNodesChange={onNodesChange}
                onEdgesChange={onEdgesChange}
                onNodeClick={onNodeClick}
                nodeTypes={osduNodeTypes}
                fitView
                fitViewOptions={{ padding: 0.3 }}
                proOptions={{ hideAttribution: true }}
                minZoom={0.3}
                maxZoom={2}
                style={{ background: '#161b22' }}
              >
                <Controls showInteractive={false} style={{ bottom: 8, left: 8 }} />
                <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="#30363d" />
              </ReactFlow>
            </div>

            {/* Detail pane — full content of the selected record */}
            {(() => {
              const selectedNode = filteredNodes.find((n) => n.verity_id === selectedVerityId);
              if (!selectedNode) return null;
              return (
                <OSDURecordCard
                  node={selectedNode}
                  conversationId={conversationId}
                  onRefresh={fetchData}
                  forceExpanded
                />
              );
            })()}
          </>
        ) : (
          // Chronological list — oldest first. Nodes without a timestamp sink
          // to the bottom so the top of the list always reflects known order.
          [...filteredNodes]
            .sort((a, b) => {
              const ta = a.timestamp ? Date.parse(a.timestamp) : Number.POSITIVE_INFINITY;
              const tb = b.timestamp ? Date.parse(b.timestamp) : Number.POSITIVE_INFINITY;
              return ta - tb;
            })
            .map((node) => (
              <OSDURecordCard
                key={node.verity_id}
                node={node}
                conversationId={conversationId}
                onRefresh={fetchData}
              />
            ))
        )
      ) : (
        <div style={{ textAlign: 'center', padding: '20px', color: '#6b7280', fontSize: '12px' }}>
          No activities match this filter.
        </div>
      )}

      {/* Right-click context menu on the graph */}
      {contextMenu && (
        <div
          onClick={(e) => e.stopPropagation()}
          style={{
            position: 'fixed',
            top: contextMenu.y,
            left: contextMenu.x,
            backgroundColor: '#2c323a',
            border: '1px solid #3a4149',
            borderRadius: '6px',
            padding: '4px 0',
            zIndex: 9999,
            boxShadow: '0 6px 16px rgba(0,0,0,0.5)',
            minWidth: '210px',
          }}
        >
          <button
            onClick={exportGraphAsPNG}
            style={{
              display: 'block', width: '100%', textAlign: 'left',
              padding: '8px 14px', fontSize: '12px',
              color: '#cedfe7', backgroundColor: 'transparent',
              border: 'none', cursor: 'pointer',
            }}
            onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = '#3a4550')}
            onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = 'transparent')}
          >
            Export graph as PNG (high-res)
          </button>
        </div>
      )}
    </div>
  );
};
