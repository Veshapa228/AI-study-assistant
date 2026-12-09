import { requireAuth } from '../api/auth.js';
import { apiRequest, ApiError } from '../api/client.js';
import { mountAppShell } from '../components/app-shell.js';
import { setLanguage, t } from '../i18n/index.js';
import { errorMessage } from '../utils/errors.js';

const profileForm = document.getElementById('profile-form');
const passwordForm = document.getElementById('password-form');
const deleteForm = document.getElementById('delete-form');
const profileEmail = document.getElementById('profile-email');
const profileMessage = document.getElementById('profile-message');
const passwordMessage = document.getElementById('password-message');
const deleteMessage = document.getElementById('delete-message');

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
  profileForm.display_name.value = user.display_name;
  profileForm.ui_language.value = user.ui_language;
}

async function init() {
  const user = await requireAuth();
  mountAppShell({ activeNav: 'account', titleKey: 'account.documentTitle', user });
  fillProfile(user);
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
  if (!window.confirm(t('account.deleteConfirm'))) return;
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
