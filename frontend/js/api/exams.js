// Exam prep: exams with a date, timed mock exams and today's plan.

import { apiRequest } from './client.js';

/** The student's own date (YYYY-MM-DD), so "days left" changes at their midnight. */
function today() {
  const now = new Date();
  const pad = (value) => String(value).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function listExams() {
  return apiRequest(`/exams?today=${today()}`);
}

export function getExam(examId) {
  return apiRequest(`/exams/${encodeURIComponent(examId)}?today=${today()}`);
}

/** @param {{ subject_id: string, title: string, exam_date: string, topics?: string|null }} body */
export function createExam(body) {
  return apiRequest(`/exams?today=${today()}`, { method: 'POST', body });
}

export function updateExam(examId, body) {
  return apiRequest(`/exams/${encodeURIComponent(examId)}?today=${today()}`, {
    method: 'PATCH',
    body,
  });
}

export function deleteExam(examId) {
  return apiRequest(`/exams/${encodeURIComponent(examId)}`, { method: 'DELETE' });
}

/** Generate a new timed mock exam (10, 15 or 20 questions). */
export function createMockExam(examId, questionCount, language = null) {
  const body = { question_count: questionCount };
  if (language) body.language = language;
  return apiRequest(`/exams/${encodeURIComponent(examId)}/mocks`, {
    method: 'POST',
    body,
    timeoutMs: 150_000,
  });
}
