import { register, redirectIfAuthenticated } from '../api/auth.js';
import { ApiError } from '../api/client.js';
import { detectLanguage, getLanguage, setLanguage, t } from '../i18n/index.js';
import { mountAuthShell, passwordProblem, setBusy } from '../components/auth-shell.js';
import { errorMessage, serverPasswordMessage } from '../utils/errors.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'auth.registerDocumentTitle' });

const form = document.getElementById('register-form');
const messageEl = document.getElementById('register-message');
const successEl = document.getElementById('register-success');
const submitButton = form.querySelector('[type="submit"]');
const languageSelect = document.getElementById('register-language');

languageSelect.value = getLanguage();
// Picking the account language also previews the interface in that language.
languageSelect.addEventListener('change', () => setLanguage(languageSelect.value));
document.addEventListener('app:languagechange', () => {
  languageSelect.value = getLanguage();
});

function showError(text) {
  messageEl.textContent = text;
  messageEl.className = 'form-error';
  messageEl.hidden = false;
  successEl.hidden = true;
}

function showSuccess(text) {
  successEl.textContent = text;
  successEl.hidden = false;
  messageEl.hidden = true;
  form.hidden = true;
}

async function init() {
  await redirectIfAuthenticated();
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  messageEl.hidden = true;

  const email = form.email.value.trim();
  const display_name = form.display_name.value.trim();
  const password = form.password.value;
  const ui_language = form.ui_language.value;
  if (!email || !display_name || !password) return;
  const problem = passwordProblem(password);
  if (problem) {
    showError(problem);
    form.password.focus();
    return;
  }

  setBusy(submitButton, true);
  try {
    await register({ email, password, display_name, ui_language });
    showSuccess(t('auth.registerSuccess'));
  } catch (error) {
    showError(
      serverPasswordMessage(error) ??
        (error instanceof ApiError ? errorMessage(error) : t('error.generic')),
    );
    setBusy(submitButton, false);
  }
});

init();
