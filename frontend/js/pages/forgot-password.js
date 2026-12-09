import { redirectIfAuthenticated, requestPasswordReset } from '../api/auth.js';
import { ApiError } from '../api/client.js';
import { detectLanguage, setLanguage, t, translatePage } from '../i18n/index.js';
import { followSystemTheme } from '../theme.js';
import { errorMessage } from '../utils/errors.js';

setLanguage(detectLanguage());
document.title = t('auth.forgotDocumentTitle');
translatePage();
followSystemTheme();

const form = document.getElementById('forgot-form');
const messageEl = document.getElementById('forgot-message');
const submitButton = form.querySelector('[type="submit"]');

function showMessage(text, kind) {
  messageEl.textContent = text;
  messageEl.className = kind === 'success' ? 'form-success' : 'form-error';
  messageEl.hidden = false;
}

async function init() {
  await redirectIfAuthenticated();
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  messageEl.hidden = true;

  const email = form.email.value.trim();
  if (!email) return;

  submitButton.disabled = true;
  try {
    await requestPasswordReset(email);
    showMessage(t('auth.forgotSuccess'), 'success');
    form.hidden = true;
  } catch (error) {
    showMessage(error instanceof ApiError ? errorMessage(error) : t('error.generic'), 'error');
    submitButton.disabled = false;
  }
});

init();
