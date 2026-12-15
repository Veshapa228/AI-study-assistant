// Taking a Georgian national exam test: the real test opens from naec.ge beside GiLu's answer
// sheet (or, for a similar test, the AI's tasks are shown here). Answers are kept in the browser
// until they are handed in; then the choices are checked against the official key and the AI
// grades the written answers.

import { requireAuth } from '../api/auth.js';
import {
  addNationalPhoto,
  deleteNationalPhoto,
  getNationalAttempt,
  startNationalExam,
  submitNationalAttempt,
} from '../api/national-exams.js';
import { mountAppShell } from '../components/app-shell.js';
import { confirmAction } from '../components/confirm-dialog.js';
import { scoreClass } from '../components/national-exams.js';
import { attemptHref, attemptTitle } from '../components/national-labels.js';
import { getLanguage, t } from '../i18n/index.js';
import { el, emptyState, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

const root = document.getElementById('national-exam');
const BACK_HREF = '/exams.html#national-exams';
const WARN_SECONDS = 5 * 60;

let attempt = null;
let answers = {};
let timerId = null;
let submitting = false;
let mistakesOnly = false;

const storageKey = () => `gilu.national.${attempt.id}`;

function loadAnswers() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey()) ?? '{}');
    return saved && typeof saved === 'object' ? saved : {};
  } catch {
    return {};
  }
}

function saveAnswers() {
  try {
    localStorage.setItem(storageKey(), JSON.stringify(answers));
  } catch {
    // Storage full or blocked: the answers stay on the page.
  }
}

function deadline() {
  if (!attempt.time_limit_minutes) return null;
  return new Date(attempt.created_at).getTime() + attempt.time_limit_minutes * 60_000;
}

