// Dialog for generating notes, quizzes and flashcard decks: the user picks the subject, an
// optional document, the language to write in and (for quizzes and decks) how many items to
// create. While the model works, the submit button shows a spinner and a status line explains
// the wait.

import { listDocuments, listSubjects } from '../api/documents.js';
import { getLanguage, LANGUAGES, t } from '../i18n/index.js';
import { el, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

// Match the server limits (settings: study_quiz_question_min/max; schemas: card_count 4–40).
const COUNT_LIMITS = {
  quiz: { min: 3, max: 20, value: 5 },
  deck: { min: 4, max: 40, value: 12 },
};

// Remembered for the page's lifetime so a second "Generate" starts from the same subject.
let lastSubjectId = null;
// The output language picked last on this page; null until the user picks one.
let lastLanguage = null;

/**
 * @typedef {object} GenerateChoice
 * @property {string} subjectId
 * @property {string|null} documentId
 * @property {number|null} count - Questions or cards; null for notes.
 * @property {'en'|'ka'} language - Language the generated text is written in.
 */

/**
 * Create the dialog for one kind of study tool. It is added to the page once and reused.
 * @param {object} options
 * @param {'note'|'quiz'|'deck'} options.kind
 * @param {(choice: GenerateChoice) => Promise<void>} options.onGenerate - Creates the item and
 *   refreshes the page; a rejected promise keeps the dialog open and shows the error.
 * @returns {{ open: (preset?: {subjectId?: string|null, documentId?: string|null}) => Promise<void> }}
 */
export function createGenerateDialog({ kind, onGenerate }) {
  const id = `generate-${kind}`;
  const limits = COUNT_LIMITS[kind] ?? null;
  let busy = false;
  let documentsRequest = 0;

  const title = el('h2', { attrs: { id: `${id}-title` } });
  const intro = el('p', { className: 'text-body-sm text-muted' });

  const subjectLabel = el('label', { attrs: { for: `${id}-subject` } });
  const subjectSelect = el('select', { attrs: { id: `${id}-subject`, name: 'subject' } });

  const documentLabel = el('label', { attrs: { for: `${id}-document` } });
  const documentSelect = el('select', { attrs: { id: `${id}-document`, name: 'document' } });
  const scopeHint = el('p', { className: 'form-hint', attrs: { 'aria-live': 'polite' } });

  const languageLabel = el('span', {
    className: 'generate-dialog__label',
    attrs: { id: `${id}-language` },
  });
  const languageInputs = LANGUAGES.map(({ code }) =>
    el('input', { attrs: { type: 'radio', name: `${id}-language`, value: code } }),
  );
  const languageChoice = el(
    'div',
    {
      className: 'settings-choice generate-dialog__language',
      attrs: { role: 'radiogroup', 'aria-labelledby': `${id}-language` },
    },
    LANGUAGES.map(({ code, name }, index) =>
      el('label', { className: 'settings-choice__option' }, [
        languageInputs[index],
        el('span', { text: name, attrs: { lang: code } }),
      ]),
    ),
  );
  for (const input of languageInputs) {
    input.addEventListener('change', () => {
      if (input.checked) lastLanguage = input.value;
    });
  }

  const countLabel = limits ? el('label', { attrs: { for: `${id}-count` } }) : null;
  const countInput = limits
    ? el('input', {
        attrs: {
          id: `${id}-count`,
          name: 'count',
          type: 'number',
          inputmode: 'numeric',
          min: String(limits.min),
          max: String(limits.max),
          step: '1',
          value: String(limits.value),
          'aria-describedby': `${id}-count-hint`,
        },
      })
    : null;
  const countHint = limits
    ? el('p', { className: 'form-hint', attrs: { id: `${id}-count-hint` } })
    : null;

  const errorEl = el('p', { className: 'form-error', attrs: { role: 'alert' } });
  errorEl.hidden = true;
  const statusEl = el('p', { className: 'generate-dialog__status', attrs: { role: 'status' } });

  const submitButton = el('button', {
    className: 'button button--primary',
    attrs: { type: 'submit' },
  });
  const cancelButton = el('button', {
    className: 'button button--secondary',
    attrs: { type: 'button' },
    on: { click: () => dialog.close() },
  });

  const form = el('form', { className: 'modal__panel', attrs: { novalidate: '' } }, [
    el('div', { className: 'generate-dialog__heading' }, [title, intro]),
    el('div', { className: 'form-field' }, [subjectLabel, subjectSelect]),
    el('div', { className: 'form-field' }, [documentLabel, documentSelect, scopeHint]),
    el('div', { className: 'form-field' }, [languageLabel, languageChoice]),
    limits ? el('div', { className: 'form-field' }, [countLabel, countInput, countHint]) : null,
    errorEl,
    statusEl,
    el('div', { className: 'form-actions' }, [submitButton, cancelButton]),
  ]);
  const dialog = el(
    'dialog',
    { className: 'modal generate-dialog', attrs: { 'aria-labelledby': `${id}-title` } },
    [form],
  );
  document.body.append(dialog);

  // Escape must not close the dialog while the request runs: the result would be lost.
  dialog.addEventListener('cancel', (event) => {
    if (busy) event.preventDefault();
  });

  function showError(message) {
    errorEl.textContent = message;
    errorEl.hidden = !message;
  }

  function translate() {
    title.textContent = t(`generate.title.${kind}`);
    intro.textContent = t(`generate.intro.${kind}`);
    subjectLabel.textContent = t('generate.subject');
    documentLabel.textContent = t('generate.document');
    languageLabel.textContent = t('generate.language');
    submitButton.textContent = t('generate.submit');
    cancelButton.textContent = t('common.cancel');
    if (limits) {
      countLabel.textContent = t(`generate.count.${kind}`);
      countHint.textContent = t('generate.countHint', { min: limits.min, max: limits.max });
    }
  }

  function setFieldsDisabled(disabled) {
    subjectSelect.disabled = disabled;
    documentSelect.disabled = disabled;
    for (const input of languageInputs) input.disabled = disabled;
    if (countInput) countInput.disabled = disabled;
    cancelButton.disabled = disabled;
  }

  /** Show a hint with a link (e.g. to upload a file) and block generating. */
  function blockWith(message, linkText, href) {
    scopeHint.replaceChildren(
      el('span', { text: `${message} ` }),
      el('a', { attrs: { href }, text: linkText }),
    );
    submitButton.disabled = true;
  }

  async function loadDocuments(preferredDocumentId = null) {
    const subjectId = subjectSelect.value;
    const request = ++documentsRequest;
    documentSelect.replaceChildren(
      el('option', { attrs: { value: '' }, text: t('common.loading') }),
    );
    documentSelect.disabled = true;
    submitButton.disabled = true;
    scopeHint.replaceChildren();
    showError('');
    try {
      const documents = (await listDocuments(subjectId)).items;
      if (request !== documentsRequest) return; // the user picked another subject meanwhile
      const ready = documents.filter((document) => document.status === 'ready');
      if (!ready.length) {
        documentSelect.replaceChildren(
          el('option', { attrs: { value: '' }, text: t('generate.noDocuments') }),
        );
        blockWith(
          t('generate.noReadyDocuments'),
          t('generate.uploadFile'),
          `/subject.html?id=${encodeURIComponent(subjectId)}`,
        );
        return;
      }
      documentSelect.replaceChildren(
        el('option', {
          attrs: { value: '' },
          text: t('generate.allDocuments', { count: ready.length }),
        }),
        ...ready.map((document) =>
          el('option', { attrs: { value: document.id }, text: document.original_filename }),
        ),
      );
      if (preferredDocumentId && ready.some((document) => document.id === preferredDocumentId)) {
        documentSelect.value = preferredDocumentId;
      }
      documentSelect.disabled = false;
      submitButton.disabled = false;
      const waiting = documents.length - ready.length;
      if (waiting > 0) {
        scopeHint.textContent = t('generate.someNotReady', { count: waiting });
      }
    } catch (error) {
      if (request === documentsRequest) showError(errorMessage(error));
    }
  }

  subjectSelect.addEventListener('change', () => {
    lastSubjectId = subjectSelect.value;
    void loadDocuments();
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (busy) return;
    showError('');
    let count = null;
    if (limits) {
      count = Number(countInput.value);
      if (!Number.isInteger(count) || count < limits.min || count > limits.max) {
        showError(t('generate.countRange', { min: limits.min, max: limits.max }));
        countInput.focus();
        return;
      }
    }
    busy = true;
    setBusy(submitButton, true);
    setFieldsDisabled(true);
    statusEl.textContent = t('generate.working');
    try {
      await onGenerate({
        subjectId: subjectSelect.value,
        documentId: documentSelect.value || null,
        count,
        language: languageInputs.find((input) => input.checked)?.value ?? getLanguage(),
      });
      busy = false;
      dialog.close();
    } catch (error) {
      showError(errorMessage(error));
    } finally {
      busy = false;
      setBusy(submitButton, false);
      setFieldsDisabled(false);
      statusEl.textContent = '';
    }
  });

  async function open({ subjectId = null, documentId = null } = {}) {
    translate();
    const language = lastLanguage ?? getLanguage();
    for (const input of languageInputs) input.checked = input.value === language;
    showError('');
    statusEl.textContent = '';
    scopeHint.replaceChildren();
    subjectSelect.replaceChildren();
    documentSelect.replaceChildren();
    submitButton.disabled = true;
    dialog.showModal();
    try {
      const subjects = (await listSubjects()).items;
      if (!subjects.length) {
        subjectSelect.disabled = true;
        documentSelect.disabled = true;
        blockWith(t('generate.noSubjects'), t('generate.createSubject'), '/subjects.html');
        return;
      }
      subjectSelect.disabled = false;
      subjectSelect.replaceChildren(
        ...subjects.map((subject) =>
          el('option', { attrs: { value: subject.id }, text: subject.name }),
        ),
      );
      const wanted = subjectId ?? lastSubjectId;
      if (wanted && subjects.some((subject) => subject.id === wanted)) {
        subjectSelect.value = wanted;
      }
      subjectSelect.focus();
      await loadDocuments(documentId);
    } catch (error) {
      showError(errorMessage(error));
    }
  }

  return { open };
}

/**
 * Open the dialog when the page was reached from a document's study buttons
 * (``?generate=1&subject=…&document=…``), with that subject and document chosen.
 * @param {{ open: (preset?: object) => Promise<void> }} dialog
 */
export function openFromLink(dialog) {
  const params = new URLSearchParams(window.location.search);
  if (params.get('generate') !== '1') return;
  window.history.replaceState(null, '', window.location.pathname);
  void dialog.open({ subjectId: params.get('subject'), documentId: params.get('document') });
}
