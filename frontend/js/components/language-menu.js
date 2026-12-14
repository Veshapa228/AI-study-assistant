// Interface-language toggle used in the app top bar and on the signed-out pages. One press
// switches to the next language (EN ⇄ KA); no menu opens. The button shows the current
// language and its accessible name says which language a press switches to.

import { getLanguage, LANGUAGES, setLanguage, t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';

function nextLanguage() {
  const index = LANGUAGES.findIndex(({ code }) => code === getLanguage());
  return LANGUAGES[(index + 1) % LANGUAGES.length];
}

/**
 * Create the language toggle button.
 * @param {object} options
 * @param {string} options.id - Unique id prefix, e.g. 'language' or 'auth-language'.
 * @param {(code: string) => void} [options.onChange] - Called after a press switches language.
 * @returns {HTMLElement}
 */
export function createLanguageMenu({ id, onChange }) {
  const code = el('span', { className: 'lang-toggle__code' });
  const name = el('span', { className: 'lang-toggle__name' });
  const button = el(
    'button',
    { className: 'lang-toggle', attrs: { type: 'button', id: `${id}-button` } },
    [icon('translate', 'lang-toggle__icon'), code, name],
  );

  function render() {
    const current = LANGUAGES.find((item) => item.code === getLanguage()) ?? LANGUAGES[0];
    const next = nextLanguage();
    code.textContent = current.code.toUpperCase();
    name.textContent = current.name;
    name.lang = current.code;
    const label = t('shell.switchLanguage', { language: next.name });
    button.setAttribute('aria-label', label);
    button.title = label;
  }

  button.addEventListener('click', () => {
    button.classList.remove('is-switching');
    void button.offsetWidth; // restart the swap animation on repeated presses
    button.classList.add('is-switching');
    setLanguage(nextLanguage().code);
    onChange?.(getLanguage());
  });
  button.addEventListener('animationend', () => button.classList.remove('is-switching'));

  document.addEventListener('app:languagechange', render);
  render();
  return button;
}
