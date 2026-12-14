import { logout, requireAuth } from '../api/auth.js';
import { apiRequest, ApiError } from '../api/client.js';
import { mountAppShell } from '../components/app-shell.js';
import { setLanguage, t } from '../i18n/index.js';
import { errorMessage } from '../utils/errors.js';
import { confirmAction } from '../components/confirm-dialog.js';
import { initPublicProfile } from './account-public-profile.js';

const profileForm = document.getElementById('profile-form');
const passwordForm = document.getElementById('password-form');
const deleteForm = document.getElementById('delete-form');
const profileEmail = document.getElementById('profile-email');
const profileMessage = document.getElementById('profile-message');
const passwordMessage = document.getElementById('password-message');
const deleteMessage = document.getElementById('delete-message');
const usageChat = document.getElementById('usage-chat');
const usageEmbedding = document.getElementById('usage-embedding');
const usageWebSearch = document.getElementById('usage-web-search');
const usageMessage = document.getElementById('usage-message');
const logoutButton = document.getElementById('account-logout');

logoutButton.addEventListener('click', async () => {
  logoutButton.disabled = true;
  try {
    await logout();
  } catch {
    // The session may already be gone; go to the login page either way.
  }
  window.location.assign('/login.html');
});

function showFieldMessage(element, text, kind) {
  element.textContent = text;
  element.className = kind === 'success' ? 'form-success' : 'form-error';
  element.hidden = !text;
}

async function changePassword(current_password, new_password) {
  return apiRequest('/account/password', {
    method: 'PATCH',
    body: { current_password, new_password },
  });
}

async function updateProfile(display_name, ui_language) {
  return apiRequest('/account/profile', {
    method: 'PATCH',
    body: { display_name, ui_language },
  });
}

async function deleteAccount(password) {
  return apiRequest('/account', { method: 'DELETE', body: { password } });
}

function fillProfile(user) {
  profileEmail.value = user.email;
  document.getElementById('profile-username').value = user.username ?? '';
  profileForm.display_name.value = user.display_name;
  profileForm.ui_language.value = user.ui_language;
}

function formatTokens(value) {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(value);
}

function fillUsageBucket(element, bucket) {
  if (bucket.unlimited) {
    element.textContent = t('account.usageUnlimited', { used: formatTokens(bucket.used) });
    return;
  }
  element.textContent = t('account.usageUsedOf', {
    used: formatTokens(bucket.used),
    limit: formatTokens(bucket.limit),
  });
}

async function loadUsage() {
  try {
    const data = await apiRequest('/account/usage');
    fillUsageBucket(usageChat, data.chat);
    fillUsageBucket(usageEmbedding, data.embedding);
    if (data.web_search?.unlimited) {
      fillUsageBucket(usageWebSearch, data.web_search);
    } else if (data.web_search) {
      usageWebSearch.textContent = t('account.usageSearchesOf', {
        used: formatTokens(data.web_search.used),
        limit: formatTokens(data.web_search.limit),
      });
    }
    usageMessage.hidden = true;
  } catch (error) {
    usageMessage.hidden = false;
    usageMessage.textContent = error instanceof ApiError ? errorMessage(error) : t('error.generic');
  }
}

async function init() {
  const user = await requireAuth();
  mountAppShell({ activeNav: 'account', titleKey: 'account.documentTitle', user });
  fillProfile(user);
  applyPasswordState(user);
  await Promise.all([initPublicProfile(), loadUsage()]);
}

/** Accounts created with Google have no password yet: no "current password" is asked for. */
function applyPasswordState(user) {
  if (user.has_password !== false) return;
  document.getElementById('password-google-note').hidden = false;
  const title = document.getElementById('password-title');
  title.dataset.i18n = 'account.setPasswordTitle';
  title.textContent = t('account.setPasswordTitle');
  const submit = document.querySelector('#password-form [type="submit"]');
  submit.dataset.i18n = 'account.setPasswordSubmit';
  submit.textContent = t('account.setPasswordSubmit');
  for (const id of ['password-current-field', 'delete-password-field']) {
    const field = document.getElementById(id);
    field.hidden = true;
    field.querySelector('input').required = false;
  }
}

profileForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  showFieldMessage(profileMessage, '', 'success');

  const display_name = profileForm.display_name.value.trim();
  const ui_language = profileForm.ui_language.value;
  const button = profileForm.querySelector('[type="submit"]');
  button.disabled = true;
  try {
    const data = await updateProfile(display_name, ui_language);
    fillProfile(data.user);
    setLanguage(data.user.ui_language);
    showFieldMessage(profileMessage, t('account.profileSaved'), 'success');
  } catch (error) {
    showFieldMessage(
      profileMessage,
      error instanceof ApiError ? errorMessage(error) : t('error.generic'),
      'error',
    );
  } finally {
    button.disabled = false;
  }
});

passwordForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  showFieldMessage(passwordMessage, '', 'success');

  const current_password = passwordForm.current_password.value;
  const new_password = passwordForm.new_password.value;
  const button = passwordForm.querySelector('[type="submit"]');
  button.disabled = true;
  try {
    await changePassword(current_password, new_password);
    window.location.assign('/login.html');
  } catch (error) {
    showFieldMessage(
      passwordMessage,
      error instanceof ApiError ? errorMessage(error) : t('error.generic'),
      'error',
    );
    button.disabled = false;
  }
});

deleteForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (
    !(await confirmAction(t('account.deleteConfirm'), { confirmLabel: t('account.deleteSubmit') }))
  )
    return;
  showFieldMessage(deleteMessage, '', 'success');

  const password = deleteForm.password.value;
  const button = deleteForm.querySelector('[type="submit"]');
  button.disabled = true;
  try {
    await deleteAccount(password);
    window.location.assign('/login.html');
  } catch (error) {
    showFieldMessage(
      deleteMessage,
      error instanceof ApiError ? errorMessage(error) : t('error.generic'),
      'error',
    );
    button.disabled = false;
  }
});

init();
