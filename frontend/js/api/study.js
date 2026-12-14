// Notes, quizzes and flashcard endpoints (Phase 8).

import { apiRequest } from './client.js';

export function listNotes() {
  return apiRequest('/notes?limit=50');
}

export function createNote(subjectId, documentId = null, language = null) {
  const body = { subject_id: subjectId };
  if (documentId) body.document_id = documentId;
  if (language) body.language = language;
  return apiRequest('/notes', { method: 'POST', body, timeoutMs: 120_000 });
}

export function getNote(noteId) {
  return apiRequest(`/notes/${encodeURIComponent(noteId)}`);
}

/** The note translated into 'en' or 'ka' (made once on the server, then reused). */
export function translateNote(noteId, language) {
  return apiRequest(`/notes/${encodeURIComponent(noteId)}/translate`, {
    method: 'POST',
    body: { language },
    timeoutMs: 120_000,
  });
}

export function deleteNote(noteId) {
  return apiRequest(`/notes/${encodeURIComponent(noteId)}`, { method: 'DELETE' });
}

/** Address that downloads the note as a PDF (the server sends it as an attachment). */
export function notePdfUrl(noteId) {
  return `/api/v1/notes/${encodeURIComponent(noteId)}/pdf`;
}

export function createNoteLink(noteId) {
  return apiRequest(`/notes/${encodeURIComponent(noteId)}/link`, { method: 'POST' });
}

export function deleteNoteLink(noteId) {
  return apiRequest(`/notes/${encodeURIComponent(noteId)}/link`, { method: 'DELETE' });
}

export function getSharedNote(token) {
  return apiRequest(`/public/notes/${encodeURIComponent(token)}`);
}

export function sharedNotePdfUrl(token, lang) {
  return `/api/v1/public/notes/${encodeURIComponent(token)}/pdf?lang=${encodeURIComponent(lang)}`;
}

export function listQuizzes() {
  return apiRequest('/quizzes?limit=50');
}

export function createQuiz(subjectId, documentId = null, questionCount = 5, language = null) {
  const body = { subject_id: subjectId, question_count: questionCount };
  if (documentId) body.document_id = documentId;
  if (language) body.language = language;
  return apiRequest('/quizzes', { method: 'POST', body, timeoutMs: 120_000 });
}

export function getQuiz(quizId) {
  return apiRequest(`/quizzes/${encodeURIComponent(quizId)}`);
}

export function deleteQuiz(quizId) {
  return apiRequest(`/quizzes/${encodeURIComponent(quizId)}`, { method: 'DELETE' });
}

export function startAttempt(quizId) {
  return apiRequest(`/quizzes/${encodeURIComponent(quizId)}/attempts`, {
    method: 'POST',
  });
}

export function submitAttempt(quizId, attemptId, answers) {
  return apiRequest(
    `/quizzes/${encodeURIComponent(quizId)}/attempts/${encodeURIComponent(attemptId)}/submit`,
    { method: 'POST', body: { answers } },
  );
}

export function listDecks() {
  return apiRequest('/decks?limit=50');
}

export function createDeck(subjectId, documentId = null, cardCount = 12, language = null) {
  const body = { subject_id: subjectId, card_count: cardCount };
  if (documentId) body.document_id = documentId;
  if (language) body.language = language;
  return apiRequest('/decks', { method: 'POST', body, timeoutMs: 120_000 });
}

export function getDeck(deckId) {
  return apiRequest(`/decks/${encodeURIComponent(deckId)}`);
}

export function deleteDeck(deckId) {
  return apiRequest(`/decks/${encodeURIComponent(deckId)}`, { method: 'DELETE' });
}

export function reviewSession(deckId, onlyUnlearned = false) {
  const query = new URLSearchParams({ only_unlearned: String(onlyUnlearned) });
  return apiRequest(`/decks/${encodeURIComponent(deckId)}/review?${query}`);
}

export function reviewCard(cardId, known) {
  return apiRequest(`/flashcards/${encodeURIComponent(cardId)}`, {
    method: 'PATCH',
    body: { known },
  });
}