function formatClock(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const pad = (n) => String(n).padStart(2, '0');
  return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${pad(m)}:${pad(s % 60)}`;
}

function photosOf(number) {
  return (attempt.photos ?? []).filter((photo) => photo.number === number);
}

function answeredCount() {
  return attempt.questions.filter(
    (q) => (answers[q.number] ?? '').trim() || photosOf(q.number).length,
  ).length;
}

function kindTag() {
  const real = attempt.kind === 'official';
  return el('span', { className: `ne-tag${real ? '' : ' ne-tag--similar'}` }, [
    icon(real ? 'verified_user' : 'auto_awesome', 'icon--sm'),
    el('span', { text: t(real ? 'national.kindReal' : 'national.kindSimilar') }),
  ]);
}

// ---- Taking the test --------------------------------------------------------------------------

function choiceButtons(question, { withText = false } = {}) {
  const group = el('div', {
    className: `ne-choices${withText ? ' ne-choices--text' : ''}`,
    attrs: {
      role: 'radiogroup',
      'aria-label': t('national.taskLabel', { number: question.number }),
    },
  });
  const draw = () => {
    group.replaceChildren(
      ...question.options.map((letter, index) => {
        const selected = answers[question.number] === letter;
        return el(
          'button',
          {
            className: `ne-choice${selected ? ' is-selected' : ''}`,
            attrs: { type: 'button', role: 'radio', 'aria-checked': String(selected) },
            on: {
              click: () => {
                answers[question.number] = selected ? '' : letter;
                saveAnswers();
                draw();
                updateProgress();
              },
            },
          },
          [
            el('span', { className: 'ne-choice__letter', text: letter }),
            withText && question.choices
              ? el('span', { className: 'ne-choice__text', text: question.choices[index] })
              : null,
          ],
        );
      }),
    );
  };
  draw();
  return group;
}

// ---- Photos of handwritten work ---------------------------------------------------------------

const PHOTOS_PER_TASK = 3;
const PHOTO_MAX_SIDE = 2000;

/** Phone photos are large: send a JPEG at most 2000px on its longest side. */
async function shrinkPhoto(file) {
  if (!/^image\/(jpeg|png|webp|heic|heif)$/.test(file.type) && file.type !== '') return file;
  try {
    const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const scale = Math.min(1, PHOTO_MAX_SIDE / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.85));
    return blob ? new File([blob], 'answer.jpg', { type: 'image/jpeg' }) : file;
  } catch {
    return file; // the server checks the type and size
  }
}

function photoBox(question) {
  const list = el('ul', { className: 'ne-photos__list' });
  const error = el('p', { className: 'form-error ne-photos__error', attrs: { role: 'alert' } });
  error.hidden = true;
  const input = el('input', {
    className: 'visually-hidden',
    attrs: { type: 'file', accept: 'image/*', tabindex: '-1', 'aria-hidden': 'true' },
  });
  const add = el(
    'button',
    { className: 'button button--secondary button--sm', attrs: { type: 'button' } },
    [icon('photo_camera', 'icon--sm'), el('span', { text: t('national.addPhoto') })],
  );
  add.addEventListener('click', () => input.click());

  const draw = () => {
    const photos = photosOf(question.number);
    list.replaceChildren(
      ...photos.map((photo, index) => {
        const remove = el(
          'button',
          {
            className: 'ne-photo__remove',
            attrs: { type: 'button', 'aria-label': t('national.removePhoto') },
          },
          [icon('close', 'icon--sm')],
        );
        remove.addEventListener('click', async () => {
          remove.disabled = true;
          try {
            await deleteNationalPhoto(attempt.id, photo.id);
            attempt.photos = attempt.photos.filter((p) => p.id !== photo.id);
            draw();
            updateProgress();
          } catch (err) {
            remove.disabled = false;
            error.textContent = errorMessage(err);
            error.hidden = false;
          }
        });
        return el('li', { className: 'ne-photo' }, [
          el('a', { attrs: { href: photo.url, target: '_blank', rel: 'noopener' } }, [
            el('img', {
              attrs: {
                src: photo.url,
                alt: t('national.photoAlt', { number: question.number, index: index + 1 }),
                loading: 'lazy',
              },
            }),
          ]),
          remove,
        ]);
      }),
    );
    add.hidden = photos.length >= PHOTOS_PER_TASK;
  };

  input.addEventListener('change', async () => {
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    error.hidden = true;
    setBusy(add, true);
    try {
      const photo = await addNationalPhoto(attempt.id, question.number, await shrinkPhoto(file));
      attempt.photos = [...(attempt.photos ?? []), photo];
      draw();
      updateProgress();
    } catch (err) {
      error.textContent = errorMessage(err);
      error.hidden = false;
    } finally {
      setBusy(add, false);
    }
  });
  draw();
  return el('div', { className: 'ne-photos' }, [
    list,
    el('div', { className: 'ne-photos__actions' }, [
      add,
      el('span', { className: 'ne-photos__hint', text: t('national.photoHint') }),
    ]),
    input,
    error,
  ]);
}

function openAnswer(question) {
  const id = `ne-answer-${question.number}`;
  const field = el('textarea', {
    className: 'ne-open__input',
    attrs: {
      id,
      rows: '4',
      maxlength: '6000',
      placeholder: t('national.writePlaceholder'),
    },
    on: {
      input: (event) => {
        answers[question.number] = event.target.value;
        saveAnswers();
        updateProgress();
      },
    },
  });
  field.value = answers[question.number] ?? '';
  return { id, field, photos: photoBox(question) };
}

function pointsLabel(points) {
  return t('national.points', { count: points });
}

function officialSheet() {
  const choices = attempt.questions.filter((q) => q.kind === 'choice');
  const written = attempt.questions.filter((q) => q.kind !== 'choice');
  return el('section', { className: 'ne-sheet', attrs: { 'aria-label': t('national.sheet') } }, [
    choices.length
      ? el('div', { className: 'ne-sheet__group' }, [
          el('h2', { className: 'ne-sheet__title', text: t('national.choiceTasks') }),
          el(
            'ol',
            { className: 'ne-rows' },
            choices.map((q) =>
              el('li', { className: 'ne-row' }, [
                el('span', { className: 'ne-row__number', text: q.number }),
                choiceButtons(q),
              ]),
            ),
          ),
        ])
      : null,
    written.length
      ? el('div', { className: 'ne-sheet__group' }, [
          el('h2', { className: 'ne-sheet__title', text: t('national.writtenTasks') }),
          el('p', { className: 'ne-sheet__hint', text: t('national.writtenHint') }),
          ...written.map((q) => {
            const { id, field, photos } = openAnswer(q);
            return el('div', { className: 'ne-open' }, [
              el('label', { className: 'ne-open__label', attrs: { for: id } }, [
                el('strong', { text: t('national.taskLabel', { number: q.number }) }),
                el('span', { text: pointsLabel(q.points) }),
              ]),
              field,
              photos,
            ]);
          }),
        ])
      : null,
  ]);
}

function generatedSheet() {
  return el(
    'section',
    { className: 'ne-sheet ne-sheet--questions', attrs: { 'aria-label': t('national.sheet') } },
    [
      el(
        'ol',
        { className: 'ne-questions' },
        attempt.questions.map((q) => {
          const head = el('div', { className: 'ne-question__head' }, [
            el('span', { className: 'ne-row__number', text: q.number }),
            el('span', { className: 'ne-question__points', text: pointsLabel(q.points) }),
          ]);
          if (q.kind === 'choice') {
            return el('li', { className: 'ne-question' }, [
              head,
              el('p', { className: 'ne-question__text', text: q.text }),
              choiceButtons(q, { withText: true }),
            ]);
          }
          const { id, field, photos } = openAnswer(q);
          return el('li', { className: 'ne-question' }, [
            head,
            el('label', { className: 'ne-question__text', attrs: { for: id }, text: q.text }),
            field,
            photos,
          ]);
        }),
      ),
    ],
  );
}

// Google's document viewer shows the PDF from naec.ge as page images, which works on phones
// (their browsers cannot show a PDF inside a page). The file still comes from naec.ge itself.
const VIEWER_WAIT_MS = 5000;
const VIEWER_RETRIES = 4;

function viewerUrl(url) {
  return `https://docs.google.com/viewer?embedded=true&url=${encodeURIComponent(url)}`;
}

