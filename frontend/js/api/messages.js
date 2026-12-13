// Direct messages between friends, and the admin review of reported messages.

import { apiRequest } from './client.js';

const enc = encodeURIComponent;
const BASE = '/social/messages';

export function listThreads() {
  return apiRequest(`${BASE}/threads`);
}

export function openThread(userId) {
  return apiRequest(`${BASE}/threads`, { method: 'POST', body: { user_id: userId } });
}

export function getThread(threadId) {
  return apiRequest(`${BASE}/threads/${enc(threadId)}`);
}

/**
 * @param {string} threadId
 * @param {{after?: number, before?: number}} [cursor]
 */
export function listMessages(threadId, { after, before } = {}) {
  const params = new URLSearchParams();
  if (after !== undefined) params.set('after', String(after));
  if (before !== undefined) params.set('before', String(before));
  const query = params.toString();
  return apiRequest(`${BASE}/threads/${enc(threadId)}/messages${query ? `?${query}` : ''}`);
}

export function sendMessage(threadId, body) {
  return apiRequest(`${BASE}/threads/${enc(threadId)}/messages`, {
    method: 'POST',
    body: { body },
  });
}

export function markThreadRead(threadId) {
  return apiRequest(`${BASE}/threads/${enc(threadId)}/read`, { method: 'POST' });
}

export function getUnreadMessageCount() {
  return apiRequest(`${BASE}/unread-count`);
}

export function deleteMessage(messageId) {
  return apiRequest(`${BASE}/${enc(messageId)}`, { method: 'DELETE' });
}

export function reportMessage(messageId, reason) {
  return apiRequest(`${BASE}/${enc(messageId)}/report`, {
    method: 'POST',
    body: { reason: reason || null },
  });
}

export function listMessageReports() {
  return apiRequest('/admin/message-reports');
}

export function resolveMessageReport(reportId, action) {
  return apiRequest(`/admin/message-reports/${enc(reportId)}/resolve`, {
    method: 'POST',
    body: { action },
  });
}
