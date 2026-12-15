// Georgian national exams: the last two years' tests (they open on naec.ge).

import { apiRequest } from './client.js';

export function listPastExams() {
  return apiRequest('/national-exams');
}

/** Load a test privately into one of the student's subjects (it becomes a document). */
export function importPastExam(examId, subjectId, title) {
  return apiRequest(`/national-exams/${encodeURIComponent(examId)}/import`, {
    method: 'POST',
    body: { subject_id: subjectId, title },
    timeoutMs: 120_000,
  });
}
