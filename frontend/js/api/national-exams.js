// Georgian national exams: the last two years' tests, taken and graded in GiLu.

import { apiRequest } from './client.js';

export function listPastExams() {
  return apiRequest('/national-exams');
}

/** Start the official test ("official") or a similar one the AI writes ("generated"). */
export function startNationalExam(examId, kind) {
  return apiRequest(`/national-exams/${encodeURIComponent(examId)}/attempts`, {
    method: 'POST',
    body: { kind },
    timeoutMs: 180_000,
  });
}

export function getNationalAttempt(attemptId) {
  return apiRequest(`/national-exams/attempts/${encodeURIComponent(attemptId)}`);
}

export function listNationalAttempts(limit = 20) {
  return apiRequest(`/national-exams/attempts?limit=${limit}`);
}

export function getNationalProgress() {
  return apiRequest('/national-exams/progress');
}

/** Hand in the answers ({task number: answer}); the AI grades the written ones. */
export function submitNationalAttempt(attemptId, answers, language) {
  return apiRequest(`/national-exams/attempts/${encodeURIComponent(attemptId)}/submit`, {
    method: 'POST',
    body: { answers, language },
    timeoutMs: 180_000,
  });
}

export function deleteNationalAttempt(attemptId) {
  return apiRequest(`/national-exams/attempts/${encodeURIComponent(attemptId)}`, {
    method: 'DELETE',
  });
}
