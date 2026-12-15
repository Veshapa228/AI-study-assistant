// The Georgian national exams section of Exam prep: pick a subject, a year and a test, then take
// the real test (it opens from naec.ge beside GiLu's answer sheet) or a similar one the AI
// writes. Both are graded in GiLu and kept apart from the student's subjects.

import { listNationalAttempts, listPastExams, startNationalExam } from '../api/national-exams.js';
import { t } from '../i18n/index.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { attemptHref, attemptTitle, subjectName, variantLabel } from './national-labels.js';

const SVG_NS = 'http://www.w3.org/2000/svg';

function svg(tag, attrs) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  return node;
}

/** GiLu's bird flying up from a graduation cap along a dashed trail. */
function heroArt() {
  const trail = svg('svg', {
    class: 'national-art__trail',
    viewBox: '0 0 200 140',
    'aria-hidden': 'true',
  });
  trail.append(svg('path', { d: 'M 26 118 C 70 124, 92 70, 118 64' }));
  return el('div', { className: 'national-art', attrs: { 'aria-hidden': 'true' } }, [
    trail,
    el('span', { className: 'national-art__cap' }, [icon('school', 'icon--sm')]),
    el('img', {
      className: 'national-art__bird',
      attrs: { src: '/assets/logo-mark.png', alt: '', width: '96', height: '96' },
    }),
  ]);
}

function sectionTitle(text) {
  return el('h3', { className: 'national__label', text });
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
      sectionTitle(t('national.yourTests')),
      el(
        'ul',
        { className: 'national__mine-list' },
        attempts.slice(0, 8).map((attempt) =>
          el('li', {}, [
            el('a', { className: 'national-attempt', attrs: { href: attemptHref(attempt) } }, [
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
      { className: 'national__chips', attrs: { role: 'list' } },
      catalog.subjects
        .filter((key) => items.some((item) => item.subject === key))
        .map((key) => {
          const count = items.filter((item) => item.subject === key).length;
          return el(
            'button',
            {
              className: `national-chip${key === subject ? ' is-selected' : ''}`,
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
              el('span', { text: subjectName(key) }),
              el('span', {
                className: 'national-chip__count',
                text: String(count),
                attrs: { title: t('national.testCount', { count }) },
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
        el('h3', { className: 'national__panel-title', text: subjectName(subject) }),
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
      el(
        'ul',
        { className: 'national__variants' },
        exams.map((exam) => {
          const real = el(
            'button',
            { className: 'button button--secondary', attrs: { type: 'button' } },
            [icon('open_in_new', 'icon--sm'), el('span', { text: t('national.takeReal') })],
          );
          real.addEventListener('click', () => void start(real, exam, 'official'));
          const similar = el(
            'button',
            { className: 'button button--primary', attrs: { type: 'button' } },
            [el('span', { text: t('national.makeSimilar') })],
          );
          similar.addEventListener('click', () => void start(similar, exam, 'generated'));
          return el('li', { className: 'national-variant' }, [
            el('div', { className: 'national-variant__head' }, [
              el('strong', { text: variantLabel(exam.variant) }),
              exam.has_audio
                ? el('span', { className: 'national-variant__meta' }, [
                    icon('headphones', 'icon--sm'),
                    el('span', { text: t('national.audio') }),
                  ])
                : null,
            ]),
            el('div', { className: 'national-variant__actions' }, [similar, real]),
          ]);
        }),
      ),
      startError,
      el('p', { className: 'national__hint', text: t('national.startHint') }),
    ]);
  };

  const stats = () => {
    const graded = attempts.filter((attempt) => attempt.status === 'graded');
    const open = attempts.length - graded.length;
    if (!attempts.length) return null;
    const average = graded.length
      ? Math.round(graded.reduce((sum, attempt) => sum + attempt.percent, 0) / graded.length)
      : null;
    const stat = (value, label) =>
      el('div', { className: 'national-stat' }, [
        el('strong', { text: value }),
        el('span', { text: label }),
      ]);
    return el(
      'div',
      { className: 'national__stats' },
      [
        stat(String(graded.length), t('national.statDone')),
        average === null ? null : stat(`${average}%`, t('national.statAverage')),
        open ? stat(String(open), t('national.statOpen')) : null,
      ].filter(Boolean),
    );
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
        el('div', { className: 'national__hero' }, [
          el('div', { className: 'national__intro' }, [
            el('p', {
              className: 'national__eyebrow',
              text: t('national.eyebrow', {
                years: [...new Set(items.map((item) => item.year))].sort().join(' · '),
                count: items.length,
              }),
            }),
            el('h2', {
              className: 'national__title',
              text: t('national.title'),
              attrs: { id: 'national-title' },
            }),
            el('p', { className: 'national__subtitle', text: t('national.subtitle') }),
            stats(),
          ]),
          heroArt(),
        ]),
        yourTests(),
        sectionTitle(t('national.stepSubject')),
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
