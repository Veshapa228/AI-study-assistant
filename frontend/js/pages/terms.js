import { detectLanguage, getLanguage, setLanguage, t } from '../i18n/index.js';
import { mountAuthShell } from '../components/auth-shell.js';
import { el } from '../utils/dom.js';
import { TERMS } from './terms-content.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'terms.documentTitle' });

const body = document.getElementById('terms-body');

// The terms are long-form text, so each language keeps its own copy instead of i18n keys.
function render() {
  const sections = TERMS[getLanguage()] ?? TERMS.en;
  body.replaceChildren(
    ...sections.map(([heading, ...paragraphs]) =>
      el('section', { className: 'legal-card__section' }, [
        el('h2', { text: heading }),
        ...paragraphs.map((text) => el('p', { text })),
      ]),
    ),
  );
  document.title = t('terms.documentTitle');
}

render();
document.addEventListener('app:languagechange', render);
