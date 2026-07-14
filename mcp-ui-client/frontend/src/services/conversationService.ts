/**
 * Conversation service for managing interpretation sessions.
 * Calls /api/conversations REST endpoints.
 */

import { ConversationSummary, ConversationDetail, ConversationListResponse } from '../types/chat';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export async function createConversation(title?: string): Promise<ConversationSummary> {
  const response = await fetch(`${API_URL}/api/conversations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: title || undefined }),
  });
  if (!response.ok) throw new Error(`Failed to create conversation: ${response.status}`);
  return response.json();
}

export async function listConversations(
  status: string = 'active',
  limit: number = 50,
  offset: number = 0,
): Promise<ConversationListResponse> {
  const params = new URLSearchParams({ status, limit: String(limit), offset: String(offset) });
  const response = await fetch(`${API_URL}/api/conversations?${params}`);
  if (!response.ok) throw new Error(`Failed to list conversations: ${response.status}`);
  return response.json();
}

export async function getConversation(id: string): Promise<ConversationDetail> {
  const response = await fetch(`${API_URL}/api/conversations/${id}`);
  if (!response.ok) throw new Error(`Failed to get conversation: ${response.status}`);
  return response.json();
}

export async function updateConversation(
  id: string,
  updates: { title?: string; status?: string },
): Promise<ConversationSummary> {
  const response = await fetch(`${API_URL}/api/conversations/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  });
  if (!response.ok) throw new Error(`Failed to update conversation: ${response.status}`);
  return response.json();
}

export async function deleteConversation(id: string): Promise<void> {
  const response = await fetch(`${API_URL}/api/conversations/${id}`, { method: 'DELETE' });
  if (!response.ok) throw new Error(`Failed to delete conversation: ${response.status}`);
}

export async function deleteAllConversations(): Promise<{ deleted_count: number }> {
  const response = await fetch(`${API_URL}/api/conversations`, { method: 'DELETE' });
  if (!response.ok) throw new Error(`Failed to delete all conversations: ${response.status}`);
  return response.json();
}

export async function exportConversationPDF(id: string): Promise<Blob> {
  const response = await fetch(`${API_URL}/api/conversations/${id}/export`);
  if (!response.ok) throw new Error(`Failed to export conversation: ${response.status}`);
  return response.blob();
}
