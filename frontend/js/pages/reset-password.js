import { confirmPasswordReset, redirectIfAuthenticated } from '../api/auth.js';
import { ApiError } from '../api/client.js';
import { detectLanguage, setLanguage, t, translatePage } from '../i18n/index.js';
import { followSystemTheme } from '../theme.js';
import { errorMessage } from '../utils/errors.js';

setLanguage(detectLanguage());
document.title = t('auth.resetDocumentTitle');
translatePage();
followSystemTheme();

const token = new URLSearchParams(window.location.search).get('token');
const form = document.getElementById('reset-form');
const messageEl = document.getElementById('reset-message');
const successBlock = document.getElementById('reset-success');
const successText = document.getElementById('reset-success-text');
const loginLink = document.getElementById('reset-login-link');
const submitButton = form.querySelector('[type="submit"]');

function showError(text) {
  messageEl.textContent = text;
  messageEl.className = 'form-error';
  messageEl.hidden = false;
}

function showSuccess() {
  form.hidden = true;
  successText.textContent = t('auth.resetSuccess');
  successBlock.hidden = false;
  loginLink.hidden = false;
  document.querySelector('.auth-page__links')?.setAttribute('hidden', '');
}

async function init() {
  await redirectIfAuthenticated();
  if (!token) {
    form.hidden = true;
    showError(t('auth.missingResetToken'));
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  messageEl.hidden = true;

  const new_password = form.new_password.value;
  const confirm_password = form.confirm_password.value;
  if (!new_password) return;
  if (new_password !== confirm_password) {
    showError(t('auth.passwordMismatch'));
    return;
  }

  submitButton.disabled = true;
  try {
    await confirmPasswordReset(token, new_password);
    showSuccess();
  } catch (error) {
    showError(error instanceof ApiError ? errorMessage(error) : t('error.generic'));
    submitButton.disabled = false;
  }
});

init();
