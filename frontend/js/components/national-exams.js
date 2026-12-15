// The Georgian national exams section of Exam prep: the tests of the last two years by subject,
// with links to the test, answer key and listening audio on naec.ge (the tests belong to NAEC,
// so GiLu links to them instead of copying them), and "Practise", which loads a test privately
// into one of the student's own subjects.

import { createSubject, listSubjects } from '../api/documents.js';
import { importPastExam, listPastExams } from '../api/national-exams.js';
import { t } from '../i18n/index.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

const NEW_SUBJECT = '__new__';
const ROMAN = { 1: 'I', 2: 'II', 3: 'III', 4: 'IV' };

function variantLabel(variant) {
  if (ROMAN[variant]) return t('national.variant', { number: ROMAN[variant] });
  return t(`national.variant.${variant}`);
}

function subjectName(key) {
  return t(`national.subject.${key}`);
}

function externalLink(href, iconName, label, extraClass = '') {
  return el(
    'a',
    {
      className: `button button--secondary button--sm national__link ${extraClass}`.trim(),
      attrs: { href, target: '_blank', rel: 'noopener noreferrer' },
    },
    [icon(iconName, 'icon--sm'), el('span', { text: label })],
  );
}

function createPractiseDialog() {
  let current = null;
  let busy = false;
  const title = el('h2', { attrs: { id: 'national-dialog-title' } });
  const intro = el('p', { className: 'text-body-sm text-muted' });
  const label = el('label', { attrs: { for: 'national-subject' } });
  const select = el('select', { attrs: { id: 'national-subject' } });
  const errorText = el('p', { className: 'form-error', attrs: { role: 'alert' } });
  errorText.hidden = true;
  const done = el('div', { className: 'national-done' });
  done.hidden = true;
  const submit = el('button', { className: 'button button--primary', attrs: { type: 'submit' } });
  const cancel = el('button', {
    className: 'button button--secondary',
    attrs: { type: 'button' },
    on: { click: () => dialog.close() },
  });
  const fields = el('div', { className: 'form-field' }, [label, select]);
  const actions = el('div', { className: 'form-actions' }, [submit, cancel]);
  const form = el('form', { className: 'modal__panel', attrs: { novalidate: '' } }, [
    el('div', { className: 'generate-dialog__heading' }, [title]),
    intro,
    fields,
    errorText,
    done,
    actions,
  ]);
  const dialog = el(
    'dialog',
    { className: 'modal generate-dialog', attrs: { 'aria-labelledby': 'national-dialog-title' } },
    [form],
  );
  document.body.append(dialog);
  dialog.addEventListener('cancel', (event) => {
    if (busy) event.preventDefault();
  });

  const fail = (message) => {
    errorText.textContent = message;
    errorText.hidden = !message;
  };

  const fileTitle = (exam) =>
    `${t('national.fileTitle', { year: exam.year, subject: subjectName(exam.subject) })} — ${variantLabel(exam.variant)}`;

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (busy || !current) return;
    fail('');
    busy = true;
    setBusy(submit, true);
    try {
      let subjectId = select.value;
      let subjectLabel = select.selectedOptions[0]?.textContent ?? '';
      if (subjectId === NEW_SUBJECT) {
        const created = await createSubject(subjectName(current.subject));
        subjectId = created.id;
        subjectLabel = created.name;
      }
      await importPastExam(current.id, subjectId, fileTitle(current));
      fields.hidden = true;
      submit.hidden = true;
      cancel.textContent = t('national.close');
      done.replaceChildren(
        el('p', { className: 'national-done__text' }, [
          icon('check_circle', 'icon--sm'),
          el('span', { text: t('national.loaded', { subject: subjectLabel }) }),
        ]),
        el(
          'a',
          {
            className: 'button button--primary',
            attrs: { href: `/subject.html?id=${encodeURIComponent(subjectId)}` },
          },
          [t('national.openSubject')],
        ),
      );
      done.hidden = false;
    } catch (error) {
      fail(errorMessage(error));
    } finally {
      busy = false;
      setBusy(submit, false);
    }
  });

  return {
    async open(exam) {
      current = exam;
      fail('');
      done.hidden = true;
      fields.hidden = false;
      submit.hidden = false;
      title.textContent = t('national.practiseTitle', {
        subject: subjectName(exam.subject),
        year: exam.year,
      });
      intro.textContent = t('national.practiseIntro');
      label.textContent = t('national.chooseSubject');
      submit.textContent = t('national.load');
      cancel.textContent = t('common.cancel');
      const name = subjectName(exam.subject);
      select.replaceChildren(
        el('option', {
          attrs: { value: NEW_SUBJECT },
          text: t('national.newSubject', { name }),
        }),
      );
      dialog.showModal();
      try {
        const data = await listSubjects();
        const items = data.items ?? data;
        const same = items.find(
          (subject) => subject.name.trim().toLocaleLowerCase() === name.toLocaleLowerCase(),
        );
        select.append(
          ...items.map((subject) =>
            el('option', { attrs: { value: subject.id }, text: subject.name }),
          ),
        );
        if (same) select.value = same.id;
      } catch (error) {
        fail(errorMessage(error));
      }
    },
  };
}

