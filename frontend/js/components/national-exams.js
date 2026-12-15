// The Georgian national exams section of Exam prep: pick a subject, a year and a test, then take
// the real test (it opens from naec.ge beside GiLu's answer sheet) or a similar one the AI
// writes. Both are graded in GiLu and kept apart from the student's subjects.

import { listNationalAttempts, listPastExams, startNationalExam } from '../api/national-exams.js';
import { t } from '../i18n/index.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import {
  attemptHref,
  attemptTitle,
  subjectHue,
  subjectInitials,
  subjectName,
  variantLabel,
} from './national-labels.js';

function badge(subject, extraClass = '') {
  return el(
    'span',
    {
      className: `national-badge ${extraClass}`.trim(),
      attrs: { 'aria-hidden': 'true' },
      style: { '--subject-hue': subjectHue(subject) },
    },
    [subjectInitials(subject)],
  );
}

function step(number, title) {
  return el('h3', { className: 'national__step' }, [
    el('span', { className: 'national__step-number', text: String(number) }),
    el('span', { text: title }),
  ]);
}

/**
 * Draw the section into ``container`` and keep it translated.
 * @param {HTMLElement} container
 */
export function mountNationalExams(container) {
  let catalog = null;
  let attempts = [];
  let subject = null;
  let year = null;
  let starting = false;
  const status = el('p', { className: 'text-body-sm text-muted', attrs: { role: 'status' } });
  const startError = el('p', { className: 'form-error', attrs: { role: 'alert' } });
  startError.hidden = true;

  const start = async (button, exam, kind) => {
    if (starting) return;
    starting = true;
    startError.hidden = true;
    setBusy(button, true);
    const label = button.querySelector('span');
    const before = label.textContent;
    label.textContent = t(kind === 'official' ? 'national.preparing' : 'national.writing');
    try {
      const attempt = await startNationalExam(exam.id, kind);
      window.location.href = attemptHref(attempt);
    } catch (error) {
      startError.textContent = errorMessage(error);
      startError.hidden = false;
      label.textContent = before;
      setBusy(button, false);
      starting = false;
    }
  };

  const yourTests = () => {
    if (!attempts.length) return null;
    return el('div', { className: 'national__mine' }, [
      el('h3', { className: 'national__mine-title', text: t('national.yourTests') }),
      el(
        'ul',
        { className: 'national__mine-list' },
        attempts.slice(0, 8).map((attempt) =>
          el('li', {}, [
            el('a', { className: 'national-attempt', attrs: { href: attemptHref(attempt) } }, [
              badge(attempt.subject, 'national-badge--sm'),
              el('span', { className: 'national-attempt__body' }, [
                el('span', { className: 'national-attempt__title', text: attemptTitle(attempt) }),
                el('span', {
                  className: 'national-attempt__meta',
                  text: t(
                    attempt.kind === 'official' ? 'national.kindReal' : 'national.kindSimilar',
                  ),
                }),
              ]),
              attempt.status === 'graded'
                ? el('span', {
                    className: `national-attempt__score ${scoreClass(attempt.percent)}`,
                    text: `${attempt.percent}%`,
                  })
                : el('span', {
                    className: 'national-attempt__continue',
                    text: t('national.continue'),
                  }),
            ]),
          ]),
        ),
      ),
    ]);
  };

  const subjectGrid = (items) =>
    el(
      'div',
      { className: 'national__subjects', attrs: { role: 'list' } },
      catalog.subjects
        .filter((key) => items.some((item) => item.subject === key))
        .map((key) => {
          const count = items.filter((item) => item.subject === key).length;
          return el(
            'button',
            {
              className: `national-subject${key === subject ? ' is-selected' : ''}`,
              attrs: { type: 'button', role: 'listitem', 'aria-pressed': String(key === subject) },
              on: {
                click: () => {
                  subject = subject === key ? null : key;
                  render();
                  if (subject) {
                    container
                      .querySelector('.national__tests-panel')
                      ?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                  }
                },
              },
            },
            [
              badge(key),
              el('span', { className: 'national-subject__name', text: subjectName(key) }),
              el('span', {
                className: 'national-subject__count',
                text: t('national.testCount', { count }),
              }),
            ],
          );
        }),
    );

  const testsPanel = (items) => {
    const years = [...new Set(items.map((item) => item.year))].sort((a, b) => b - a);
    if (!years.includes(year)) year = years[0];
    const exams = items.filter((item) => item.subject === subject && item.year === year);
    return el('div', { className: 'national__tests-panel' }, [
      el('div', { className: 'national__panel-head' }, [
        step(2, t('national.stepYear')),
        el(
          'div',
          {
            className: 'national__years',
            attrs: { role: 'radiogroup', 'aria-label': t('national.year') },
          },
          years.map((value) =>
            el(
              'button',
              {
                className: `national__year${value === year ? ' is-active' : ''}`,
                attrs: { type: 'button', role: 'radio', 'aria-checked': String(value === year) },
                on: {
                  click: () => {
                    year = value;
                    render();
                  },
                },
              },
              [String(value)],
            ),
          ),
        ),
      ]),
      step(3, t('national.stepTest')),
      el(
        'ul',
        { className: 'national__variants' },
        exams.map((exam) => {
          const real = el(
            'button',
            { className: 'button button--primary', attrs: { type: 'button' } },
            [icon('timer', 'icon--sm'), el('span', { text: t('national.takeReal') })],
          );
          real.addEventListener('click', () => void start(real, exam, 'official'));
          const similar = el(
            'button',
            { className: 'button button--secondary', attrs: { type: 'button' } },
            [icon('auto_awesome', 'icon--sm'), el('span', { text: t('national.makeSimilar') })],
          );
          similar.addEventListener('click', () => void start(similar, exam, 'generated'));
          return el('li', { className: 'national-variant' }, [
            el('div', { className: 'national-variant__head' }, [
              el('strong', { text: variantLabel(exam.variant) }),
              el('span', { className: 'national-variant__meta' }, [
                `${subjectName(exam.subject)} · ${exam.year}`,
                exam.has_audio ? icon('headphones', 'icon--sm') : null,
              ]),
            ]),
            el('div', { className: 'national-variant__actions' }, [real, similar]),
          ]);
        }),
      ),
      startError,
      el('p', { className: 'national__hint', text: t('national.startHint') }),
    ]);
  };

  const render = () => {
    if (!catalog) {
      container.replaceChildren(status);
      return;
    }
    const items = catalog.items;
    const source = catalog.sources[0];
    container.replaceChildren(
      ...[
        el('div', { className: 'national__head' }, [
          el('span', { className: 'national__icon', attrs: { 'aria-hidden': 'true' } }, [
            icon('emoji_events'),
          ]),
          el('div', {}, [
            el('h2', {
              className: 'national__title',
              text: t('national.title'),
              attrs: { id: 'national-title' },
            }),
            el('p', { className: 'national__subtitle', text: t('national.subtitle') }),
          ]),
        ]),
        yourTests(),
        step(1, t('national.stepSubject')),
        subjectGrid(items),
        subject ? testsPanel(items) : null,
        el('p', { className: 'national__note' }, [
          el('span', { text: t('national.note') }),
          ' ',
          source
            ? el('a', {
                text: t('national.sourceLink'),
                attrs: { href: 'https://naec.ge', target: '_blank', rel: 'noopener noreferrer' },
              })
            : null,
        ]),
      ].filter(Boolean),
    );
  };

  status.textContent = t('common.loading');
  render();
  Promise.all([listPastExams(), listNationalAttempts(20).catch(() => ({ items: [] }))])
    .then(([data, mine]) => {
      catalog = data;
      attempts = mine.items;
      render();
    })
    .catch((error) => {
      status.textContent = errorMessage(error);
    });
  document.addEventListener('app:languagechange', render);
}

export function scoreClass(value) {
  if (value === null || value === undefined) return '';
  if (value >= 75) return 'is-good';
  if (value >= 50) return 'is-ok';
  return 'is-low';
}