function paperPanel() {
  const openLink = el(
    'a',
    {
      className: 'button button--secondary button--sm ne-paper__open-link',
      attrs: {
        href: attempt.test_url,
        target: '_blank',
        rel: 'noopener noreferrer',
        title: t('national.openTest'),
      },
    },
    [icon('open_in_new', 'icon--sm'), el('span', { text: t('national.openTest') })],
  );
  const audio = attempt.audio_url
    ? el('div', { className: 'ne-audio' }, [
        el('span', { className: 'ne-audio__label' }, [
          icon('headphones', 'icon--sm'),
          el('span', { text: t('national.audio') }),
        ]),
        el('audio', {
          attrs: { controls: '', preload: 'none', src: attempt.audio_url },
        }),
      ])
    : null;
  // Wide screens with a PDF viewer show naec.ge's file directly; phones get Google's viewer.
  const native =
    navigator.pdfViewerEnabled !== false && window.matchMedia('(min-width: 900px)').matches;
  const src = native ? `${attempt.test_url}#view=FitH` : viewerUrl(attempt.test_url);
  const frame = el('iframe', {
    className: 'ne-paper__frame',
    attrs: { src, title: t('national.test'), referrerpolicy: 'no-referrer' },
  });
  // When Google's viewer fails it can send the frame to the PDF itself, which a phone then
  // downloads; the sandbox lets the viewer run but not start downloads (a retry follows).
  if (!native) frame.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-popups');
  const reload = el(
    'button',
    {
      className: 'icon-button icon-button--sm',
      attrs: {
        type: 'button',
        'aria-label': t('national.reloadTest'),
        title: t('national.reloadTest'),
      },
    },
    [icon('refresh', 'icon--sm')],
  );
  let requestedAt = Date.now();
  const load = () => {
    frame.src = 'about:blank';
    window.setTimeout(() => {
      requestedAt = Date.now();
      frame.src = src;
    }, 50);
  };
  reload.addEventListener('click', load);
  // Google's viewer sometimes answers with nothing, and the frame then never reports loading:
  // try again a few times before leaving it to the reload button.
  if (!native) {
    let loaded = false;
    let tries = 0;
    frame.addEventListener('load', () => {
      // A late load event of the blank page in between does not count.
      if (frame.src !== 'about:blank' && Date.now() - requestedAt > 150) loaded = true;
    });
    const check = () => {
      if (loaded || !frame.isConnected || tries >= VIEWER_RETRIES) return;
      tries += 1;
      load();
      window.setTimeout(check, VIEWER_WAIT_MS);
    };
    window.setTimeout(check, VIEWER_WAIT_MS);
  }
  const expand = el(
    'button',
    {
      className: 'icon-button icon-button--sm',
      attrs: {
        type: 'button',
        'aria-label': t('national.fullScreen'),
        title: t('national.fullScreen'),
      },
    },
    [icon('open_in_full', 'icon--sm')],
  );
  expand.addEventListener('click', () => setFullScreen(true));
  return el(
    'section',
    { className: 'ne-paper', attrs: { 'aria-label': t('national.test') } },
    [
      el('div', { className: 'ne-paper__bar' }, [
        el('span', { className: 'ne-paper__source' }, [
          icon('description', 'icon--sm'),
          el('span', { text: t('national.fromNaec') }),
        ]),
        el(
          'div',
          { className: 'ne-paper__actions' },
          native ? [openLink] : [reload, expand, openLink],
        ),
      ]),
      audio,
      frame,
      native ? null : el('p', { className: 'ne-paper__hint', text: t('national.viewerHint') }),
    ].filter(Boolean),
  );
}

