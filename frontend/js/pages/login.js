import { login, redirectIfAuthenticated } from '../api/auth.js';
import { ApiError } from '../api/client.js';
import { detectLanguage, hasTranslation, setLanguage, t } from '../i18n/index.js';
import { mountAuthShell, setBusy } from '../components/auth-shell.js';
import { errorMessage } from '../utils/errors.js';
import { mountGoogleButton } from '../components/google-button.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'auth.loginDocumentTitle' });

const form = document.getElementById('login-form');
const messageEl = document.getElementById('login-message');
const submitButton = form.querySelector('[type="submit"]');

function showError(text) {
  messageEl.textContent = text;
  messageEl.className = 'form-error';
  messageEl.hidden = false;
}

function clearMessage() {
  messageEl.hidden = true;
  messageEl.textContent = '';
}

async function init() {
  await redirectIfAuthenticated();
  void mountGoogleButton(document.getElementById('google-signin'));
  // Coming back from Google with a problem: say what went wrong.
  const googleError = new URLSearchParams(window.location.search).get('google_error');
  if (googleError) {
    const key = `error.reason.${googleError}`;
    showError(t(hasTranslation(key) ? key : 'error.reason.google_failed'));
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  clearMessage();

  const email = form.email.value.trim();
  const password = form.password.value;
  if (!email || !password) return;

  setBusy(submitButton, true);
  try {
    await login(email, password);
    const params = new URLSearchParams(window.location.search);
    const next = params.get('next');
    const target = next && next.startsWith('/') && !next.startsWith('//') ? next : '/';
    window.location.assign(target);
  } catch (error) {
    // On this form a 401 means wrong credentials, not an expired session (shared error code).
    if (error instanceof ApiError && error.code === 'NOT_AUTHENTICATED') {
      showError(t('auth.invalidCredentials'));
    } else {
      showError(error instanceof ApiError ? errorMessage(error) : t('error.generic'));
    }
    setBusy(submitButton, false);
  }
});

init();
