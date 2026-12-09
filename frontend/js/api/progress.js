// Progress dashboard endpoints (Phase 9 / FR-PROG-1, FR-PROG-2).

import { apiRequest } from './client.js';

export function getProgressSummary() {
  return apiRequest('/progress/summary');
}

export function getWeakTopics(limit = 10) {
  return apiRequest(`/progress/weak-topics?limit=${encodeURIComponent(String(limit))}`);
}
