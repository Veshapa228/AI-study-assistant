// Live quiz competitions between friends.

import { apiRequest } from './client.js';

const enc = encodeURIComponent;
const BASE = '/competitions';

export function listCompetitions() {
  return apiRequest(BASE);
}

/**
 * @param {object} body - { source: 'topic'|'documents'|'quiz', question_count, question_seconds,
 *   topic?, subject_id?, document_id?, quiz_id? }
 */
export function createCompetition(body) {
  return apiRequest(BASE, { method: 'POST', body });
}

export function findCompetitionByCode(code) {
  return apiRequest(`${BASE}/code/${enc(code)}`);
}

export function getCompetition(id) {
  return apiRequest(`${BASE}/${enc(id)}`);
}

export function inviteToCompetition(id, userIds) {
  return apiRequest(`${BASE}/${enc(id)}/invites`, { method: 'POST', body: { user_ids: userIds } });
}

export function joinCompetition(id) {
  return apiRequest(`${BASE}/${enc(id)}/join`, { method: 'POST' });
}

export function leaveCompetition(id) {
  return apiRequest(`${BASE}/${enc(id)}/leave`, { method: 'POST' });
}

export function startCompetition(id) {
  return apiRequest(`${BASE}/${enc(id)}/start`, { method: 'POST' });
}

export function cancelCompetition(id) {
  return apiRequest(`${BASE}/${enc(id)}/cancel`, { method: 'POST' });
}

export function removeCompetitionQuestion(id, position) {
  return apiRequest(`${BASE}/${enc(id)}/questions/${enc(position)}`, { method: 'DELETE' });
}

export function answerCompetition(id, position, answer) {
  return apiRequest(`${BASE}/${enc(id)}/answers`, {
    method: 'POST',
    body: { position, answer },
  });
}

export function rematchCompetition(id) {
  return apiRequest(`${BASE}/${enc(id)}/rematch`, { method: 'POST' });
}