// Phones: a dock at the bottom switches between the test and the answer sheet. In full
// screen the test fills the screen and the dock also shows the time and a way back.
let dockEl = null;
let dockClockEl = null;
let answersCountEls = [];
let selectTab = null;

function setFullScreen(on, { fromHistory = false } = {}) {
  const now = document.body.classList.contains('ne-full');
  if (on === now) return;
  if (on) {
    selectTab?.('test');
    // The phone's back gesture leaves full screen instead of the page.
    history.pushState({ neFull: true }, '');
  } else if (!fromHistory && history.state?.neFull) {
    history.back();
    return;
  }
  document.body.classList.toggle('ne-full', on);
  window.scrollTo({ top: 0 });
}

window.addEventListener('popstate', () => setFullScreen(false, { fromHistory: true }));

function phoneDock(layout) {
  const make = (tab, iconName, label, extra = null) => {
    const button = el(
      'button',
      {
        className: 'ne-tabs__tab',
        attrs: { type: 'button', role: 'tab', 'data-tab': tab },
      },
      [
        icon(iconName, 'icon--sm'),
        el('span', { className: 'ne-tabs__label', text: label }),
        extra,
      ].filter(Boolean),
    );
    button.addEventListener('click', () => selectTab(tab));
    return button;
  };
  answersCountEls = [el('span', { className: 'ne-tabs__count' })];
  const tabs = [
    make('test', 'description', t('national.tabTest')),
    make('answers', 'edit', t('national.tabAnswers'), answersCountEls[0]),
  ];
  const tablist = el(
    'div',
    { className: 'ne-tabs', attrs: { role: 'tablist', 'aria-label': t('national.test') } },
    tabs,
  );
  selectTab = (tab) => {
    if (layout.dataset.tab === tab) return;
    layout.dataset.tab = tab;
    tablist.dataset.active = tab;
    for (const button of tabs) {
      const on = button.dataset.tab === tab;
      button.classList.toggle('is-active', on);
      button.setAttribute('aria-selected', String(on));
    }
    window.scrollTo({ top: 0 });
    layout.querySelector('.ne-sheet')?.scrollTo({ top: 0 });
  };
  selectTab('test');
  dockClockEl = deadline()
    ? el('span', { className: 'ne-dock__clock', attrs: { 'aria-hidden': 'true' } }, [
        icon('timer', 'icon--sm'),
        el('span', { text: '' }),
      ])
    : null;
  const exit = el(
    'button',
    {
      className: 'ne-dock__exit',
      attrs: {
        type: 'button',
        'aria-label': t('national.exitFullScreen'),
        title: t('national.exitFullScreen'),
      },
    },
    [icon('close_fullscreen', 'icon--sm')],
  );
  exit.addEventListener('click', () => setFullScreen(false));
  return el('div', { className: 'ne-dock' }, [dockClockEl, tablist, exit].filter(Boolean));
}

let progressEl = null;
let clockEl = null;

function updateProgress() {
  if (!progressEl) return;
  const total = attempt.questions.length;
  const done = answeredCount();
  progressEl.textContent = t('national.answered', { done, total });
  for (const count of answersCountEls) count.textContent = `${done}/${total}`;
  progressEl.style.setProperty('--progress', `${Math.round((100 * done) / total)}%`);
}

