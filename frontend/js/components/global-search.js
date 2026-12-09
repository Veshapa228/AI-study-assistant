// Top-bar global search panel (FR-SEARCH-1).

import { searchMaterials } from '../api/search.js';
import { t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

const TYPE_ICON = {
  subject: 'menu_book',
  document: 'description',
  note: 'description',
  quiz: 'quiz',
  deck: 'style',
};

/**
 * @param {HTMLElement} mountPoint
 */
export function mountGlobalSearch(mountPoint) {
  const input = el('input', {
    className: 'search-box__input',
    attrs: {
      type: 'search',
      id: 'global-search-input',
      autocomplete: 'off',
      spellcheck: 'false',
      'data-i18n-attr': 'placeholder:search.placeholder;aria-label:search.label',
      'aria-controls': 'global-search-results',
      'aria-expanded': 'false',
      'aria-autocomplete': 'list',
    },
  });

  const results = el('div', {
    className: 'search-box__results',
    attrs: {
      id: 'global-search-results',
      role: 'listbox',
      hidden: '',
    },
  });

  const box = el('div', { className: 'search-box' }, [
    el('div', { className: 'search-box__field' }, [icon('search', 'icon--sm'), input]),
    results,
  ]);
  mountPoint.replaceChildren(box);

  /** @type {AbortController|null} */
  let controller = null;
  /** @type {ReturnType<typeof setTimeout>|null} */
  let timer = null;
  let activeIndex = -1;

  function hitLinks() {
    return [...results.querySelectorAll('.search-box__hit')];
  }

  function setActive(index) {
    const hits = hitLinks();
    hits.forEach((hit, i) => {
      const isActive = i === index;
      hit.classList.toggle('is-active', isActive);
      hit.setAttribute('aria-selected', String(isActive));
    });
    activeIndex = index;
    if (index >= 0 && hits[index]) {
      hits[index].scrollIntoView({ block: 'nearest' });
      input.setAttribute('aria-activedescendant', hits[index].id);
    } else {
      input.removeAttribute('aria-activedescendant');
    }
  }

  function closeResults() {
    results.hidden = true;
    results.replaceChildren();
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    activeIndex = -1;
  }

  function openResults() {
    results.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  }

  function renderEmpty(messageKey) {
    openResults();
    activeIndex = -1;
    results.replaceChildren(
      el('p', { className: 'search-box__empty text-body-sm text-muted', text: t(messageKey) }),
    );
  }

  function renderGroups(groups) {
    if (!groups.length) {
      renderEmpty('search.noResults');
      return;
    }
    openResults();
    let hitIndex = 0;
    results.replaceChildren(
      ...groups.map((group) =>
        el('section', { className: 'search-box__group' }, [
          el('h3', {
            className: 'search-box__group-title',
            text: t(`search.type.${group.resource_type}`),
          }),
          el(
            'ul',
            { className: 'search-box__list' },
            group.items.map((item) => {
              const id = `global-search-hit-${hitIndex}`;
              hitIndex += 1;
              return el('li', {}, [
                el(
                  'a',
                  {
                    className: 'search-box__hit',
                    attrs: {
                      id,
                      href: item.href,
                      role: 'option',
                      'aria-selected': 'false',
                    },
                  },
                  [
                    icon(TYPE_ICON[item.resource_type] ?? 'search', 'icon--sm'),
                    el('span', { text: item.title }),
                  ],
                ),
              ]);
            }),
          ),
        ]),
      ),
    );
    setActive(-1);
  }

  async function runSearch(query) {
    controller?.abort();
    controller = new AbortController();
    const { signal } = controller;
    try {
      const data = await searchMaterials(query, { signal });
      if (signal.aborted) return;
      renderGroups(data.groups);
    } catch (error) {
      if (signal.aborted) return;
      openResults();
      activeIndex = -1;
      results.replaceChildren(
        el('p', {
          className: 'search-box__empty text-body-sm text-muted',
          text: errorMessage(error),
        }),
      );
    }
  }

  input.addEventListener('input', () => {
    const query = input.value.trim();
    if (timer) clearTimeout(timer);
    if (!query) {
      closeResults();
      return;
    }
    timer = setTimeout(() => {
      void runSearch(query);
    }, 250);
  });

  input.addEventListener('keydown', (event) => {
    const hits = hitLinks();
    if (event.key === 'Escape') {
      closeResults();
      input.blur();
      return;
    }
    if (results.hidden || !hits.length) return;
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive(activeIndex < hits.length - 1 ? activeIndex + 1 : 0);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive(activeIndex > 0 ? activeIndex - 1 : hits.length - 1);
    } else if (event.key === 'Enter' && activeIndex >= 0) {
      event.preventDefault();
      hits[activeIndex]?.click();
    }
  });

  document.addEventListener('click', (event) => {
    if (!box.contains(/** @type {Node} */ (event.target))) {
      closeResults();
    }
  });

  document.addEventListener('app:languagechange', () => {
    const query = input.value.trim();
    if (query && !results.hidden) {
      void runSearch(query);
    }
  });
}
