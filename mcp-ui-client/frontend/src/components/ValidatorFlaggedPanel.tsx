/**
 * ValidatorFlaggedPanel — renders "What the validator flagged" below an
 * assistant message. Each entry is a rule that evaluated the response text
 * and produced an outcome. We surface failed rules prominently and tuck
 * passing rules under a count.
 */

import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Shield } from 'lucide-react';
import { MessageValidation, ValidationRuleOutcome } from '../types/chat';

const TIER_STYLE: Record<string, { color: string; label: string; icon: React.ReactNode }> = {
  CRITICAL: { color: '#ef4444', label: 'Critical', icon: <AlertTriangle size={12} /> },
  WARNING: { color: '#f59e0b', label: 'Warning', icon: <AlertTriangle size={12} /> },
  PASS: { color: '#22c55e', label: 'Passed', icon: <CheckCircle2 size={12} /> },
};

interface ValidatorFlaggedPanelProps {
  validation: MessageValidation;
}

export const ValidatorFlaggedPanel: React.FC<ValidatorFlaggedPanelProps> = ({ validation }) => {
  const [expanded, setExpanded] = useState(true);
  const rules = validation.rules || [];
  const failed = rules.filter((r) => !r.passed);
  const passed = rules.filter((r) => r.passed);

  if (rules.length === 0) return null;

  const hasCritical = failed.some((r) => r.tier === 'CRITICAL');
  const accent = hasCritical ? '#ef4444' : failed.length > 0 ? '#f59e0b' : '#22c55e';

  return (
    <div style={{
      marginBottom: '10px',
      borderBottom: '1px solid rgba(255,255,255,0.08)',
      paddingBottom: '10px',
    }}>
      <div
        onClick={() => setExpanded(!expanded)}
        style={{
          display: 'flex', alignItems: 'center', gap: '6px',
          cursor: 'pointer', userSelect: 'none',
        }}
      >
        {expanded ? <ChevronDown size={12} style={{ color: '#9ca3af' }} /> : <ChevronRight size={12} style={{ color: '#9ca3af' }} />}
        <Shield size={12} style={{ color: accent }} />
        <span style={{ fontSize: '12px', fontWeight: 600, color: '#cedfe7' }}>
          What the validator flagged
        </span>
        <span style={{ fontSize: '11px', color: '#9ca3af' }}>
          {failed.length > 0
            ? `${failed.length} ${failed.length === 1 ? 'rule' : 'rules'} failed`
            : `${passed.length} / ${rules.length} rules passed`}
        </span>
        {typeof validation.belief === 'number' && (
          <span style={{
            marginLeft: 'auto', fontSize: '11px', color: '#9ca3af',
            fontFamily: 'monospace',
          }}>
            Evidence Support: {(validation.belief * 100).toFixed(0)}%
            {typeof validation.plausibility === 'number' && (
              <> &mdash; {(validation.plausibility * 100).toFixed(0)}%</>
            )}
          </span>
        )}
      </div>

      {expanded && (
        <div style={{ marginTop: '8px' }}>
          {failed.length > 0 ? (
            failed.map((rule) => <RuleCard key={rule.rule_id} rule={rule} />)
          ) : (
            <div style={{
              fontSize: '11px', color: '#22c55e',
              padding: '6px 10px', borderRadius: '4px',
              backgroundColor: '#22c55e18', border: '1px solid #22c55e33',
            }}>
              All rules passed. The interpretation stays within what the tool outputs support.
            </div>
          )}
          {passed.length > 0 && failed.length > 0 && (
            <div style={{ fontSize: '11px', color: '#6b7280', marginTop: '4px' }}>
              + {passed.length} other {passed.length === 1 ? 'rule' : 'rules'} passed
            </div>
          )}
          {(validation.remediation_count ?? 0) > 0 && (
            <div style={{
              marginTop: '6px', fontSize: '11px', color: '#a855f7',
              padding: '6px 10px', borderRadius: '4px',
              backgroundColor: '#a855f718', border: '1px solid #a855f733',
            }}>
              Auto-remediated ({validation.remediation_count}). Residual uncertainty applied.
            </div>
          )}
        </div>
      )}
    </div>
  );
};

function RuleCard({ rule }: { rule: ValidationRuleOutcome }) {
  const style = TIER_STYLE[rule.tier] || TIER_STYLE.WARNING;
  return (
    <div style={{
      marginBottom: '6px', padding: '8px 10px',
      backgroundColor: `${style.color}12`,
      border: `1px solid ${style.color}33`,
      borderRadius: '4px',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginBottom: '2px', flexWrap: 'wrap' }}>
        <span style={{ color: style.color, display: 'flex', alignItems: 'center' }}>
          {style.icon}
        </span>
        <span style={{
          fontSize: '10px', fontWeight: 600, color: style.color,
          textTransform: 'uppercase', letterSpacing: '0.5px',
        }}>
          {style.label}
        </span>
        <code style={{
          fontSize: '10px', color: '#9ca3af', fontFamily: 'monospace',
        }}>
          {rule.rule_id}
        </code>
        {rule.source && (
          <span style={{ fontSize: '10px', color: '#9ca3af', marginLeft: 'auto' }}>
            {rule.source_url ? (
              <a
                href={rule.source_url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => e.stopPropagation()}
                style={{ color: '#9ca3af', textDecoration: 'underline' }}
                title="Open source reference"
              >
                {rule.source}
              </a>
            ) : rule.source}
          </span>
        )}
      </div>
      <div style={{ fontSize: '12px', color: '#cedfe7', lineHeight: 1.4 }}>
        {rule.message}
      </div>
    </div>
  );
}
