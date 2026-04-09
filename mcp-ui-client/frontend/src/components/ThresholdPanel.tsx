import React, { useState } from 'react';
import { ChevronDown, ChevronRight, RotateCcw } from 'lucide-react';
import type { ThresholdConfig } from '../types/chat';

/**
 * Threshold category metadata: labels, field descriptions, and SDD references.
 */
const CATEGORY_META: Record<string, {
  label: string;
  sddRef: string;
  fields: Record<string, { label: string; description: string; min?: number; max?: number; step?: number; unit?: string }>;
}> = {
  seismic_extraction: {
    label: 'Seismic Extraction',
    sddRef: 'SDD 5.2',
    fields: {
      dynamic_range_excellent_db: { label: 'Excellent Dynamic Range', description: 'dB threshold for excellent signal quality', min: 0, max: 100, step: 1, unit: 'dB' },
      dynamic_range_good_db: { label: 'Good Dynamic Range', description: 'dB threshold for good signal quality', min: 0, max: 100, step: 1, unit: 'dB' },
      dynamic_range_fair_db: { label: 'Fair Dynamic Range', description: 'dB threshold for marginal signal quality', min: 0, max: 100, step: 1, unit: 'dB' },
      belief_cap: { label: 'Support Cap', description: 'Maximum support from a single 2D extraction', min: 0, max: 1, step: 0.05 },
    },
  },
  amplitude_analysis: {
    label: 'Amplitude Analysis',
    sddRef: 'SDD 5.3',
    fields: {
      sigma_strong: { label: 'Strong Anomaly', description: 'Sigma threshold for high-confidence anomaly', min: 0, max: 10, step: 0.1, unit: 'sigma' },
      sigma_notable: { label: 'Notable Anomaly', description: 'Sigma threshold for moderate-confidence anomaly', min: 0, max: 10, step: 0.1, unit: 'sigma' },
      sigma_marginal: { label: 'Marginal Anomaly', description: 'Sigma threshold for low-confidence anomaly', min: 0, max: 10, step: 0.1, unit: 'sigma' },
    },
  },
  snr: {
    label: 'Signal-to-Noise Ratio',
    sddRef: 'SDD 5.6',
    fields: {
      excellent_db: { label: 'Excellent SNR', description: 'dB threshold for excellent SNR', min: 0, max: 60, step: 1, unit: 'dB' },
      good_db: { label: 'Good SNR', description: 'dB threshold for good SNR', min: 0, max: 60, step: 1, unit: 'dB' },
      marginal_db: { label: 'Marginal SNR', description: 'dB threshold for marginal SNR', min: 0, max: 60, step: 1, unit: 'dB' },
    },
  },
  lateral_continuity: {
    label: 'Lateral Continuity',
    sddRef: 'SDD 5.4',
    fields: {
      ratio_strong: { label: 'Strong Continuity Ratio', description: 'Minimum continuity ratio for strong evidence', min: 0, max: 1, step: 0.05 },
      correlation_strong: { label: 'Strong Correlation', description: 'Minimum amplitude correlation for strong evidence', min: 0, max: 1, step: 0.05 },
    },
  },
  coherence: {
    label: 'Coherence',
    sddRef: 'SDD 5.5',
    fields: {
      drop_strong: { label: 'Strong Drop', description: 'Coherence drop threshold for strong fault signature', min: 0, max: 1, step: 0.05 },
      trace_count_min: { label: 'Min Trace Count', description: 'Minimum traces for strong fault classification', min: 1, max: 50, step: 1 },
      drop_moderate: { label: 'Moderate Drop', description: 'Coherence drop threshold for moderate fault signature', min: 0, max: 1, step: 0.05 },
    },
  },
  well_log: {
    label: 'Well Log',
    sddRef: 'DD-1',
    fields: {
      null_ratio_acceptable: { label: 'Acceptable Null Ratio', description: 'Maximum fraction of null values acceptable', min: 0, max: 1, step: 0.01 },
      correlation_strong: { label: 'Strong Correlation', description: 'Minimum correlation for strong well tie', min: 0, max: 1, step: 0.05 },
      correlation_moderate: { label: 'Moderate Correlation', description: 'Minimum correlation for moderate well tie', min: 0, max: 1, step: 0.05 },
      confirming_curves_strong: { label: 'Strong Confirming Curves', description: 'Minimum number of confirming curves for strong evidence', min: 1, max: 10, step: 1 },
      confirming_curves_moderate: { label: 'Moderate Confirming Curves', description: 'Minimum number of confirming curves for moderate evidence', min: 1, max: 10, step: 1 },
    },
  },
  interpretation: {
    label: 'Interpretation',
    sddRef: 'SDD 5.7',
    fields: {
      base_cap: { label: 'Base Belief Cap', description: 'Maximum belief for LLM interpretation without tool-backed evidence', min: 0, max: 1, step: 0.05 },
      remediation_penalty: { label: 'Remediation Penalty', description: 'Multiplier applied when auto-remediation was needed (lower = harsher)', min: 0, max: 1, step: 0.05 },
    },
  },
  chain_decay: {
    label: 'Chain Decay',
    sddRef: 'Architecture 8',
    fields: {
      alpha: { label: 'Decay Factor', description: 'Per-hop belief decay (Bel_final = Bel * alpha^n)', min: 0.9, max: 1, step: 0.005 },
    },
  },
  independence: {
    label: 'Source Independence',
    sddRef: 'SDD 5.8',
    fields: {
      default_cross_discount: { label: 'Default Cross-Group Discount', description: 'Fallback discount for group pairs not explicitly listed', min: 0, max: 1, step: 0.05 },
    },
  },
};

