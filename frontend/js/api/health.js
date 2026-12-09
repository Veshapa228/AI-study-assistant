// Health check API (GET /api/v1/health/ready).

import { ApiError, apiRequest } from './client.js';

/**
 * Get readiness: { status: 'ok'|'unavailable', checks: { database: 'ok'|'unavailable' } }.
 * A 503 response still carries the checks, so it is returned rather than thrown.
 */
export async function getReadiness(options = {}) {
  try {
    return await apiRequest('/health/ready', options);
  } catch (error) {
    if (error instanceof ApiError && error.status === 503 && error.body?.checks) {
      return error.body;
    }
    throw error;
  }
}