function tick() {
  const end = deadline();
  if (!end || !clockEl) return;
  const left = (end - Date.now()) / 1000;
  for (const clock of [clockEl, dockClockEl].filter(Boolean)) {
    clock.querySelector('span').textContent = formatClock(left);
    clock.classList.toggle('is-warning', left <= WARN_SECONDS && left > 0);
    clock.classList.toggle('is-over', left <= 0);
  }
  if (left <= 0) {
    clearInterval(timerId);
    timerId = null;
    void submit({ timeUp: true });
  }
}

function renderTaking() {
  answers = loadAnswers();
  // While a test is taken the app's top bar is hidden; the back arrow leaves the test.
  document.body.classList.add('ne-focus');
  const submitButton = el(
    'button',
    { className: 'button button--primary', attrs: { type: 'button' } },
    [icon('check', 'icon--sm'), el('span', { text: t('national.submit') })],
  );
  submitButton.addEventListener('click', () => void submit({ button: submitButton }));
  progressEl = el('span', { className: 'ne-bar__progress' });
  clockEl = deadline()
    ? el('span', { className: 'ne-bar__clock', attrs: { role: 'timer' } }, [
        icon('timer', 'icon--sm'),
        el('span', { text: '' }),
      ])
    : null;
  const bar = el('div', { className: 'ne-bar' }, [
    el(
      'a',
      {
        className: 'icon-button ne-bar__back',
        attrs: { href: BACK_HREF, 'aria-label': t('national.back') },
      },
      [icon('arrow_back')],
    ),
    el('div', { className: 'ne-bar__title' }, [
      el('h1', { text: attemptTitle(attempt) }),
      el('div', { className: 'ne-bar__meta' }, [kindTag(), progressEl]),
    ]),
    clockEl,
    submitButton,
  ]);
  const official = attempt.kind === 'official';
  const layout = el('div', { className: `ne-layout${official ? ' ne-layout--split' : ''}` }, [
    ...[official ? paperPanel() : null, official ? officialSheet() : generatedSheet()].filter(
      Boolean,
    ),
  ]);
  root.replaceChildren(
    bar,
    el('p', { className: 'form-error ne-error', attrs: { role: 'alert' } }),
    layout,
  );
  // On the body: the page's fade-in transform would otherwise stop it staying in place.
  dockEl?.remove();
  dockClockEl = null;
  answersCountEls = [];
  dockEl = official ? phoneDock(layout) : null;
  if (dockEl) document.body.append(dockEl);
  root.querySelector('.ne-error').hidden = true;
  updateProgress();
  if (clockEl) {
    const end = deadline();
    if (end - Date.now() > 0) {
      tick();
      timerId = setInterval(tick, 1000);
    } else {
      for (const clock of [clockEl, dockClockEl].filter(Boolean)) {
        clock.querySelector('span').textContent = t('national.timeUp');
        clock.classList.add('is-over');
      }
    }
  }
}

async function submit({ button = null, timeUp = false } = {}) {
  if (submitting) return;
  const missing = attempt.questions.length - answeredCount();
  if (!timeUp) {
    const message = missing
      ? t('national.submitMissing', { count: missing })
      : t('national.submitConfirm');
    const ok = await confirmAction(message, {
      confirmLabel: t('national.submit'),
      danger: false,
      title: t('national.submitTitle'),
    });
    if (!ok) return;
  }
  submitting = true;
  if (button) setBusy(button, true);
  if (timerId) clearInterval(timerId);
  timerId = null;
  const grading = el('div', { className: 'ne-grading', attrs: { role: 'status' } }, [
    el('span', { className: 'ne-grading__spinner', attrs: { 'aria-hidden': 'true' } }),
    el('strong', { text: t(timeUp ? 'national.timeUpGrading' : 'national.grading') }),
    el('span', { className: 'text-muted', text: t('national.gradingHint') }),
  ]);
  root.append(grading);
  try {
    const clean = Object.fromEntries(
      Object.entries(answers).filter(([, value]) => String(value).trim()),
    );
    attempt = await submitNationalAttempt(attempt.id, clean, getLanguage());
    try {
      localStorage.removeItem(storageKey());
    } catch {
      // ignore
    }
    renderResults();
    window.scrollTo({ top: 0 });
  } catch (error) {
    grading.remove();
    const errorEl = root.querySelector('.ne-error');
    errorEl.textContent = errorMessage(error);
    errorEl.hidden = false;
    if (button) setBusy(button, false);
  } finally {
    submitting = false;
  }
}

