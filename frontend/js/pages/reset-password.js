import { confirmPasswordReset, redirectIfAuthenticated } from '../api/auth.js';
import { ApiError } from '../api/client.js';
import { detectLanguage, setLanguage, t } from '../i18n/index.js';
import { mountAuthShell, passwordProblem, setBusy } from '../components/auth-shell.js';
import { linkErrorMessage, serverPasswordMessage } from '../utils/errors.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'auth.resetDocumentTitle' });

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
  // A reset link from the e-mail works even in a browser that is already signed in.
  if (!token) {
    await redirectIfAuthenticated();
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
  const problem = passwordProblem(new_password);
  if (problem) {
    showError(problem);
    form.new_password.focus();
    return;
  }
  if (new_password !== confirm_password) {
    showError(t('auth.passwordMismatch'));
    return;
  }

  setBusy(submitButton, true);
  try {
    await confirmPasswordReset(token, new_password);
    showSuccess();
  } catch (error) {
    showError(
      serverPasswordMessage(error) ??
        (error instanceof ApiError ? linkErrorMessage(error) : t('error.generic')),
    );
    setBusy(submitButton, false);
  }
});

init();
