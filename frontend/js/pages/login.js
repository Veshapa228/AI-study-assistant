import { login, redirectIfAuthenticated } from '../api/auth.js';
import { ApiError } from '../api/client.js';
import { detectLanguage, setLanguage, t, translatePage } from '../i18n/index.js';
import { followSystemTheme } from '../theme.js';
import { errorMessage } from '../utils/errors.js';

setLanguage(detectLanguage());
document.title = t('auth.loginDocumentTitle');
translatePage();
followSystemTheme();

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
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  clearMessage();

  const email = form.email.value.trim();
  const password = form.password.value;
  if (!email || !password) return;

  submitButton.disabled = true;
  try {
    await login(email, password);
    const params = new URLSearchParams(window.location.search);
    const next = params.get('next');
    const target = next && next.startsWith('/') && !next.startsWith('//') ? next : '/';
    window.location.assign(target);
  } catch (error) {
    showError(error instanceof ApiError ? errorMessage(error) : t('error.generic'));
    submitButton.disabled = false;
  }
});

init();
