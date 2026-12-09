// Global search across the signed-in user's materials (FR-SEARCH-1).

import { apiRequest } from './client.js';

/**
 * @param {string} query
 * @param {object} [options]
 * @param {AbortSignal} [options.signal]
 */
export function searchMaterials(query, { signal } = {}) {
  const params = new URLSearchParams({ q: query });
  return apiRequest(`/search?${params.toString()}`, { signal });
}
