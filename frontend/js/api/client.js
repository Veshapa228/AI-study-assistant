// The single place where the frontend talks to the backend. Every request goes through
// apiRequest(), which handles JSON, timeouts, network failures and the standard error format:
//   { "error": { "code": "NOT_FOUND", "message": "...", "details": null } }
// Session cookies are sent automatically (credentials: 'same-origin'). State-changing
// requests include X-CSRF-Token from the readable csrf cookie (ADR 0002).
//
// HTTP 401 is thrown as ApiError (code NOT_AUTHENTICATED). This module does not redirect
// to the login page; use auth.js (requireAuth, redirectIfAuthenticated) or handle 401 in
// the calling page (e.g. login/register/me probes).

import { readCsrfToken } from './csrf.js';

const API_BASE = '/api/v1';
const DEFAULT_TIMEOUT_MS = 15_000;
const STATE_CHANGING = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

/** An unsuccessful API call. `code` is stable and used for translated messages. */
export class ApiError extends Error {
  /**
   * @param {object} init
   * @param {number} init.status - HTTP status, or 0 when no response was received.
   * @param {string} init.code - e.g. 'NOT_FOUND', 'NETWORK_ERROR', 'TIMEOUT'.
   * @param {string} init.message - English message from the server (for logs, not for display).
   * @param {unknown} [init.details]
   * @param {string|null} [init.requestId] - X-Request-ID, shown to users for support.
   * @param {unknown} [init.body] - Parsed response body, for endpoints with special error bodies.
   */
  constructor({ status, code, message, details = null, requestId = null, body = null }) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
    this.body = body;
  }
}

async function readJson(response) {
  const contentType = response.headers.get('Content-Type') ?? '';
  if (response.status === 204 || !contentType.includes('application/json')) return null;
  try {
    return await response.json();
  } catch {
    return null;
  }
}

/**
 * Send a request to the API.
 * @param {string} path - Path below /api/v1, e.g. '/health/ready'.
 * @param {object} [options]
 * @param {string} [options.method]
 * @param {unknown} [options.body] - Serialised as JSON; FormData (file uploads) is sent as is.
 * @param {number} [options.timeoutMs]
 * @param {AbortSignal} [options.signal] - Lets the caller cancel the request.
 * @returns {Promise<any>} The parsed JSON body (null for empty responses).
 * @throws {ApiError}
 */
export async function apiRequest(
  path,
  { method = 'GET', body, timeoutMs = DEFAULT_TIMEOUT_MS, signal } = {},
) {
  const headers = { Accept: 'application/json' };
  const methodUpper = method.toUpperCase();
  if (STATE_CHANGING.has(methodUpper)) {
    const csrf = readCsrfToken();
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }
  const timeout = AbortSignal.timeout(timeoutMs);
  const init = {
    method,
    headers,
    credentials: 'same-origin',
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  };
  if (body instanceof FormData) {
    // The browser sets the multipart Content-Type, including its boundary.
    init.body = body;
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, init);
  } catch (error) {
    if (signal?.aborted) throw error; // cancelled by the caller: not an error to report
    if (timeout.aborted) {
      throw new ApiError({ status: 0, code: 'TIMEOUT', message: 'Request timed out' });
    }
    throw new ApiError({ status: 0, code: 'NETWORK_ERROR', message: 'Network request failed' });
  }

  const data = await readJson(response);
  if (response.ok) return data;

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
