// Shared subject picker for notes / quizzes / flashcards generate flows.

import { listSubjects } from '../api/documents.js';
import { t } from '../i18n/index.js';
import { el } from './dom.js';

/**
 * Fill a <select> with the user's subjects and return the selected subject id.
 * @param {HTMLSelectElement} selectEl
 * @returns {Promise<string|null>}
 */
export async function populateSubjectSelect(selectEl) {
  const data = await listSubjects();
  const subjects = data.items || [];
  selectEl.replaceChildren(
    el('option', {
      attrs: { value: '' },
      text: t('study.pickSubject'),
    }),
    ...subjects.map((subject) =>
      el('option', {
        attrs: { value: subject.id },
        text: subject.name,
      }),
    ),
  );
  if (subjects.length === 1) {
    selectEl.value = subjects[0].id;
  }
  return selectEl.value || null;
}

/**
 * @param {HTMLSelectElement} selectEl
 * @returns {string|null}
 */
export function selectedSubjectId(selectEl) {
  const value = selectEl.value.trim();
  return value || null;
}
