import { verifyEmail } from '../api/auth.js';
import { ApiError } from '../api/client.js';
import { t, setLanguage, detectLanguage } from '../i18n/index.js';
import { mountAuthShell } from '../components/auth-shell.js';
import { linkErrorMessage } from '../utils/errors.js';
import { icon } from '../utils/dom.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'verify.documentTitle' });

const statusEl = document.querySelector('#verify-status');
const detailEl = document.querySelector('#verify-detail');
const homeLink = document.querySelector('#verify-home');
const iconEl = document.querySelector('#verify-icon');

const STATE_ICONS = { ok: 'check_circle', error: 'error' };

function show(kind, titleKey, detail) {
  statusEl.dataset.i18n = titleKey; // keeps the message translated if the language changes
  statusEl.textContent = t(titleKey);
  statusEl.dataset.state = kind;
  iconEl.dataset.state = kind;
  iconEl.replaceChildren(
    STATE_ICONS[kind]
      ? icon(STATE_ICONS[kind], 'icon--lg')
      : Object.assign(document.createElement('span'), { className: 'spinner spinner--lg' }),
  );
  if (detail) {
    detailEl.hidden = false;
    detailEl.textContent = detail;
  } else {
    detailEl.hidden = true;
    detailEl.textContent = '';
  }
  homeLink.hidden = kind !== 'ok';
}

async function main() {
  const token = new URLSearchParams(window.location.search).get('token');
  if (!token) {
    show('error', 'verify.missingToken');
    return;
  }

  show('pending', 'verify.working');
  try {
    await verifyEmail(token);
    show('ok', 'verify.success');
  } catch (error) {
    const message = error instanceof ApiError ? linkErrorMessage(error) : t('error.generic');
    show('error', 'verify.failed', message);
  }
}

main();
