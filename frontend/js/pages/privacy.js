import { detectLanguage, getLanguage, setLanguage, t } from '../i18n/index.js';
import { mountAuthShell } from '../components/auth-shell.js';
import { el } from '../utils/dom.js';
import { PRIVACY } from './privacy-content.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'privacy.documentTitle' });

const body = document.getElementById('privacy-body');

// The policy is long-form text, so each language keeps its own copy instead of i18n keys.
function render() {
  const sections = PRIVACY[getLanguage()] ?? PRIVACY.en;
  body.replaceChildren(
    ...sections.map(([heading, ...paragraphs]) =>
      el('section', { className: 'legal-card__section' }, [
        el('h2', { text: heading }),
        ...paragraphs.map((text) => el('p', { text })),
      ]),
    ),
  );
  document.title = t('privacy.documentTitle');
}

render();
document.addEventListener('app:languagechange', render);
