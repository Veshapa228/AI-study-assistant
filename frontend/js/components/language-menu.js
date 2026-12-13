// Interface-language menu used in the app top bar and on the signed-out pages: a button that
// opens a styled listbox (the native <select> popup cannot be styled). Follows the WAI-ARIA
// "select-only combobox" pattern: arrow keys, Home/End, Enter/Space, Escape and type-ahead.

import { getLanguage, LANGUAGES, setLanguage, t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';

// Name of each language in the current interface language, shown under its native name.
const TRANSLATED_NAME_KEYS = { en: 'shell.languageEnglish', ka: 'shell.languageGeorgian' };

/**
 * Create the language menu.
 * @param {object} options
 * @param {string} options.id - Unique id prefix, e.g. 'language' or 'auth-language'.
 * @returns {HTMLElement}
 */
export function createLanguageMenu({ id }) {
  const listId = `${id}-list`;
  const currentLabel = el('span', { className: 'lang-menu__current' });
  const button = el(
    'button',
    {
      className: 'lang-menu__button',
      attrs: {
        type: 'button',
        id: `${id}-button`,
        'aria-haspopup': 'listbox',
        'aria-expanded': 'false',
        'aria-controls': listId,
      },
    },
    [
      icon('translate', 'lang-menu__globe'),
      currentLabel,
      icon('chevron_right', 'icon--sm lang-menu__chevron'),
    ],
  );

  const options = LANGUAGES.map(({ code, name }) => {
    const secondary = el('span', { className: 'lang-menu__secondary' });
    const option = el(
      'li',
      {
        className: 'lang-menu__option',
        attrs: { role: 'option', id: `${id}-option-${code}`, 'data-value': code },
      },
      [
        el('span', { className: 'lang-menu__badge', text: code.toUpperCase() }),
        el('span', { className: 'lang-menu__names' }, [
          el('span', { className: 'lang-menu__native', text: name, attrs: { lang: code } }),
          secondary,
        ]),
        icon('check_circle', 'lang-menu__check'),
      ],
    );
    return { code, name, option, secondary };
  });

  const panel = el(
    'ul',
    {
      className: 'lang-menu__panel',
      attrs: { id: listId, role: 'listbox', tabindex: '-1', hidden: '' },
    },
    options.map(({ option }) => option),
  );

  const root = el('div', { className: 'lang-menu' }, [button, panel]);
  let activeIndex = 0;

  function render() {
    const current = getLanguage();
    const selected = options.find((item) => item.code === current) ?? options[0];
    currentLabel.textContent = selected.name;
    currentLabel.lang = selected.code;
    const label = `${t('shell.language')}: ${selected.name}`;
    button.setAttribute('aria-label', label);
    button.title = label;
    panel.setAttribute('aria-label', t('shell.language'));
    for (const item of options) {
      item.option.setAttribute('aria-selected', String(item.code === current));
      item.secondary.textContent = t(TRANSLATED_NAME_KEYS[item.code] ?? '');
    }
  }

  function setActive(index) {
    activeIndex = (index + options.length) % options.length;
    options.forEach(({ option }, i) => option.classList.toggle('is-active', i === activeIndex));
    panel.setAttribute('aria-activedescendant', options[activeIndex].option.id);
    options[activeIndex].option.scrollIntoView({ block: 'nearest' });
  }

  function isOpen() {
    return !panel.hidden;
  }

  function open() {
    if (isOpen()) return;
    panel.hidden = false;
    root.classList.add('is-open');
    button.setAttribute('aria-expanded', 'true');
    setActive(
      Math.max(
        0,
        options.findIndex((item) => item.code === getLanguage()),
      ),
    );
    panel.focus();
    document.addEventListener('pointerdown', onOutsidePointer, true);
  }

  function close({ restoreFocus = true } = {}) {
    if (!isOpen()) return;
    panel.hidden = true;
    root.classList.remove('is-open');
    button.setAttribute('aria-expanded', 'false');
    panel.removeAttribute('aria-activedescendant');
    document.removeEventListener('pointerdown', onOutsidePointer, true);
    if (restoreFocus) button.focus();
  }

  function choose(index) {
    setLanguage(options[index].code);
    close();
  }

  function onOutsidePointer(event) {
    if (!root.contains(event.target)) close({ restoreFocus: false });
  }

  button.addEventListener('click', () => (isOpen() ? close() : open()));
  button.addEventListener('keydown', (event) => {
    if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(event.key)) {
      event.preventDefault();
      open();
      if (event.key === 'ArrowUp') setActive(options.length - 1);
    }
  });

  panel.addEventListener('keydown', (event) => {
    switch (event.key) {
      case 'ArrowDown':
        setActive(activeIndex + 1);
        break;
      case 'ArrowUp':
        setActive(activeIndex - 1);
        break;
      case 'Home':
        setActive(0);
        break;
      case 'End':
        setActive(options.length - 1);
        break;
      case 'Enter':
      case ' ':
        choose(activeIndex);
        break;
      case 'Escape':
        close();
        break;
      case 'Tab':
        close({ restoreFocus: false });
        return; // let focus move on
      default: {
        // Type-ahead: jump to the first language whose native name starts with the key.
        const key = event.key.toLowerCase();
        const match = options.findIndex(({ name, code }) =>
          [name.toLowerCase(), code].some((value) => value.startsWith(key)),
        );
        if (event.key.length === 1 && match !== -1) setActive(match);
        else return;
      }
    }
    event.preventDefault();
  });

  options.forEach(({ option }, index) => {
    option.addEventListener('pointermove', () => setActive(index));
    option.addEventListener('click', () => choose(index));
  });

  document.addEventListener('app:languagechange', render);
  render();
  return root;
}
