// Subject and document endpoints (docs/API_INTEGRATION.md, section 4).

import { ApiError, apiRequest } from './client.js';
import { readCsrfToken } from './csrf.js';

const UPLOAD_TIMEOUT_MS = 120_000;
const API_BASE = '/api/v1';

export function listSubjects() {
  return apiRequest('/subjects');
}

export function getSubject(subjectId) {
  return apiRequest(`/subjects/${encodeURIComponent(subjectId)}`);
}

/**
 * @param {string} name
 * @param {string|null} [description]
 */
export function createSubject(name, description = null) {
  const body = { name };
  if (description !== null && description !== undefined) body.description = description;
  return apiRequest('/subjects', { method: 'POST', body });
}

/**
 * @param {string} subjectId
 * @param {{name?: string, description?: string|null}} fields
 */
export function updateSubject(subjectId, fields) {
  return apiRequest(`/subjects/${encodeURIComponent(subjectId)}`, {
    method: 'PATCH',
    body: fields,
  });
}

export function deleteSubject(subjectId) {
  return apiRequest(`/subjects/${encodeURIComponent(subjectId)}`, { method: 'DELETE' });
}

export function listDocuments(subjectId) {
  const query = new URLSearchParams({ subject_id: subjectId, limit: '100' });
  return apiRequest(`/documents?${query}`);
}

export function getDocument(documentId) {
  return apiRequest(`/documents/${encodeURIComponent(documentId)}`);
}

/**
 * Upload a file into a subject. Processing continues in the background; the returned document
 * starts as 'pending'. Prefer uploadDocumentWithProgress when the UI needs a progress bar.
 * @param {string} subjectId
 * @param {File} file
 */
export function uploadDocument(subjectId, file) {
  const form = new FormData();
  form.append('subject_id', subjectId);
  form.append('file', file);
  return apiRequest('/documents', { method: 'POST', body: form, timeoutMs: UPLOAD_TIMEOUT_MS });
}

/**
 * Multipart upload with byte-level progress and cancel support (XHR).
 * @param {string} subjectId
 * @param {File} file
 * @param {object} [options]
 * @param {(percent: number) => void} [options.onProgress] - 0–100 upload percent.
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<object>} DocumentResponse
 */
export function uploadDocumentWithProgress(subjectId, file, { onProgress, signal } = {}) {
  const form = new FormData();
  form.append('subject_id', subjectId);
  form.append('file', file);

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    let settled = false;

    const fail = (error) => {
      if (settled) return;
      settled = true;
      reject(error);
    };

    const succeed = (value) => {
      if (settled) return;
      settled = true;
      resolve(value);
    };

    if (signal) {
      if (signal.aborted) {
        fail(signal.reason ?? new DOMException('Aborted', 'AbortError'));
        return;
      }
      signal.addEventListener(
        'abort',
        () => {
          xhr.abort();
          fail(signal.reason ?? new DOMException('Aborted', 'AbortError'));
        },
        { once: true },
      );
    }

    xhr.upload.addEventListener('progress', (event) => {
      if (!event.lengthComputable || !onProgress) return;
      onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
    });

    xhr.addEventListener('load', () => {
      let data;
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        data = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        succeed(data);
        return;
      }
      const error = data?.error;
      fail(
        new ApiError({
          status: xhr.status,
          code: error?.code ?? 'HTTP_ERROR',
          message: error?.message ?? `Request failed with status ${xhr.status}`,
          details: error?.details ?? null,
          requestId: xhr.getResponseHeader('X-Request-ID'),
          body: data,
        }),
      );
    });

    xhr.addEventListener('error', () => {
      fail(new ApiError({ status: 0, code: 'NETWORK_ERROR', message: 'Network request failed' }));
    });

    xhr.addEventListener('timeout', () => {
      fail(new ApiError({ status: 0, code: 'TIMEOUT', message: 'Request timed out' }));
    });

    xhr.open('POST', `${API_BASE}/documents`);
    xhr.timeout = UPLOAD_TIMEOUT_MS;
    xhr.withCredentials = true;
    const csrf = readCsrfToken();
    if (csrf) xhr.setRequestHeader('X-CSRF-Token', csrf);
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.send(form);
  });
}

/**
 * Photos of pages or notes → a new document of the subject, read by the AI. The document
 * starts as 'pending' and is processed like an upload.
 * @param {string} subjectId
 * @param {File[]} files
 */
export function createDocumentFromPhotos(subjectId, files) {
  const form = new FormData();
  form.append('subject_id', subjectId);
  for (const file of files) form.append('files', file);
  return apiRequest('/documents/from-photos', {
    method: 'POST',
    body: form,
    timeoutMs: 180_000,
  });
}

export function deleteDocument(documentId) {
  return apiRequest(`/documents/${encodeURIComponent(documentId)}`, { method: 'DELETE' });
}

export function retryDocument(documentId) {
  return apiRequest(`/documents/${encodeURIComponent(documentId)}/retry`, { method: 'POST' });
}
