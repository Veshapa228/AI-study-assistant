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

/**
 * @param {string} threadId
 * @param {string} body
 * @param {number|null} [replyToId] - The message being answered.
 */
export function sendMessage(threadId, body, replyToId = null) {
  return apiRequest(`${BASE}/threads/${enc(threadId)}/messages`, {
    method: 'POST',
    body: { body, reply_to_id: replyToId },
  });
}

/** Send one file or photo with an optional caption (at most 10 MB). */
export function sendAttachment(threadId, file, body = '', replyToId = null) {
  const form = new FormData();
  form.append('file', file);
  if (body) form.append('body', body);
  if (replyToId !== null) form.append('reply_to_id', String(replyToId));
  return apiRequest(`${BASE}/threads/${enc(threadId)}/attachments`, {
    method: 'POST',
    body: form,
    timeoutMs: 120_000,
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

/**
 * @param {string} reportId
 * @param {'dismiss'|'delete_message'|'ban_sender'|'delete_account'} action
 * @param {{ ban_days?: number|null }} [extra]  For ban_sender: 1, 7 or 30 days, null = permanent.
 */
export function resolveMessageReport(reportId, action, extra = {}) {
  return apiRequest(`/admin/message-reports/${enc(reportId)}/resolve`, {
    method: 'POST',
    body: { action, ...extra },
  });
}
