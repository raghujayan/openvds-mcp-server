import React, { useState } from 'react';
import { X, FileDown, Loader2, Check, AlertCircle } from 'lucide-react';
import { exportConversationPDF } from '../services/conversationService';

interface ExportDialogProps {
  isOpen: boolean;
  onClose: () => void;
  conversationId: string | null;
  conversationTitle: string;
}

export function ExportDialog({ isOpen, onClose, conversationId, conversationTitle }: ExportDialogProps) {
  const [title, setTitle] = useState(conversationTitle);
  const [includeEvidence, setIncludeEvidence] = useState(true);
  const [includeProvenance, setIncludeProvenance] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  // Reset state when dialog opens
  React.useEffect(() => {
    if (isOpen) {
      setTitle(conversationTitle);
      setIncludeEvidence(true);
      setIncludeProvenance(true);
      setExporting(false);
      setError(null);
      setSuccess(false);
    }
  }, [isOpen, conversationTitle]);

  const handleExport = async () => {
    if (!conversationId) {
      setError('No conversation selected');
      return;
    }

    setExporting(true);
    setError(null);
    setSuccess(false);

    try {
      const blob = await exportConversationPDF(conversationId);

      // Trigger browser download
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      const safeTitle = title.replace(/[^\w\s-]/g, '').trim().replace(/\s+/g, '_') || 'report';
      a.download = `${safeTitle}.pdf`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);

      setSuccess(true);
      setTimeout(() => onClose(), 1200);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Export failed');
    } finally {
      setExporting(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(0, 0, 0, 0.6)',
        zIndex: 1000,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '20px',
      }}
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        style={{
          backgroundColor: '#2c323a',
          borderRadius: '12px',
          border: '1px solid rgba(255, 255, 255, 0.1)',
          width: '100%',
          maxWidth: '480px',
          overflow: 'hidden',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {/* Header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '16px 20px',
            borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <FileDown size={20} color="#cedfe7" />
            <h2 style={{ color: '#cedfe7', fontSize: '18px', fontWeight: 600, margin: 0 }}>
              Export Report
            </h2>
          </div>
          <button
            onClick={onClose}
            style={{
              background: 'none',
              border: 'none',
              color: '#9ca3af',
              cursor: 'pointer',
              padding: '4px',
              borderRadius: '4px',
            }}
          >
            <X size={18} />
          </button>
        </div>

        {/* Body */}
        <div style={{ padding: '20px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {/* Title input */}
          <div>
            <label style={{ color: '#9ca3af', fontSize: '12px', textTransform: 'uppercase', marginBottom: '6px', display: 'block' }}>
              Report Title
            </label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              style={{
                width: '100%',
                padding: '8px 12px',
                backgroundColor: '#3a4149',
                border: '1px solid rgba(255, 255, 255, 0.15)',
                borderRadius: '6px',
                color: '#cedfe7',
                fontSize: '14px',
                outline: 'none',
                boxSizing: 'border-box',
              }}
            />
          </div>

          {/* Section toggles */}
          <div>
            <label style={{ color: '#9ca3af', fontSize: '12px', textTransform: 'uppercase', marginBottom: '10px', display: 'block' }}>
              Sections
            </label>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              <ToggleRow
                label="Interpretation Record"
                description="Verbatim messages and images"
                checked={true}
                disabled={true}
              />
              <ToggleRow
                label="Evidence Chain"
                description="Lineage DAG and DS confidence scores"
                checked={includeEvidence}
                onChange={setIncludeEvidence}
              />
              <ToggleRow
                label="Data Provenance"
                description="Model name, token usage, session ID"
                checked={includeProvenance}
                onChange={setIncludeProvenance}
              />
            </div>
          </div>

          {/* Info box */}
          <div
            style={{
              padding: '10px 12px',
              backgroundColor: 'rgba(25, 118, 210, 0.1)',
              border: '1px solid rgba(25, 118, 210, 0.3)',
              borderRadius: '6px',
              fontSize: '12px',
              color: '#7bafd4',
              lineHeight: 1.5,
            }}
          >
            Report contains only validated content from this session. No LLM re-interpretation is performed during export.
          </div>

          {/* Error / Success */}
          {error && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#ef4444', fontSize: '13px' }}>
              <AlertCircle size={16} />
              {error}
            </div>
          )}
          {success && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#22c55e', fontSize: '13px' }}>
              <Check size={16} />
              PDF downloaded successfully
            </div>
          )}
        </div>

        {/* Footer */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'flex-end',
            gap: '10px',
            padding: '12px 20px',
            borderTop: '1px solid rgba(255, 255, 255, 0.1)',
          }}
        >
          <button
            onClick={onClose}
            style={{
              padding: '8px 16px',
              backgroundColor: 'transparent',
              border: '1px solid rgba(255, 255, 255, 0.2)',
              borderRadius: '6px',
              color: '#9ca3af',
              cursor: 'pointer',
              fontSize: '13px',
            }}
          >
            Cancel
          </button>
          <button
            onClick={handleExport}
            disabled={exporting || !conversationId}
            style={{
              padding: '8px 20px',
              backgroundColor: exporting ? '#1565c0' : '#1976d2',
              border: 'none',
              borderRadius: '6px',
              color: '#fff',
              cursor: exporting ? 'default' : 'pointer',
              fontSize: '13px',
              fontWeight: 500,
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              opacity: (!conversationId || exporting) ? 0.6 : 1,
            }}
          >
            {exporting ? (
              <>
                <Loader2 size={14} style={{ animation: 'spin 1s linear infinite' }} />
                Generating...
              </>
            ) : (
              <>
                <FileDown size={14} />
                Export PDF
              </>
            )}
          </button>
        </div>
      </div>

      {/* Spinner animation */}
      <style>{`
        @keyframes spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
      `}</style>
    </div>
  );
}


function ToggleRow({
  label,
  description,
  checked,
  disabled,
  onChange,
}: {
  label: string;
  description: string;
  checked: boolean;
  disabled?: boolean;
  onChange?: (val: boolean) => void;
}) {
  return (
    <label
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        padding: '8px 10px',
        backgroundColor: '#3a4149',
        borderRadius: '6px',
        cursor: disabled ? 'default' : 'pointer',
        opacity: disabled ? 0.7 : 1,
      }}
    >
      <input
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange?.(e.target.checked)}
        style={{ accentColor: '#1976d2', width: '16px', height: '16px' }}
      />
      <div>
        <div style={{ color: '#cedfe7', fontSize: '13px', fontWeight: 500 }}>
          {label}
          {disabled && <span style={{ color: '#6b7280', fontSize: '11px', marginLeft: '6px' }}>(always included)</span>}
        </div>
        <div style={{ color: '#6b7280', fontSize: '11px' }}>{description}</div>
      </div>
    </label>
  );
}