const CATEGORY_ORDER = [
  'seismic_extraction', 'amplitude_analysis', 'snr', 'lateral_continuity',
  'coherence', 'well_log', 'interpretation', 'chain_decay', 'independence',
];

interface ThresholdPanelProps {
  thresholds: ThresholdConfig;
  defaults: ThresholdConfig;
  onChange: (category: string, field: string, value: number) => void;
  onResetCategory: (category: string) => void;
}

export function ThresholdPanel({ thresholds, defaults, onChange, onResetCategory }: ThresholdPanelProps) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const toggleCategory = (cat: string) => {
    setExpanded(prev => {
      const next = new Set(prev);
      if (next.has(cat)) next.delete(cat);
      else next.add(cat);
      return next;
    });
  };

  const isModified = (category: string, field: string): boolean => {
    const current = (thresholds as any)[category]?.[field];
    const def = (defaults as any)[category]?.[field];
    return current !== def;
  };

  const categoryHasChanges = (category: string): boolean => {
    const meta = CATEGORY_META[category];
    if (!meta) return false;
    return Object.keys(meta.fields).some(f => isModified(category, f));
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
      {CATEGORY_ORDER.map(cat => {
        const meta = CATEGORY_META[cat];
        if (!meta) return null;
        const isOpen = expanded.has(cat);
        const hasChanges = categoryHasChanges(cat);

        return (
          <div key={cat} style={{
            border: '1px solid rgba(255,255,255,0.1)',
            borderRadius: '8px',
            overflow: 'hidden',
          }}>
            {/* Category header */}
            <div
              onClick={() => toggleCategory(cat)}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '10px 14px',
                backgroundColor: isOpen ? '#3a4149' : '#2c323a',
                cursor: 'pointer',
                userSelect: 'none',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                {isOpen ? <ChevronDown size={16} color="#9ca3af" /> : <ChevronRight size={16} color="#9ca3af" />}
                <span style={{ color: '#cedfe7', fontSize: '14px', fontWeight: 500 }}>
                  {meta.label}
                </span>
                <span style={{ color: '#6b7280', fontSize: '11px' }}>{meta.sddRef}</span>
                {hasChanges && (
                  <span style={{
                    fontSize: '10px',
                    padding: '1px 6px',
                    borderRadius: '4px',
                    backgroundColor: 'rgba(59, 130, 246, 0.2)',
                    color: '#93c5fd',
                  }}>
                    modified
                  </span>
                )}
              </div>
              {hasChanges && (
                <button
                  onClick={(e) => { e.stopPropagation(); onResetCategory(cat); }}
                  style={{
                    background: 'none',
                    border: 'none',
                    cursor: 'pointer',
                    padding: '2px 6px',
                    color: '#9ca3af',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '4px',
                    fontSize: '11px',
                  }}
                  title="Reset to SDD defaults"
                >
                  <RotateCcw size={12} />
                  Reset
                </button>
              )}
            </div>

            {/* Category fields */}
            {isOpen && (
              <div style={{ padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
                {/* Standard numeric fields */}
                {Object.entries(meta.fields).map(([field, info]) => {
                  const current = (thresholds as any)[cat]?.[field] ?? (defaults as any)[cat]?.[field];
                  const def = (defaults as any)[cat]?.[field];
                  const modified = current !== def;

                  return (
                    <div key={field}>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '4px' }}>
                        <label style={{ color: '#9ca3af', fontSize: '13px' }}>
                          {info.label}
                          {info.unit && <span style={{ color: '#6b7280', fontSize: '11px', marginLeft: '4px' }}>({info.unit})</span>}
                        </label>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          {modified && (
                            <span style={{ color: '#6b7280', fontSize: '11px' }}>
                              default: {def}
                            </span>
                          )}
                          <input
                            type="number"
                            value={current}
                            min={info.min}
                            max={info.max}
                            step={info.step}
                            onChange={(e) => {
                              const val = parseFloat(e.target.value);
                              if (!isNaN(val)) onChange(cat, field, val);
                            }}
                            style={{
                              width: '80px',
                              padding: '6px 8px',
                              backgroundColor: '#3a4149',
                              border: `1px solid ${modified ? 'rgba(59, 130, 246, 0.5)' : 'rgba(255,255,255,0.2)'}`,
                              borderRadius: '4px',
                              color: modified ? '#93c5fd' : '#f4f4f4',
                              fontSize: '13px',
                              textAlign: 'right',
                              outline: 'none',
                            }}
                          />
                        </div>
                      </div>
                      <p style={{ color: '#6b7280', fontSize: '11px', margin: 0 }}>
                        {info.description}
                      </p>
                    </div>
                  );
                })}

                {/* Independence: within-group and cross-group discount tables */}
                {cat === 'independence' && (
                  <>
                    <div style={{ marginTop: '8px' }}>
                      <h4 style={{ color: '#9ca3af', fontSize: '12px', marginBottom: '8px', fontWeight: 500 }}>
                        Within-Group Discounts
                      </h4>
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: '6px', alignItems: 'center' }}>
                        {Object.entries((thresholds as any).independence?.within_group ?? (defaults as any).independence.within_group).map(([group, value]) => {
                          const def = (defaults as any).independence.within_group[group];
                          const modified = value !== def;
                          return (
                            <React.Fragment key={group}>
                              <span style={{ color: '#9ca3af', fontSize: '12px' }}>
                                {group.replace(/_/g, ' ')}
                                {modified && <span style={{ color: '#6b7280', fontSize: '10px', marginLeft: '4px' }}>(default: {def})</span>}
                              </span>
                              <input
                                type="number"
                                value={value as number}
                                min={0}
                                max={1}
                                step={0.05}
                                onChange={(e) => {
                                  const val = parseFloat(e.target.value);
                                  if (!isNaN(val)) {
                                    const updated = { ...(thresholds as any).independence.within_group, [group]: val };
                                    onChange('independence', 'within_group', updated as any);
                                  }
                                }}
                                style={{
                                  width: '70px',
                                  padding: '4px 6px',
                                  backgroundColor: '#3a4149',
                                  border: `1px solid ${modified ? 'rgba(59, 130, 246, 0.5)' : 'rgba(255,255,255,0.15)'}`,
                                  borderRadius: '4px',
                                  color: modified ? '#93c5fd' : '#f4f4f4',
                                  fontSize: '12px',
                                  textAlign: 'right',
                                  outline: 'none',
                                }}
                              />
                            </React.Fragment>
                          );
                        })}
                      </div>
                    </div>

                    <div style={{ marginTop: '8px' }}>
                      <h4 style={{ color: '#9ca3af', fontSize: '12px', marginBottom: '8px', fontWeight: 500 }}>
                        Cross-Group Discounts
                      </h4>
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: '6px', alignItems: 'center' }}>
                        {Object.entries((thresholds as any).independence?.cross_group ?? (defaults as any).independence.cross_group).map(([pair, value]) => {
                          const def = (defaults as any).independence.cross_group[pair];
                          const modified = value !== def;
                          return (
                            <React.Fragment key={pair}>
                              <span style={{ color: '#9ca3af', fontSize: '12px' }}>
                                {pair.replace(/\|/g, ' / ').replace(/_/g, ' ')}
                                {modified && <span style={{ color: '#6b7280', fontSize: '10px', marginLeft: '4px' }}>(default: {def})</span>}
                              </span>
                              <input
                                type="number"
                                value={value as number}
                                min={0}
                                max={1}
                                step={0.05}
                                onChange={(e) => {
                                  const val = parseFloat(e.target.value);
                                  if (!isNaN(val)) {
                                    const updated = { ...(thresholds as any).independence.cross_group, [pair]: val };
                                    onChange('independence', 'cross_group', updated as any);
                                  }
                                }}
                                style={{
                                  width: '70px',
                                  padding: '4px 6px',
                                  backgroundColor: '#3a4149',
                                  border: `1px solid ${modified ? 'rgba(59, 130, 246, 0.5)' : 'rgba(255,255,255,0.15)'}`,
                                  borderRadius: '4px',
                                  color: modified ? '#93c5fd' : '#f4f4f4',
                                  fontSize: '12px',
                                  textAlign: 'right',
                                  outline: 'none',
                                }}
                              />
                            </React.Fragment>
                          );
                        })}
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
