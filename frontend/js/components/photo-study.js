// "Study from photos": the student takes or picks photos of textbook pages or notes, GiLu reads
// them into a new document of a subject, waits until it is indexed and then makes notes, a quiz
// and flashcards from it. Each step shows its own state, so a failed step does not hide the rest.

import { createDocumentFromPhotos, getDocument, listSubjects } from '../api/documents.js';
import { createDeck, createNote, createQuiz } from '../api/study.js';
import { getLanguage, t } from '../i18n/index.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

const PHOTOS_MAX = 6;
const PHOTO_MAX_BYTES = 10 * 1024 * 1024;
const QUIZ_QUESTIONS = 10;
const DECK_CARDS = 12;
const POLL_MS = 2000;
const POLL_LIMIT_MS = 4 * 60 * 1000;

let dialogApi = null;

/**
 * Open the dialog (created once per page).
 * @param {{ subjectId?: string|null, onDone?: () => void }} [options]
 */
export function openPhotoStudy(options = {}) {
  dialogApi ??= createDialog();
  return dialogApi.open(options);
}

function createDialog() {
  let photos = [];
  let previews = [];
  let busy = false;
  let fixedSubjectId = null;
  let onDone = null;

  const title = el('h2', { attrs: { id: 'photo-study-title' } });
  const intro = el('p', { className: 'text-body-sm text-muted' });

  const subjectLabel = el('label', { attrs: { for: 'photo-study-subject' } });
  const subjectSelect = el('select', { attrs: { id: 'photo-study-subject' } });
  const subjectField = el('div', { className: 'form-field' }, [subjectLabel, subjectSelect]);

  const fileInput = el('input', {
    className: 'visually-hidden',
    attrs: { type: 'file', accept: 'image/*', multiple: '', tabindex: '-1', 'aria-hidden': 'true' },
  });
  const pickLabel = el('span');
  const pickButton = el(
    'button',
    {
      className: 'photo-study__pick',
      attrs: { type: 'button' },
      on: { click: () => fileInput.click() },
    },
    [icon('photo_camera'), pickLabel],
  );
  const grid = el('div', { className: 'photo-study__grid' });
  const photoHint = el('p', { className: 'form-hint' });

  const makeLabel = el('span', {
    className: 'generate-dialog__label',
    attrs: { id: 'photo-study-make' },
  });
  const makeBoxes = {
    note: el('input', { attrs: { type: 'checkbox', checked: '' } }),
    quiz: el('input', { attrs: { type: 'checkbox', checked: '' } }),
    deck: el('input', { attrs: { type: 'checkbox', checked: '' } }),
  };
  const makeNames = { note: el('span'), quiz: el('span'), deck: el('span') };
  const makeChoice = el(
    'div',
    {
      className: 'photo-study__make',
      attrs: { role: 'group', 'aria-labelledby': 'photo-study-make' },
    },
    Object.keys(makeBoxes).map((key) =>
      el('label', { className: 'photo-study__chip' }, [
        makeBoxes[key],
        icon({ note: 'description', quiz: 'quiz', deck: 'style' }[key], 'icon--sm'),
        makeNames[key],
      ]),
    ),
  );

  const errorEl = el('p', { className: 'form-error', attrs: { role: 'alert' } });
  errorEl.hidden = true;
  const steps = el('ol', { className: 'photo-study__steps', attrs: { 'aria-live': 'polite' } });
  steps.hidden = true;
  const results = el('div', { className: 'photo-study__results' });
  results.hidden = true;

  const submitButton = el('button', {
    className: 'button button--primary',
    attrs: { type: 'submit' },
  });
  const cancelButton = el('button', {
    className: 'button button--secondary',
    attrs: { type: 'button' },
    on: { click: () => dialog.close() },
  });
  const setupParts = el('div', { className: 'photo-study__setup' }, [
    subjectField,
    el('div', { className: 'form-field' }, [pickButton, fileInput, grid, photoHint]),
    el('div', { className: 'form-field' }, [makeLabel, makeChoice]),
  ]);

  const form = el('form', { className: 'modal__panel photo-study', attrs: { novalidate: '' } }, [
    el('div', { className: 'generate-dialog__heading' }, [title, intro]),
    setupParts,
    steps,
    results,
    errorEl,
    el('div', { className: 'form-actions' }, [submitButton, cancelButton]),
  ]);
  const dialog = el(
    'dialog',
    {
      className: 'modal generate-dialog photo-study-dialog',
      attrs: { 'aria-labelledby': 'photo-study-title' },
    },
    [form],
  );
  document.body.append(dialog);
  dialog.addEventListener('cancel', (event) => {
    if (busy) event.preventDefault();
  });
  dialog.addEventListener('close', () => {
    if (!steps.hidden) onDone?.();
    reset();
  });

  function showError(message) {
    errorEl.textContent = message;
    errorEl.hidden = !message;
  }

  function translate() {
    title.textContent = t('photoStudy.title');
    intro.textContent = t('photoStudy.intro');
    subjectLabel.textContent = t('generate.subject');
    pickLabel.textContent = t('photoStudy.pick');
    photoHint.textContent = t('photoStudy.hint', { max: PHOTOS_MAX });
    makeLabel.textContent = t('photoStudy.make');
    makeNames.note.textContent = t('photoStudy.makeNotes');
    makeNames.quiz.textContent = t('photoStudy.makeQuiz');
    makeNames.deck.textContent = t('photoStudy.makeDeck');
    cancelButton.textContent = steps.hidden ? t('common.cancel') : t('photoStudy.close');
    submitButton.textContent = t('photoStudy.submit');
  }

  function drawPhotos() {
    for (const url of previews) URL.revokeObjectURL(url);
    previews = photos.map((file) => URL.createObjectURL(file));
    grid.replaceChildren(
      ...photos.map((file, index) =>
        el('figure', { className: 'photo-study__thumb' }, [
          el('img', { attrs: { src: previews[index], alt: file.name } }),
          el(
            'button',
            {
              className: 'photo-study__remove',
              attrs: {
                type: 'button',
                'aria-label': t('photoStudy.remove'),
                title: t('photoStudy.remove'),
              },
              on: {
                click: () => {
                  photos.splice(index, 1);
                  drawPhotos();
                },
              },
            },
            [icon('close', 'icon--sm')],
          ),
        ]),
      ),
    );
    grid.hidden = photos.length === 0;
    pickButton.hidden = photos.length >= PHOTOS_MAX;
  }

  fileInput.addEventListener('change', () => {
    showError('');
    const picked = [...(fileInput.files ?? [])];
    fileInput.value = '';
    for (const file of picked) {
      if (!file.type.startsWith('image/')) continue;
      if (file.size > PHOTO_MAX_BYTES) {
        showError(t('error.reason.attachment_too_large'));
        continue;
      }
      if (photos.length >= PHOTOS_MAX) {
        showError(t('photoStudy.tooMany', { max: PHOTOS_MAX }));
        break;
      }
      photos.push(file);
    }
    drawPhotos();
  });

  function reset() {
    busy = false;
    photos = [];
    drawPhotos();
    showError('');
    steps.hidden = true;
    steps.replaceChildren();
    results.hidden = true;
    results.replaceChildren();
    setupParts.hidden = false;
    submitButton.hidden = false;
    setBusy(submitButton, false);
    cancelButton.disabled = false;
    translate();
  }

  /** One line of the progress list; returns setters for its state. */
  function step(text) {
    const mark = el('span', { className: 'photo-study__mark' });
    const detail = el('span', { className: 'photo-study__detail' });
    const item = el('li', { className: 'photo-study__step is-waiting' }, [
      mark,
      el('span', { className: 'photo-study__text' }, [el('span', { text }), detail]),
    ]);
    steps.append(item);
    const set = (state, message = '') => {
      item.className = `photo-study__step is-${state}`;
      mark.replaceChildren(
        state === 'done'
          ? icon('check', 'icon--sm')
          : state === 'failed'
            ? icon('close', 'icon--sm')
            : '',
      );
      detail.textContent = message;
    };
    return {
      run: () => set('running'),
      done: () => set('done'),
      fail: (message) => set('failed', message),
    };
  }

  async function waitUntilReady(documentId) {
    const started = Date.now();
    for (;;) {
      const document = await getDocument(documentId);
      if (document.status === 'ready') return;
      if (document.status === 'failed')
        throw new Error(document.error_message || t('error.generic'));
      if (Date.now() - started > POLL_LIMIT_MS) throw new Error(t('photoStudy.slow'));
      await new Promise((resolve) => window.setTimeout(resolve, POLL_MS));
    }
  }

  function resultLink(href, iconName, text) {
    return el('a', { className: 'photo-study__result', attrs: { href } }, [
      icon(iconName),
      el('span', { text }),
      icon('arrow_forward', 'icon--sm'),
    ]);
  }

  async function run(subjectId) {
    busy = true;
    setupParts.hidden = true;
    submitButton.hidden = true;
    cancelButton.disabled = true;
    steps.hidden = false;
    const language = getLanguage();
    const wanted = Object.keys(makeBoxes).filter((key) => makeBoxes[key].checked);
    const reading = step(t('photoStudy.stepRead', { count: photos.length }));
    const indexing = step(t('photoStudy.stepSave'));
    const makers = Object.fromEntries(
      wanted.map((key) => [key, step(t(`photoStudy.step.${key}`))]),
    );
    const links = [];
    try {
      reading.run();
      const document = await createDocumentFromPhotos(subjectId, photos);
      reading.done();
      indexing.run();
      await waitUntilReady(document.id);
      indexing.done();
      links.push(
        resultLink(
          `/subject.html?id=${encodeURIComponent(subjectId)}`,
          'folder_open',
          document.original_filename,
        ),
      );
      for (const key of wanted) {
        makers[key].run();
        try {
          if (key === 'note') {
            const note = await createNote(subjectId, document.id, language);
            links.push(
              resultLink(
                `/notes.html?id=${encodeURIComponent(note.id)}`,
                'description',
                t('photoStudy.openNotes'),
              ),
            );
          } else if (key === 'quiz') {
            const quiz = await createQuiz(subjectId, document.id, QUIZ_QUESTIONS, language);
            links.push(
              resultLink(
                `/quizzes.html?id=${encodeURIComponent(quiz.id)}`,
                'quiz',
                t('photoStudy.openQuiz'),
              ),
            );
          } else {
            const deck = await createDeck(subjectId, document.id, DECK_CARDS, language);
            links.push(
              resultLink(
                `/flashcards.html?id=${encodeURIComponent(deck.id)}`,
                'style',
                t('photoStudy.openDeck'),
              ),
            );
          }
          makers[key].done();
        } catch (error) {
          makers[key].fail(errorMessage(error));
        }
      }
    } catch (error) {
      const failed = [reading, indexing].find((_, index) =>
        steps.children[index]?.classList.contains('is-running'),
      );
      (failed ?? reading).fail(errorMessage(error));
      for (const key of wanted) makers[key].fail('');
    } finally {
      busy = false;
      cancelButton.disabled = false;
      translate();
      if (links.length) {
        results.replaceChildren(
          el('p', { className: 'photo-study__ready', text: t('photoStudy.ready') }),
          ...links,
        );
        results.hidden = false;
      }
    }
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (busy) return;
    const subjectId = fixedSubjectId ?? subjectSelect.value;
    if (!subjectId) return showError(t('photoStudy.needSubject'));
    if (!photos.length) return showError(t('photoStudy.needPhotos'));
    if (!Object.values(makeBoxes).some((box) => box.checked))
      return showError(t('photoStudy.needMake'));
    showError('');
    void run(subjectId);
  });

  document.addEventListener('app:languagechange', translate);

  return {
    async open({ subjectId = null, onDone: done = null } = {}) {
      fixedSubjectId = subjectId;
      onDone = done;
      reset();
      subjectField.hidden = Boolean(subjectId);
      if (!subjectId) {
        try {
          const data = await listSubjects();
          const items = data.items ?? data;
          subjectSelect.replaceChildren(
            ...items.map((subject) =>
              el('option', { attrs: { value: subject.id }, text: subject.name }),
            ),
          );
          if (!items.length) showError(t('photoStudy.noSubjects'));
        } catch (error) {
          showError(errorMessage(error));
        }
      }
      dialog.showModal();
    },
  };
}
