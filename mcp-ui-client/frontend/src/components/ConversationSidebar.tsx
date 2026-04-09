/**
 * ConversationSidebar — lists interpretation conversations with create/delete/rename.
 *
 * Reference: docs/SESSION_CONVERSATIONS_SDD.md Section 3.6
 */

import { useState, useEffect, useRef } from 'react';
import { ConversationSummary } from '../types/chat';
import {
  listConversations,
  createConversation,
  updateConversation,
  deleteConversation,
} from '../services/conversationService';

interface ConversationSidebarProps {
  isOpen: boolean;
  activeConversationId: string | null;
  onSelectConversation: (id: string) => void;
  onNewConversation: (id: string) => void;
  onDeleteConversation: (id: string) => void;
}

export function ConversationSidebar({
  isOpen,
  activeConversationId,
  onSelectConversation,
  onNewConversation,
  onDeleteConversation,
}: ConversationSidebarProps) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const editInputRef = useRef<HTMLInputElement>(null);

  // Load conversations on mount and when sidebar opens
  useEffect(() => {
    if (isOpen) {
      loadConversations();
    }
  }, [isOpen]);

  const loadConversations = async () => {
    try {
      const data = await listConversations();
      setConversations(data.conversations);
    } catch (err) {
      console.error('Failed to load conversations:', err);
    }
  };

  const handleNew = async () => {
    try {
      const conv = await createConversation();
      setConversations((prev) => [conv, ...prev]);
      onNewConversation(conv.id);
    } catch (err) {
      console.error('Failed to create conversation:', err);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      setConfirmDeleteId(null);
      onDeleteConversation(id);
    } catch (err) {
      console.error('Failed to delete conversation:', err);
    }
  };

  const handleRename = async (id: string) => {
    if (!editTitle.trim()) {
      setEditingId(null);
      return;
    }
    try {
      await updateConversation(id, { title: editTitle.trim() });
      setConversations((prev) =>
        prev.map((c) => (c.id === id ? { ...c, title: editTitle.trim() } : c)),
      );
      setEditingId(null);
    } catch (err) {
      console.error('Failed to rename conversation:', err);
    }
  };

  const startEditing = (conv: ConversationSummary) => {
    setEditingId(conv.id);
    setEditTitle(conv.title);
    setTimeout(() => editInputRef.current?.focus(), 50);
  };

  if (!isOpen) return null;

  return (
    <div
      style={{
        width: '280px',
        height: '100%',
        backgroundColor: '#1e2328',
        borderRight: '1px solid rgba(255, 255, 255, 0.1)',
        display: 'flex',
        flexDirection: 'column',
        flexShrink: 0,
      }}
    >
      {/* Header */}
      <div
        style={{
          padding: '16px',
          borderBottom: '1px solid rgba(255, 255, 255, 0.1)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <span style={{ color: '#cedfe7', fontSize: '14px', fontWeight: 600 }}>
          Interpretations
        </span>
        <button
          onClick={handleNew}
          style={{
            padding: '6px 12px',
            backgroundColor: '#1976d2',
            border: 'none',
            borderRadius: '6px',
            color: '#fff',
            fontSize: '12px',
            fontWeight: 600,
            cursor: 'pointer',
            transition: 'background-color 0.2s',
          }}
          onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = '#1565c0')}
          onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = '#1976d2')}
          title="Start a new interpretation"
        >
          + New
        </button>
      </div>

      {/* Conversation list */}
      <div style={{ flex: 1, overflowY: 'auto', padding: '8px' }}>
        {conversations.length === 0 && (
          <div
            style={{
              padding: '24px 16px',
              color: '#6b7280',
              fontSize: '13px',
              textAlign: 'center',
            }}
          >
            No interpretations yet.
            <br />
            Click <strong>+ New</strong> to start.
          </div>
        )}
        {conversations.map((conv) => (
          <div
            key={conv.id}
            onClick={() => {
              if (editingId !== conv.id && confirmDeleteId !== conv.id) {
                onSelectConversation(conv.id);
              }
            }}
            style={{
              padding: '10px 12px',
              marginBottom: '4px',
              borderRadius: '6px',
              cursor: 'pointer',
              backgroundColor:
                conv.id === activeConversationId
                  ? 'rgba(25, 118, 210, 0.2)'
                  : 'transparent',
              border:
                conv.id === activeConversationId
                  ? '1px solid rgba(25, 118, 210, 0.4)'
                  : '1px solid transparent',
              transition: 'all 0.15s',
            }}
            onMouseEnter={(e) => {
              if (conv.id !== activeConversationId) {
                e.currentTarget.style.backgroundColor = 'rgba(255, 255, 255, 0.05)';
              }
            }}
            onMouseLeave={(e) => {
              if (conv.id !== activeConversationId) {
                e.currentTarget.style.backgroundColor = 'transparent';
              }
            }}
          >
            {/* Title row */}
            {editingId === conv.id ? (
              <input
                ref={editInputRef}
                value={editTitle}
                onChange={(e) => setEditTitle(e.target.value)}
                onBlur={() => handleRename(conv.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleRename(conv.id);
                  if (e.key === 'Escape') setEditingId(null);
                }}
                style={{
                  width: '100%',
                  padding: '2px 4px',
                  backgroundColor: '#2c323a',
                  border: '1px solid #1976d2',
                  borderRadius: '4px',
                  color: '#cedfe7',
                  fontSize: '13px',
                  outline: 'none',
                }}
                onClick={(e) => e.stopPropagation()}
              />
            ) : (
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <span
                  style={{
                    color: '#cedfe7',
                    fontSize: '13px',
                    fontWeight: conv.id === activeConversationId ? 600 : 400,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                    flex: 1,
                  }}
                >
                  {conv.title}
                </span>
                {/* Belief badge */}
                {conv.final_belief != null && conv.final_belief > 0 && (
                  <span style={{
                    fontSize: '10px',
                    padding: '1px 6px',
                    borderRadius: '8px',
                    fontWeight: 600,
                    fontFamily: 'monospace',
                    flexShrink: 0,
                    backgroundColor: conv.final_belief >= 0.7 ? '#22c55e22' :
                      conv.final_belief >= 0.4 ? '#f59e0b22' : '#ef444422',
                    color: conv.final_belief >= 0.7 ? '#22c55e' :
                      conv.final_belief >= 0.4 ? '#f59e0b' : '#ef4444',
                  }}>
                    {Math.round(conv.final_belief * 100)}%
                  </span>
                )}
                {/* Action buttons (visible on hover via parent) */}
                <div style={{ display: 'flex', gap: '4px', flexShrink: 0, marginLeft: '8px' }}>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      startEditing(conv);
                    }}
                    style={{
                      padding: '2px 4px',
                      background: 'none',
                      border: 'none',
                      color: '#6b7280',
                      fontSize: '11px',
                      cursor: 'pointer',
                    }}
                    title="Rename"
                  >
                    &#9998;
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      if (confirmDeleteId === conv.id) {
                        handleDelete(conv.id);
                      } else {
                        setConfirmDeleteId(conv.id);
                        setTimeout(() => setConfirmDeleteId(null), 3000);
                      }
                    }}
                    style={{
                      padding: '2px 4px',
                      background: 'none',
                      border: 'none',
                      color: confirmDeleteId === conv.id ? '#ef4444' : '#6b7280',
                      fontSize: '11px',
                      cursor: 'pointer',
                      fontWeight: confirmDeleteId === conv.id ? 700 : 400,
                    }}
                    title={confirmDeleteId === conv.id ? 'Click again to confirm' : 'Delete'}
                  >
                    {confirmDeleteId === conv.id ? 'Delete?' : '\u2715'}
                  </button>
                </div>
              </div>
            )}

            {/* Preview + metadata */}
            <div style={{ marginTop: '4px' }}>
              {conv.last_message_preview && (
                <div
                  style={{
                    color: '#6b7280',
                    fontSize: '11px',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {conv.last_message_preview}
                </div>
              )}
              <div
                style={{
                  color: '#4b5563',
                  fontSize: '10px',
                  marginTop: '2px',
                  display: 'flex',
                  gap: '8px',
                }}
              >
                <span>{conv.message_count} msgs</span>
                {conv.verity_node_count > 0 && (
                  <span>{conv.verity_node_count} nodes</span>
                )}
                <span>
                  {new Date(conv.updated_at).toLocaleDateString(undefined, {
                    month: 'short',
                    day: 'numeric',
                  })}
                </span>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
