// Last step for someone new who signed in with Google: choose a username, pick the interface
// language and accept the Terms. The Google details wait on the server for 15 minutes.

import { apiRequest, ApiError } from '../api/client.js';
import { checkUsername } from '../api/auth.js';
import { detectLanguage, getLanguage, setLanguage, t } from '../i18n/index.js';
import { mountAuthShell, setBusy } from '../components/auth-shell.js';
import { errorMessage } from '../utils/errors.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'googleSignup.documentTitle' });

const form = document.getElementById('google-signup-form');
const loading = document.getElementById('google-signup-loading');
const expired = document.getElementById('google-signup-expired');
const messageEl = document.getElementById('google-signup-message');
const usernameInput = document.getElementById('register-username');
const usernameStatus = document.getElementById('register-username-status');
const languageSelect = document.getElementById('register-language');
const termsCheckbox = document.getElementById('register-terms');
const submitButton = form.querySelector('[type="submit"]');
const USERNAME_PATTERN = /^[a-z][a-z0-9_]{2,29}$/;
let checkTimer = 0;
let checkSeq = 0;

function showError(text) {
  messageEl.textContent = text;
  messageEl.hidden = !text;
}

function cleanUsername() {
  return usernameInput.value.trim().replace(/^@/, '').toLowerCase();
}

function setStatus(state, text) {
  usernameStatus.hidden = !state;
  usernameStatus.className = `username-status${state ? ` is-${state}` : ''}`;
  usernameStatus.textContent = text;
  if (state === 'taken' || state === 'invalid') usernameInput.setAttribute('aria-invalid', 'true');
  else usernameInput.removeAttribute('aria-invalid');
}

function scheduleCheck() {
  window.clearTimeout(checkTimer);
  const username = cleanUsername();
  if (!username) return setStatus(null, '');
  if (!USERNAME_PATTERN.test(username)) {
    return setStatus('invalid', t('error.reason.username_format'));
  }
  setStatus('checking', t('auth.usernameChecking'));
  checkTimer = window.setTimeout(async () => {
    const seq = ++checkSeq;
    try {
      const result = await checkUsername(username);
      if (seq !== checkSeq) return;
      if (result.available) {
        setStatus('ok', t('auth.usernameAvailable', { name: result.username }));
      } else {
        setStatus('taken', t(`error.reason.${result.reason || 'username_taken'}`));
      }
    } catch {
      if (seq === checkSeq) setStatus(null, '');
    }
  }, 350);
}

function showExpired() {
  loading.hidden = true;
  form.hidden = true;
  expired.hidden = false;
}

usernameInput.addEventListener('input', scheduleCheck);
languageSelect.value = getLanguage();
languageSelect.addEventListener('change', () => setLanguage(languageSelect.value));

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  showError('');
  const username = cleanUsername();
  if (!USERNAME_PATTERN.test(username)) {
    showError(t('error.reason.username_format'));
    usernameInput.focus();
    return;
  }
  if (!termsCheckbox.checked) {
    showError(t('error.reason.terms_required'));
    termsCheckbox.focus();
    return;
  }
  setBusy(submitButton, true);
  try {
    const result = await apiRequest('/auth/google/complete', {
      method: 'POST',
      body: { username, accept_terms: true, ui_language: languageSelect.value },
    });
    window.location.assign(result.next || '/');
  } catch (error) {
    if (error instanceof ApiError && error.details?.reason === 'google_expired') {
      showExpired();
      return;
    }
    showError(error instanceof ApiError ? errorMessage(error) : t('error.generic'));
    if (error instanceof ApiError && error.details?.field === 'username') usernameInput.focus();
  } finally {
    setBusy(submitButton, false);
  }
});

async function init() {
  try {
    const pending = await apiRequest('/auth/google/pending');
    document.getElementById('google-email').value = pending.email;
    usernameInput.value = pending.suggested_username;
    loading.hidden = true;
    form.hidden = false;
    scheduleCheck();
    usernameInput.focus();
  } catch {
    showExpired();
  }
}

void init();
