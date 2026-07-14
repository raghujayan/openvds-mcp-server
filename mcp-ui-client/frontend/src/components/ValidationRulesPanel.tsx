/**
 * ValidationRulesPanel — enable/disable VERITY validation rules.
 *
 * Grouped by category. Category-level checkbox is tri-state (empty / partial /
 * full) and toggles all rules in that group. Individual toggles persist
 * immediately via PUT /api/settings/validation-rules — changes take effect on
 * the next Claude response (no restart needed).
 */

import React, { useEffect, useMemo, useState } from 'react';
import { RefreshCw, ChevronDown, ChevronRight, ExternalLink } from 'lucide-react';

interface Rule {
  rule_id: string;
  name: string;
  category: string;
  tier: string;
  trigger_condition: string;
  source: string;
  source_url: string | null;
  default_enabled: boolean;
  enabled: boolean;
}

const TIER_COLOR: Record<string, string> = {
  CRITICAL: '#ef4444',
  WARNING: '#f59e0b',
};

export const ValidationRulesPanel: React.FC = () => {
  const [rules, setRules] = useState<Rule[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  const fetchRules = async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await fetch('/api/settings/validation-rules');
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const body = await resp.json();
      setRules(body.rules || []);
    } catch (e: any) {
      setError(e.message || 'Failed to load rules');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { fetchRules(); }, []);

  const grouped = useMemo(() => {
    const g: Record<string, Rule[]> = {};
    rules.forEach((r) => {
      if (!g[r.category]) g[r.category] = [];
      g[r.category].push(r);
    });
    // Sort rules within each category by rule_id for stable display
    Object.values(g).forEach((arr) => arr.sort((a, b) => a.rule_id.localeCompare(b.rule_id)));
    return g;
  }, [rules]);

  const enabledCount = rules.filter((r) => r.enabled).length;
  const totalCount = rules.length;

  const sendUpdate = async (updates: Record<string, boolean>) => {
    setSaving(true);
    try {
      await fetch('/api/settings/validation-rules', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updates),
      });
      await fetchRules();
    } finally {
      setSaving(false);
    }
  };

  const toggleRule = (ruleId: string, enabled: boolean) => {
    sendUpdate({ [ruleId]: enabled });
  };

  const toggleCategory = (category: string, enable: boolean) => {
    const updates: Record<string, boolean> = {};
    grouped[category].forEach((r) => { updates[r.rule_id] = enable; });
    sendUpdate(updates);
  };

  const enableAll = () => {
    const updates: Record<string, boolean> = {};
    rules.forEach((r) => { updates[r.rule_id] = true; });
    sendUpdate(updates);
  };

  const disableAll = () => {
    const updates: Record<string, boolean> = {};
    rules.forEach((r) => { updates[r.rule_id] = false; });
    sendUpdate(updates);
  };

  const resetToDefaults = async () => {
    setSaving(true);
    try {
      await fetch('/api/settings/validation-rules/reset', { method: 'POST' });
      await fetchRules();
    } finally {
      setSaving(false);
    }
  };

  const toggleCollapsed = (category: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(category)) next.delete(category); else next.add(category);
      return next;
    });
  };

  if (loading && rules.length === 0) {
    return <div style={{ color: '#9ca3af', fontSize: '13px' }}>Loading rules…</div>;
  }
  if (error) {
    return <div style={{ color: '#ef4444', fontSize: '13px' }}>{error}</div>;
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
      {/* Info banner + global actions */}
      <div style={{
        padding: '10px 14px',
        backgroundColor: 'rgba(59, 130, 246, 0.1)',
        border: '1px solid rgba(59, 130, 246, 0.2)',
        borderRadius: '8px',
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        flexWrap: 'wrap', gap: '8px',
      }}>
        <span style={{ color: '#93c5fd', fontSize: '13px' }}>
          VERITY validation rules. Each failed rule adds doubt to Evidence Support.
          Changes apply to the next response &mdash; no restart needed.
          &nbsp;<strong>{enabledCount}</strong> of <strong>{totalCount}</strong> enabled.
        </span>
        <div style={{ display: 'flex', gap: '6px' }}>
          <button onClick={enableAll} disabled={saving}
            style={btnStyle('#22c55e', saving)}>Enable all</button>
          <button onClick={disableAll} disabled={saving}
            style={btnStyle('#ef4444', saving)}>Disable all</button>
          <button onClick={resetToDefaults} disabled={saving}
            style={btnStyle('#6b7280', saving)}>
            <RefreshCw size={11} style={{ marginRight: '4px' }} />
            Reset defaults
          </button>
        </div>
      </div>

      {/* Category groups */}
      {Object.keys(grouped).sort().map((category) => {
        const items = grouped[category];
        const enabled = items.filter((r) => r.enabled).length;
        const total = items.length;
        const state: 'empty' | 'partial' | 'full' = enabled === 0 ? 'empty' : enabled === total ? 'full' : 'partial';
        const isCollapsed = collapsed.has(category);
        return (
          <div key={category} style={{
            backgroundColor: '#2c323a', borderRadius: '8px',
            border: '1px solid #3a4149', overflow: 'hidden',
          }}>
            {/* Category header */}
            <div style={{
              display: 'flex', alignItems: 'center', gap: '10px',
              padding: '10px 14px', backgroundColor: '#1e2530',
              cursor: 'pointer', userSelect: 'none',
            }} onClick={() => toggleCollapsed(category)}>
              {isCollapsed
                ? <ChevronRight size={14} style={{ color: '#9ca3af' }} />
                : <ChevronDown size={14} style={{ color: '#9ca3af' }} />}
              <TriStateCheckbox
                state={state}
                disabled={saving}
                onChange={(_e, nextCheck) => toggleCategory(category, nextCheck)}
              />
              <span style={{ fontSize: '14px', fontWeight: 600, color: '#cedfe7', flex: 1 }}>
                {category}
              </span>
              <span style={{ fontSize: '11px', color: '#9ca3af' }}>
                {enabled} / {total}
              </span>
            </div>

            {/* Rules */}
            {!isCollapsed && (
              <div>
                {items.map((rule) => (
                  <RuleRow key={rule.rule_id} rule={rule} saving={saving} onToggle={toggleRule} />
                ))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};

function RuleRow({ rule, saving, onToggle }: {
  rule: Rule; saving: boolean;
  onToggle: (ruleId: string, enabled: boolean) => void;
}) {
  const tierColor = TIER_COLOR[rule.tier] || '#9ca3af';
  const isOverridden = rule.enabled !== rule.default_enabled;
  return (
    <div style={{
      display: 'flex', alignItems: 'flex-start', gap: '10px',
      padding: '10px 14px', borderTop: '1px solid rgba(255,255,255,0.05)',
    }}>
      <input
        type="checkbox"
        checked={rule.enabled}
        onChange={(e) => onToggle(rule.rule_id, e.target.checked)}
        disabled={saving}
        style={{ marginTop: '2px', cursor: saving ? 'wait' : 'pointer' }}
      />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <span style={{ fontSize: '13px', color: '#cedfe7', fontWeight: 500 }}>
            {rule.name}
          </span>
          <span style={{
            fontSize: '9px', padding: '1px 6px', borderRadius: '3px',
            backgroundColor: `${tierColor}22`, color: tierColor, fontWeight: 600,
            letterSpacing: '0.5px',
          }}>
            {rule.tier}
          </span>
          <code style={{ fontSize: '10px', color: '#9ca3af', fontFamily: 'monospace' }}>
            {rule.rule_id}
          </code>
          {isOverridden && (
            <span style={{
              fontSize: '9px', color: '#a855f7', fontStyle: 'italic',
            }} title={`Default is ${rule.default_enabled ? 'enabled' : 'disabled'}`}>
              overridden
            </span>
          )}
        </div>
        <div style={{ fontSize: '11px', color: '#9ca3af', marginTop: '2px' }}>
          {rule.trigger_condition}
        </div>
        {rule.source && (
          <div style={{ fontSize: '10px', color: '#6b7280', marginTop: '3px', fontStyle: 'italic' }}>
            Source:&nbsp;
            {rule.source_url ? (
              <a
                href={rule.source_url}
                target="_blank"
                rel="noopener noreferrer"
                style={{ color: '#6b7280', textDecoration: 'underline' }}
              >
                {rule.source}
                <ExternalLink size={9} style={{ marginLeft: '3px', verticalAlign: 'middle' }} />
              </a>
            ) : rule.source}
          </div>
        )}
      </div>
    </div>
  );
}

function TriStateCheckbox({ state, disabled, onChange }: {
  state: 'empty' | 'partial' | 'full';
  disabled?: boolean;
  onChange: (e: React.MouseEvent, nextCheck: boolean) => void;
}) {
  const handleClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    // partial/empty → enable all; full → disable all
    onChange(e, state !== 'full');
  };
  const color = state === 'full' ? '#22c55e' : state === 'partial' ? '#f59e0b' : '#6b7280';
  return (
    <span
      onClick={disabled ? undefined : handleClick}
      style={{
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        width: '16px', height: '16px', border: `1.5px solid ${color}`,
        borderRadius: '3px', backgroundColor: state === 'empty' ? 'transparent' : `${color}33`,
        cursor: disabled ? 'wait' : 'pointer',
      }}
      title={state === 'full' ? 'Disable all in this category' : 'Enable all in this category'}
    >
      {state === 'full' && <span style={{ color, fontSize: '11px', lineHeight: 1 }}>✓</span>}
      {state === 'partial' && <span style={{
        width: '8px', height: '2px', backgroundColor: color, borderRadius: '1px',
      }} />}
    </span>
  );
}

function btnStyle(color: string, disabled: boolean): React.CSSProperties {
  return {
    padding: '6px 12px',
    fontSize: '12px', fontWeight: 500,
    backgroundColor: disabled ? '#2c323a' : `${color}22`,
    color: disabled ? '#6b7280' : color,
    border: `1px solid ${disabled ? '#3a4149' : `${color}55`}`,
    borderRadius: '6px',
    cursor: disabled ? 'wait' : 'pointer',
    display: 'inline-flex', alignItems: 'center',
  };
}
