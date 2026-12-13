import { checkUsername, register, redirectIfAuthenticated } from '../api/auth.js';
import { ApiError } from '../api/client.js';
import { detectLanguage, getLanguage, setLanguage, t } from '../i18n/index.js';
import { mountAuthShell, passwordProblem, setBusy } from '../components/auth-shell.js';
import { errorMessage, serverPasswordMessage } from '../utils/errors.js';
import { mountGoogleButton } from '../components/google-button.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'auth.registerDocumentTitle' });

const form = document.getElementById('register-form');
const messageEl = document.getElementById('register-message');
const successEl = document.getElementById('register-success');
const submitButton = form.querySelector('[type="submit"]');
const languageSelect = document.getElementById('register-language');
const usernameInput = document.getElementById('register-username');
const usernameStatus = document.getElementById('register-username-status');
const termsCheckbox = document.getElementById('register-terms');
const USERNAME_PATTERN = /^[a-z][a-z0-9_]{2,29}$/;
let usernameEdited = false;
let checkTimer = 0;
let checkSeq = 0;
let lastCheck = null; // { username, available, reason }

function cleanUsername() {
  return usernameInput.value.trim().replace(/^@/, '').toLowerCase();
}

function setUsernameStatus(state, text) {
  usernameStatus.hidden = !state;
  usernameStatus.className = `username-status${state ? ` is-${state}` : ''}`;
  usernameStatus.textContent = text;
  if (state === 'taken' || state === 'invalid') usernameInput.setAttribute('aria-invalid', 'true');
  else usernameInput.removeAttribute('aria-invalid');
}

// Ask the server whether the name is free shortly after the person stops typing.
function scheduleUsernameCheck() {
  window.clearTimeout(checkTimer);
  const username = cleanUsername();
  if (!username) {
    setUsernameStatus(null, '');
    return;
  }
  if (!USERNAME_PATTERN.test(username)) {
    setUsernameStatus('invalid', t('error.reason.username_format'));
    return;
  }
  setUsernameStatus('checking', t('auth.usernameChecking'));
  checkTimer = window.setTimeout(async () => {
    const seq = ++checkSeq;
    try {
      const result = await checkUsername(username);
      if (seq !== checkSeq) return;
      lastCheck = result;
      if (result.available)
        setUsernameStatus('ok', t('auth.usernameAvailable', { name: result.username }));
      else setUsernameStatus('taken', t(`error.reason.${result.reason || 'username_taken'}`));
    } catch {
      if (seq === checkSeq) setUsernameStatus(null, ''); // the server checks again on submit
    }
  }, 350);
}

// Suggest a username from the display name until the person types their own.
form.display_name.addEventListener('input', () => {
  if (usernameEdited) return;
  const suggestion = form.display_name.value
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^[^a-z]+|_+$/g, '')
    .slice(0, 30);
  usernameInput.value = USERNAME_PATTERN.test(suggestion) ? suggestion : '';
  scheduleUsernameCheck();
});
usernameInput.addEventListener('input', () => {
  usernameEdited = usernameInput.value.trim() !== '';
  scheduleUsernameCheck();
});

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
  void mountGoogleButton(document.getElementById('google-signin'));
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  messageEl.hidden = true;

  const email = form.email.value.trim();
  const display_name = form.display_name.value.trim();
  const username = cleanUsername();
  const password = form.password.value;
  const ui_language = form.ui_language.value;
  if (!email || !display_name || !password) return;
  if (!USERNAME_PATTERN.test(username)) {
    showError(t('error.reason.username_format'));
    usernameInput.setAttribute('aria-invalid', 'true');
    usernameInput.focus();
    return;
  }
  if (lastCheck && lastCheck.username === username && !lastCheck.available) {
    showError(t(`error.reason.${lastCheck.reason || 'username_taken'}`));
    usernameInput.focus();
    return;
  }
  if (!termsCheckbox.checked) {
    showError(t('error.reason.terms_required'));
    termsCheckbox.focus();
    return;
  }
  const problem = passwordProblem(password);
  if (problem) {
    showError(problem);
    form.password.focus();
    return;
  }

  setBusy(submitButton, true);
  try {
    await register({ email, password, display_name, username, ui_language, accept_terms: true });
    showSuccess(t('auth.registerSuccess'));
  } catch (error) {
    if (error instanceof ApiError && error.details?.field === 'username') {
      usernameInput.setAttribute('aria-invalid', 'true');
      usernameInput.focus();
    }
    showError(
      serverPasswordMessage(error) ??
        (error instanceof ApiError ? errorMessage(error) : t('error.generic')),
    );
    setBusy(submitButton, false);
  }
});

init();