/**
 * Draw the section into ``container`` and keep it translated.
 * @param {HTMLElement} container
 */
export function mountNationalExams(container) {
  let catalog = null;
  let year = null;
  const open = new Set();
  const practise = createPractiseDialog();
  const status = el('p', { className: 'text-body-sm text-muted', attrs: { role: 'status' } });

  const render = () => {
    if (!catalog) {
      container.replaceChildren(status);
      return;
    }
    const years = [...new Set(catalog.items.map((item) => item.year))].sort((a, b) => b - a);
    year = year ?? years[0];
    const source = catalog.sources.find((item) => item.year === year);
    const yearTabs = el(
      'div',
      {
        className: 'national__years',
        attrs: { role: 'tablist', 'aria-label': t('national.year') },
      },
      years.map((value) =>
        el(
          'button',
          {
            className: `national__year${value === year ? ' is-active' : ''}`,
            attrs: { type: 'button', role: 'tab', 'aria-selected': String(value === year) },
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
    );
    const items = catalog.items.filter((item) => item.year === year);
    const subjects = catalog.subjects.filter((key) => items.some((item) => item.subject === key));
    const cards = subjects.map((key) => {
      const exams = items.filter((item) => item.subject === key);
      const details = el('details', { className: 'national__subject' }, [
        el('summary', { className: 'national__summary' }, [
          el('span', { className: 'national__name', text: subjectName(key) }),
          el('span', {
            className: 'national__count',
            text: t('national.testCount', { count: exams.length }),
          }),
          icon('expand_more', 'national__chevron'),
        ]),
        el(
          'ul',
          { className: 'national__tests' },
          exams.map((exam) =>
            el('li', { className: 'national__test' }, [
              el('strong', { className: 'national__variant', text: variantLabel(exam.variant) }),
              el('div', { className: 'national__actions' }, [
                externalLink(exam.test_url, 'description', t('national.test')),
                exam.key_url ? externalLink(exam.key_url, 'fact_check', t('national.key')) : null,
                exam.audio_url
                  ? externalLink(exam.audio_url, 'headphones', t('national.audio'))
                  : null,
                el(
                  'button',
                  {
                    className: 'button button--primary button--sm',
                    attrs: { type: 'button' },
                    on: { click: () => void practise.open(exam) },
                  },
                  [icon('school', 'icon--sm'), el('span', { text: t('national.practise') })],
                ),
              ]),
            ]),
          ),
        ),
      ]);
      details.open = open.has(key);
      details.addEventListener('toggle', () => {
        if (details.open) open.add(key);
        else open.delete(key);
      });
      return details;
    });
    container.replaceChildren(
      el('div', { className: 'national__head' }, [
        el('span', { className: 'national__badge', attrs: { 'aria-hidden': 'true' } }, [
          icon('emoji_events'),
        ]),
        el('div', {}, [
          el('h2', {
            className: 'national__title',
            text: t('national.title'),
            attrs: { id: 'national-title' },
          }),
          el('p', { className: 'text-body-sm text-muted', text: t('national.subtitle') }),
        ]),
      ]),
      yearTabs,
      el('div', { className: 'national__list' }, cards),
      el('p', { className: 'national__note' }, [
        el('span', { text: t('national.note') }),
        ' ',
        source
          ? el('a', {
              text: t('national.source', { year }),
              attrs: { href: source.url, target: '_blank', rel: 'noopener noreferrer' },
            })
          : null,
      ]),
    );
  };

  status.textContent = t('common.loading');
  render();
  listPastExams()
    .then((data) => {
      catalog = data;
      render();
    })
    .catch((error) => {
      status.textContent = errorMessage(error);
    });
  document.addEventListener('app:languagechange', render);
}
