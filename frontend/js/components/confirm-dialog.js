// StudyMint-styled replacements for window.confirm, window.prompt and window.alert.
// One <dialog> is shared by all three; each call returns a promise with the person's answer.
// Escape, the Cancel button and a click on the dimmed background all mean "no".

import { t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';

let parts = null;
let settle = null; // resolves the promise of the open dialog

function build() {
  const symbol = el('span', {
    className: 'confirm-dialog__icon',
    attrs: { 'aria-hidden': 'true' },
  });
  const title = el('h2', { attrs: { id: 'confirm-dialog-title' } });
  const message = el('p', {
    className: 'confirm-dialog__message',
    attrs: { id: 'confirm-dialog-message' },
  });
  const input = el('textarea', {
    attrs: { id: 'confirm-dialog-input', rows: '3', maxlength: '500' },
  });
  const inputLabel = el('label', { className: 'visually-hidden', attrs: { for: input.id } });
  const field = el('div', { className: 'form-field' }, [inputLabel, input]);
  const choices = el('div', {
    className: 'confirm-dialog__choices',
    attrs: { role: 'radiogroup', 'aria-labelledby': 'confirm-dialog-title' },
  });
  const confirmButton = el('button', { className: 'button', attrs: { type: 'submit' } });
  const cancelButton = el('button', {
    className: 'button button--secondary',
    attrs: { type: 'button', value: 'cancel' },
  });
  const form = el(
    'form',
    { className: 'modal__panel confirm-dialog__panel', attrs: { method: 'dialog' } },
    [
      el('div', { className: 'confirm-dialog__head' }, [symbol, title]),
      message,
      field,
      choices,
      el('div', { className: 'form-actions confirm-dialog__actions' }, [
        cancelButton,
        confirmButton,
      ]),
    ],
  );
  const dialog = el(
    'dialog',
    {
      className: 'modal confirm-dialog',
      attrs: {
        'aria-labelledby': 'confirm-dialog-title',
        'aria-describedby': 'confirm-dialog-message',
      },
    },
    [form],
  );
  document.body.append(dialog);

  const finish = (answer) => {
    if (dialog.open) dialog.close();
    const resolve = settle;
    settle = null;
    resolve?.(answer);
  };
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (!choices.hidden) {
      finish(choices.querySelector('input:checked')?.value ?? null);
    } else {
      finish(field.hidden ? true : input.value);
    }
  });
  cancelButton.addEventListener('click', () => finish(null));
  dialog.addEventListener('cancel', (event) => {
    event.preventDefault(); // Escape: close through finish() so the promise settles
    finish(null);
  });
  // A click on the backdrop lands on the <dialog> itself, outside the panel.
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) finish(null);
  });

  return {
    dialog,
    symbol,
    title,
    message,
    field,
    input,
    inputLabel,
    choices,
    confirmButton,
    cancelButton,
  };
}

function open({
  titleText,
  messageText,
  confirmText,
  danger,
  withInput,
  iconName,
  alertOnly,
  options = null,
}) {
  parts ??= build();
  settle?.(null); // a newer question replaces one still open
  const p = parts;
  p.symbol.className = `confirm-dialog__icon${danger ? ' is-danger' : ''}`;
  p.symbol.replaceChildren(icon(iconName));
  p.title.textContent = titleText;
  p.message.textContent = messageText;
  p.message.hidden = !messageText;
  p.field.hidden = !withInput;
  p.choices.hidden = !options;
  p.choices.replaceChildren(
    ...(options ?? []).map((option, index) =>
      el('label', { className: 'confirm-dialog__choice' }, [
        el('input', {
          attrs: {
            type: 'radio',
            name: 'confirm-dialog-choice',
            value: option.value,
            ...(index === 0 ? { checked: '' } : {}),
          },
        }),
        el('span', { text: option.label }),
      ]),
    ),
  );
  p.input.value = '';
  p.inputLabel.textContent = titleText;
  p.confirmButton.textContent = confirmText;
  p.confirmButton.className = `button ${danger ? 'button--danger' : 'button--primary'}`;
  p.cancelButton.textContent = t('common.cancel');
  p.cancelButton.hidden = Boolean(alertOnly);
  p.dialog.showModal();
  // For destructive actions start on Cancel, so a stray Enter does not delete anything.
  const firstChoice = p.choices.querySelector('input');
  (withInput ? p.input : (firstChoice ?? (danger ? p.cancelButton : p.confirmButton))).focus();
  return new Promise((resolve) => {
    settle = resolve;
  });
}

/**
 * Ask before doing something. Resolves to true only if the person confirms.
 * @param {string} message  The question, e.g. t('notes.deleteConfirm').
 * @param {{ confirmLabel?: string, danger?: boolean, title?: string }} [options]
 */
export async function confirmAction(message, { confirmLabel, danger = true, title } = {}) {
  const answer = await open({
    titleText: title ?? message,
    messageText: title ? message : '',
    confirmText: confirmLabel ?? t('common.confirm'),
    danger,
    iconName: danger ? 'error' : 'check_circle',
  });
  return answer === true;
}

/**
 * Ask for a short optional text. Resolves to the text (possibly empty), or null if cancelled.
 * @param {string} message
 * @param {{ confirmLabel?: string }} [options]
 */
export async function askText(message, { confirmLabel } = {}) {
  const answer = await open({
    titleText: message,
    messageText: '',
    confirmText: confirmLabel ?? t('common.confirm'),
    danger: false,
    withInput: true,
    iconName: 'flag',
  });
  return typeof answer === 'string' ? answer : null;
}

/** Tell the person something; resolves when they close it. */
export async function showNotice(message) {
  await open({
    titleText: message,
    messageText: '',
    confirmText: t('common.ok'),
    danger: false,
    iconName: 'check_circle',
    alertOnly: true,
  });
}

/**
 * Ask the person to pick one option. Resolves to the chosen value, or null if cancelled.
 * @param {string} message
 * @param {{ value: string, label: string }[]} options  The first one starts selected.
 * @param {{ confirmLabel?: string, danger?: boolean, title?: string }} [settings]
 */
export async function chooseOption(message, options, { confirmLabel, danger = true, title } = {}) {
  const answer = await open({
    titleText: title ?? message,
    messageText: title ? message : '',
    confirmText: confirmLabel ?? t('common.confirm'),
    danger,
    iconName: danger ? 'error' : 'check_circle',
    options,
  });
  return typeof answer === 'string' ? answer : null;
}
