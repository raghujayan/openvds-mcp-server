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
  deleteAllConversations,
} from '../services/conversationService';

interface ConversationSidebarProps {
  isOpen: boolean;
  activeConversationId: string | null;
  onSelectConversation: (id: string) => void;
  onNewConversation: (id: string) => void;
  onDeleteConversation: (id: string) => void;
  onDeleteAllConversations: () => void;
}

export function ConversationSidebar({
  isOpen,
  activeConversationId,
  onSelectConversation,
  onNewConversation,
  onDeleteConversation,
  onDeleteAllConversations,
}: ConversationSidebarProps) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [showDeleteAllModal, setShowDeleteAllModal] = useState(false);
  const editInputRef = useRef<HTMLInputElement>(null);
  const cancelBtnRef = useRef<HTMLButtonElement>(null);

  // Load conversations on mount and when sidebar opens
  useEffect(() => {
    if (isOpen) {
      loadConversations();
    }
  }, [isOpen]);

  // Auto-focus cancel button when modal opens
  useEffect(() => {
    if (showDeleteAllModal) {
      setTimeout(() => cancelBtnRef.current?.focus(), 50);
    }
  }, [showDeleteAllModal]);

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

  const handleDeleteAll = async () => {
    try {
      await deleteAllConversations();
      setConversations([]);
      setShowDeleteAllModal(false);
      onDeleteAllConversations();
    } catch (err) {
      console.error('Failed to delete all conversations:', err);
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
        <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
          {conversations.length > 0 && (
            <button
              onClick={() => setShowDeleteAllModal(true)}
              style={{
                padding: '6px 8px',
                backgroundColor: 'transparent',
                border: '1px solid rgba(239, 68, 68, 0.3)',
                borderRadius: '6px',
                color: '#9ca3af',
                fontSize: '12px',
                cursor: 'pointer',
                transition: 'all 0.2s',
                display: 'flex',
                alignItems: 'center',
                gap: '4px',
              }}
              onMouseEnter={(e) => {
                e.currentTarget.style.backgroundColor = 'rgba(239, 68, 68, 0.1)';
                e.currentTarget.style.color = '#ef4444';
                e.currentTarget.style.borderColor = 'rgba(239, 68, 68, 0.5)';
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.backgroundColor = 'transparent';
                e.currentTarget.style.color = '#9ca3af';
                e.currentTarget.style.borderColor = 'rgba(239, 68, 68, 0.3)';
              }}
              title="Delete all conversations"
            >
              <span style={{ fontSize: '11px' }}>{'\u2715'}</span>
              All
            </button>
          )}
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

      {/* Delete All Confirmation Modal */}
      {showDeleteAllModal && (
        <div
          style={{
            position: 'fixed',
            top: 0,
            left: 0,
            right: 0,
            bottom: 0,
            backgroundColor: 'rgba(0, 0, 0, 0.6)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 9999,
          }}
          onClick={() => setShowDeleteAllModal(false)}
        >
          <div
            style={{
              backgroundColor: '#1e2328',
              border: '1px solid rgba(239, 68, 68, 0.3)',
              borderRadius: '12px',
              padding: '24px',
              maxWidth: '400px',
              width: '90%',
              boxShadow: '0 20px 60px rgba(0, 0, 0, 0.5)',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            {/* Warning icon */}
            <div style={{
              width: '48px',
              height: '48px',
              borderRadius: '50%',
              backgroundColor: 'rgba(239, 68, 68, 0.15)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              margin: '0 auto 16px',
              fontSize: '24px',
            }}>
              {'\u26A0'}
            </div>

            <h3 style={{
              color: '#cedfe7',
              fontSize: '16px',
              fontWeight: 600,
              textAlign: 'center',
              margin: '0 0 12px',
            }}>
              Delete All Conversations
            </h3>

            <p style={{
              color: '#9ca3af',
              fontSize: '13px',
              lineHeight: '1.5',
              textAlign: 'center',
              margin: '0 0 24px',
            }}>
              This will permanently remove <strong style={{ color: '#ef4444' }}>{conversations.length} conversation{conversations.length !== 1 ? 's' : ''}</strong> and all associated VERITY lineage data. This action cannot be undone.
            </p>

            <div style={{
              display: 'flex',
              gap: '12px',
              justifyContent: 'center',
            }}>
              <button
                ref={cancelBtnRef}
                onClick={() => setShowDeleteAllModal(false)}
                style={{
                  padding: '8px 20px',
                  backgroundColor: '#2c323a',
                  border: '1px solid rgba(255, 255, 255, 0.15)',
                  borderRadius: '6px',
                  color: '#cedfe7',
                  fontSize: '13px',
                  fontWeight: 500,
                  cursor: 'pointer',
                  transition: 'background-color 0.2s',
                }}
                onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = '#363d47')}
                onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = '#2c323a')}
              >
                Cancel
              </button>
              <button
                onClick={handleDeleteAll}
                style={{
                  padding: '8px 20px',
                  backgroundColor: '#dc2626',
                  border: 'none',
                  borderRadius: '6px',
                  color: '#fff',
                  fontSize: '13px',
                  fontWeight: 600,
                  cursor: 'pointer',
                  transition: 'background-color 0.2s',
                }}
                onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = '#b91c1c')}
                onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = '#dc2626')}
              >
                Delete All
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
