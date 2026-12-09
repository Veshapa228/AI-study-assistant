import { apiRequest, ApiError } from '../api/client.js';
import { t, translatePage, setLanguage, detectLanguage } from '../i18n/index.js';
import { errorMessage } from '../utils/errors.js';

setLanguage(detectLanguage());
translatePage(document);

const statusEl = document.querySelector('#verify-status');
const detailEl = document.querySelector('#verify-detail');
const homeLink = document.querySelector('#verify-home');

function show(kind, titleKey, detail) {
  statusEl.textContent = t(titleKey);
  statusEl.dataset.state = kind;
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
    await apiRequest('/auth/verify-email', { method: 'POST', body: { token } });
    show('ok', 'verify.success');
  } catch (error) {
    const message = error instanceof ApiError ? errorMessage(error) : t('error.generic');
    show('error', 'verify.failed', message);
  }
}

main();