// ---- Results ----------------------------------------------------------------------------------

function resultMessage(value) {
  if (value >= 85) return t('national.resultGreat');
  if (value >= 60) return t('national.resultGood');
  if (value >= 35) return t('national.resultOk');
  return t('national.resultLow');
}

async function startAgain(button, kind) {
  setBusy(button, true);
  try {
    const next = await startNationalExam(attempt.exam_id, kind);
    window.location.href = attemptHref(next);
  } catch (error) {
    setBusy(button, false);
    const errorEl = root.querySelector('.ne-error');
    errorEl.textContent = errorMessage(error);
    errorEl.hidden = false;
  }
}

function resultRow(question, result) {
  const given = attempt.answers?.[question.number] ?? '';
  const full = result.earned >= result.points;
  const none = result.earned <= 0;
  const state = full ? 'right' : none ? 'wrong' : 'partial';
  const iconName = full ? 'check_circle' : none ? 'error' : 'remove';
  const isChoice = question.kind === 'choice';
  const answerLine = isChoice
    ? el('p', { className: 'ne-result-row__answers' }, [
        el('span', {
          text: t('national.yourAnswer', { answer: given || t('national.noAnswer') }),
        }),
        !full && result.correct_answer
          ? el('span', {
              className: 'ne-result-row__correct',
              text: t('national.correctAnswer', { answer: result.correct_answer }),
            })
          : null,
      ])
    : el(
        'details',
        { className: 'ne-result-row__written' },
        [
          el('summary', { text: t('national.yourWrittenAnswer') }),
          given || !photosOf(question.number).length
            ? el('p', { text: given || t('national.noAnswer') })
            : null,
          photosOf(question.number).length
            ? el(
                'ul',
                { className: 'ne-photos__list' },
                photosOf(question.number).map((photo, index) =>
                  el('li', { className: 'ne-photo' }, [
                    el('a', { attrs: { href: photo.url, target: '_blank', rel: 'noopener' } }, [
                      el('img', {
                        attrs: {
                          src: photo.url,
                          alt: t('national.photoAlt', {
                            number: question.number,
                            index: index + 1,
                          }),
                          loading: 'lazy',
                        },
                      }),
                    ]),
                  ]),
                ),
              )
            : null,
        ].filter(Boolean),
      );
  return el('li', { className: `ne-result-row is-${state}` }, [
    el('span', { className: 'ne-result-row__icon', attrs: { 'aria-hidden': 'true' } }, [
      icon(iconName),
    ]),
    el('div', { className: 'ne-result-row__body' }, [
      el('div', { className: 'ne-result-row__head' }, [
        el('strong', { text: t('national.taskLabel', { number: question.number }) }),
        el('span', {
          className: 'ne-result-row__points',
          text: t('national.earned', { earned: result.earned, points: result.points }),
        }),
      ]),
      question.text ? el('p', { className: 'ne-result-row__question', text: question.text }) : null,
      answerLine,
      result.feedback
        ? el('p', { className: 'ne-result-row__feedback', text: result.feedback })
        : null,
    ]),
  ]);
}

