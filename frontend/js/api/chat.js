// Conversation and streaming message endpoints (docs/API_INTEGRATION.md, section 2).

import { ApiError, apiRequest } from './client.js';
import { readCsrfToken } from './csrf.js';

const API_BASE = '/api/v1';
const STREAM_TIMEOUT_MS = 180_000;

export function listConversations({ limit = 50, offset = 0 } = {}) {
  const query = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return apiRequest(`/conversations?${query}`);
}

/**
 * @param {{scope_type: 'all'|'document'|'subject', scope_document_id?: string|null, scope_subject_id?: string|null, title?: string|null}} body
 */
export function createConversation(body) {
  return apiRequest('/conversations', { method: 'POST', body });
}

export function getConversation(conversationId) {
  return apiRequest(`/conversations/${encodeURIComponent(conversationId)}`);
}

export function renameConversation(conversationId, title) {
  return apiRequest(`/conversations/${encodeURIComponent(conversationId)}`, {
    method: 'PATCH',
    body: { title },
  });
}

export function deleteConversation(conversationId) {
  return apiRequest(`/conversations/${encodeURIComponent(conversationId)}`, {
    method: 'DELETE',
  });
}

export function listMessages(conversationId, { limit = 100, offset = 0 } = {}) {
  const query = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return apiRequest(`/conversations/${encodeURIComponent(conversationId)}/messages?${query}`);
}

/**
 * Draw a concept diagram for one assistant answer, or get the one already saved (ADR 0013).
 * @param {string} conversationId
 * @param {string} messageId
 * @returns {Promise<{message_id: string, diagram: object}>}
 */
export function visualizeMessage(conversationId, messageId) {
  return apiRequest(
    `/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/diagram`,
    { method: 'POST' },
  );
}

/**
 * @typedef {{rank: number, source_type: string, source_label: string, chunk_id: string|null, url: string|null}} ChatSource
 * @typedef {{onToken?: (text: string) => void, onSources?: (items: ChatSource[]) => void, onDone?: (payload: object) => void, onError?: (error: {code: string, message: string, details?: object}) => void, signal?: AbortSignal}} StreamHandlers
 */

/**
 * Stream an assistant reply via Server-Sent Events (FR-CHAT-6).
 * @param {string} conversationId
 * @param {string} content
 * @param {StreamHandlers & {webSearch?: boolean, tutor?: boolean}} [handlers]
 * @returns {Promise<void>}
 */
export async function streamMessage(conversationId, content, handlers = {}) {
  const {
    onToken,
    onSources,
    onDone,
    onError,
    signal,
    webSearch = false,
    tutor = false,
    file = null,
  } = handlers;
  const headers = { Accept: 'text/event-stream' };
  // A picture or file goes as a form upload; plain questions as JSON.
  let body;
  if (file) {
    body = new FormData();
    body.append('content', content);
    body.append('web_search', webSearch ? 'true' : 'false');
    body.append('tutor', tutor ? 'true' : 'false');
    body.append('file', file);
  } else {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify({ content, web_search: Boolean(webSearch), tutor: Boolean(tutor) });
  }
  const csrf = readCsrfToken();
  if (csrf) headers['X-CSRF-Token'] = csrf;

  const timeout = AbortSignal.timeout(STREAM_TIMEOUT_MS);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;

  let response;
  try {
    response = await fetch(
      `${API_BASE}/conversations/${encodeURIComponent(conversationId)}/messages${file ? '/upload' : ''}`,
      {
        method: 'POST',
        headers,
        credentials: 'same-origin',
        body,
        signal: combined,
      },
    );
  } catch (error) {
    if (signal?.aborted) throw error;
    if (timeout.aborted) {
      throw new ApiError({ status: 0, code: 'TIMEOUT', message: 'Request timed out' });
    }
    throw new ApiError({ status: 0, code: 'NETWORK_ERROR', message: 'Network request failed' });
  }

  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const error = data?.error;
    throw new ApiError({
      status: response.status,
      code: error?.code ?? 'HTTP_ERROR',
      message: error?.message ?? `Request failed with status ${response.status}`,
      details: error?.details ?? null,
      requestId: response.headers.get('X-Request-ID'),
      body: data,
    });
  }

  if (!response.body) {
    throw new ApiError({
      status: response.status,
      code: 'INTERNAL_ERROR',
      message: 'Streaming response body was empty',
    });
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const dispatch = (eventName, rawData) => {
    let data;
    try {
      data = JSON.parse(rawData);
    } catch {
      return;
    }
    if (eventName === 'token' && typeof data.text === 'string') {
      onToken?.(data.text);
    } else if (eventName === 'sources' && Array.isArray(data.items)) {
      onSources?.(data.items);
    } else if (eventName === 'done') {
      onDone?.(data);
    } else if (eventName === 'error') {
      onError?.(data);
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let separator = buffer.indexOf('\n\n');
    while (separator !== -1) {
      const chunk = buffer.slice(0, separator);
      buffer = buffer.slice(separator + 2);
      let eventName = 'message';
      const dataLines = [];
      for (const line of chunk.split('\n')) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trimStart());
        }
      }
      if (dataLines.length > 0) {
        dispatch(eventName, dataLines.join('\n'));
      }
      separator = buffer.indexOf('\n\n');
    }
  }
}