function renderResults() {
  document.body.classList.remove('ne-focus');
  setFullScreen(false);
  document.body.classList.remove('ne-full');
  dockEl?.remove();
  dockEl = null;
  const value = attempt.percent ?? 0;
  const results = attempt.results ?? [];
  const byNumber = new Map(attempt.questions.map((q) => [q.number, q]));
  const choiceResults = results.filter((r) => byNumber.get(r.number)?.kind === 'choice');
  const writtenResults = results.filter((r) => byNumber.get(r.number)?.kind !== 'choice');
  const sum = (list, key) => list.reduce((total, r) => total + r[key], 0);

  const similar = el('button', { className: 'button button--primary', attrs: { type: 'button' } }, [
    icon('auto_awesome', 'icon--sm'),
    el('span', { text: t('national.makeSimilar') }),
  ]);
  similar.addEventListener('click', () => void startAgain(similar, 'generated'));
  const retake = el(
    'button',
    { className: 'button button--secondary', attrs: { type: 'button' } },
    [icon('refresh', 'icon--sm'), el('span', { text: t('national.retakeReal') })],
  );
  retake.addEventListener('click', () => void startAgain(retake, 'official'));

  const list = el('ol', { className: 'ne-results' });
  const drawList = () => {
    list.replaceChildren(
      ...results
        .filter((r) => !mistakesOnly || r.earned < r.points)
        .map((r) => resultRow(byNumber.get(r.number) ?? { number: r.number, kind: 'open' }, r)),
    );
  };
  drawList();
  const filter = el('label', { className: 'ne-filter' }, [
    el('input', {
      attrs: { type: 'checkbox' },
      on: {
        change: (event) => {
          mistakesOnly = event.target.checked;
          drawList();
        },
      },
    }),
    el('span', { text: t('national.mistakesOnly') }),
  ]);

  root.replaceChildren(
    el('div', { className: 'ne-bar ne-bar--results' }, [
      el(
        'a',
        {
          className: 'icon-button ne-bar__back',
          attrs: { href: BACK_HREF, 'aria-label': t('national.back') },
        },
        [icon('arrow_back')],
      ),
      el('div', { className: 'ne-bar__title' }, [
        el('h1', { text: attemptTitle(attempt) }),
        el('div', { className: 'ne-bar__meta' }, [kindTag()]),
      ]),
    ]),
    el('p', { className: 'form-error ne-error', attrs: { role: 'alert', hidden: '' } }),
    el('section', { className: `ne-score ${scoreClass(value)}` }, [
      el(
        'div',
        {
          className: 'ne-score__ring',
          style: { '--score': `${value}` },
          attrs: { role: 'img', 'aria-label': t('national.percentLabel', { value }) },
        },
        [el('strong', { text: `${value}%` })],
      ),
      el('div', { className: 'ne-score__body' }, [
        el('p', { className: 'ne-score__points' }, [
          el('strong', { text: String(attempt.score) }),
          el('span', { text: ` / ${attempt.max_score} ${t('national.pointsShort')}` }),
        ]),
        el('p', { className: 'ne-score__message', text: resultMessage(value) }),
        el('div', { className: 'ne-score__parts' }, [
          choiceResults.length
            ? el('span', {
                className: 'ne-pill',
                text: t('national.choiceScore', {
                  right: choiceResults.filter((r) => r.earned >= r.points).length,
                  total: choiceResults.length,
                }),
              })
            : null,
          writtenResults.length
            ? el('span', {
                className: 'ne-pill',
                text: t('national.writtenScore', {
                  earned: sum(writtenResults, 'earned'),
                  points: sum(writtenResults, 'points'),
                }),
              })
            : null,
        ]),
        el('div', { className: 'ne-score__actions' }, [
          similar,
          attempt.kind === 'official' ? retake : null,
          attempt.key_url
            ? el(
                'a',
                {
                  className: 'button button--secondary',
                  attrs: { href: attempt.key_url, target: '_blank', rel: 'noopener noreferrer' },
                },
                [icon('fact_check', 'icon--sm'), el('span', { text: t('national.officialKey') })],
              )
            : null,
        ]),
      ]),
    ]),
    el('section', { className: 'card ne-breakdown' }, [
      el('div', { className: 'ne-breakdown__head' }, [
        el('h2', { text: t('national.breakdown') }),
        filter,
      ]),
      list,
    ]),
  );
}

// ---- Start ------------------------------------------------------------------------------------

function render() {
  if (!attempt) return;
  if (attempt.status === 'graded') renderResults();
  else if (!submitting) {
    if (timerId) clearInterval(timerId);
    renderTaking();
  }
}

const user = await requireAuth();
mountAppShell({ activeNav: 'exams', titleKey: 'national.documentTitle', user });
document.addEventListener('app:languagechange', render);
const attemptId = new URLSearchParams(window.location.search).get('attempt');
try {
  if (!attemptId) throw new Error('missing');
  attempt = await getNationalAttempt(attemptId);
  render();
} catch (error) {
  root.replaceChildren(
    emptyState({
      iconName: 'school',
      title: t('national.notFound'),
      text: attemptId ? errorMessage(error) : '',
      action: el('a', { className: 'button button--primary', attrs: { href: BACK_HREF } }, [
        t('national.back'),
      ]),
    }),
  );
}
