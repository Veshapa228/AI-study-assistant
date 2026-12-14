// The "Public profile" card on the account page: profile picture, "about me", who can see
// the profile and which subjects it lists.

import { deleteAvatar, getMyProfile, updateMyProfile, uploadAvatar } from '../api/profiles.js';
import { avatar } from '../components/avatar.js';
import { t } from '../i18n/index.js';
import { el, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

const MAX_SUBJECTS = 12;
const MAX_PHOTO_BYTES = 5 * 1024 * 1024;

const form = document.getElementById('public-profile-form');
const preview = document.getElementById('avatar-preview');
const fileInput = document.getElementById('avatar-file');
const removeButton = document.getElementById('avatar-remove');
const bioInput = document.getElementById('profile-bio');
const bioCount = document.getElementById('profile-bio-count');
const visibilitySelect = document.getElementById('profile-visibility');
const subjectList = document.getElementById('profile-subjects');
const message = document.getElementById('public-profile-message');
const saveButton = document.getElementById('public-profile-save');
const viewLink = document.getElementById('public-profile-view');

let current = null;

function showMessage(text, kind = 'success') {
  message.textContent = text;
  message.className = kind === 'success' ? 'form-success' : 'form-error';
  message.hidden = !text;
}

function updateCount() {
  bioCount.textContent = `${bioInput.value.length}/300`;
}

function renderAvatar() {
  preview.replaceChildren(avatar(current.user, 'avatar--xl'));
  removeButton.hidden = !current.user.avatar_url;
  // Keep the top bar picture in step without a reload.
  document.dispatchEvent(new CustomEvent('app:avatarchange', { detail: current.user }));
}

function checkedCount() {
  return subjectList.querySelectorAll('input:checked').length;
}

function updateSubjectLimit() {
  const full = checkedCount() >= MAX_SUBJECTS;
  for (const box of subjectList.querySelectorAll('input')) {
    box.disabled = full && !box.checked;
  }
}

function renderSubjects() {
  if (!current.subjects.length) {
    subjectList.replaceChildren(
      el('li', { className: 'profile-subject-picker__empty' }, [
        el('span', { text: `${t('account.subjectsNone')} ` }),
        el('a', { attrs: { href: '/subjects.html' }, text: t('account.subjectsCreate') }),
      ]),
    );
    return;
  }
  subjectList.replaceChildren(
    ...current.subjects.map((subject) => {
      const id = `profile-subject-${subject.id}`;
      return el('li', {}, [
        el('label', { className: 'profile-subject-picker__item', attrs: { for: id } }, [
          el('input', {
            attrs: {
              type: 'checkbox',
              id,
              value: subject.id,
              ...(subject.shown ? { checked: '' } : {}),
            },
            on: { change: updateSubjectLimit },
          }),
          el('span', { className: 'profile-subject-picker__name', text: subject.name }),
        ]),
      ]);
    }),
  );
  updateSubjectLimit();
}

function render() {
  bioInput.value = current.bio ?? '';
  visibilitySelect.value = current.visibility;
  if (current.user.username) {
    viewLink.href = `/profile.html?u=${encodeURIComponent(current.user.username)}`;
  }
  updateCount();
  renderAvatar();
  renderSubjects();
}

fileInput.addEventListener('change', async () => {
  const file = fileInput.files?.[0];
  fileInput.value = '';
  if (!file) return;
  if (file.size > MAX_PHOTO_BYTES) {
    showMessage(t('account.photoTooLarge'), 'error');
    return;
  }
  showMessage('');
  preview.classList.add('is-uploading');
  try {
    current = await uploadAvatar(file);
    renderAvatar();
    showMessage(t('account.photoSaved'));
  } catch (error) {
    showMessage(errorMessage(error), 'error');
  } finally {
    preview.classList.remove('is-uploading');
  }
});

removeButton.addEventListener('click', async () => {
  setBusy(removeButton, true);
  try {
    current = await deleteAvatar();
    renderAvatar();
    showMessage(t('account.photoRemoved'));
  } catch (error) {
    showMessage(errorMessage(error), 'error');
  } finally {
    setBusy(removeButton, false);
  }
});

bioInput.addEventListener('input', updateCount);

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  showMessage('');
  setBusy(saveButton, true);
  try {
    current = await updateMyProfile({
      bio: bioInput.value,
      visibility: visibilitySelect.value,
      shown_subject_ids: [...subjectList.querySelectorAll('input:checked')].map((box) => box.value),
    });
    render();
    showMessage(t('account.publicSaved'));
  } catch (error) {
    showMessage(errorMessage(error), 'error');
  } finally {
    setBusy(saveButton, false);
  }
});

document.addEventListener('app:languagechange', () => {
  if (current) renderSubjects();
});

export async function initPublicProfile() {
  try {
    current = await getMyProfile();
    render();
    if (window.location.hash === '#public-profile') {
      document.getElementById('public-profile').scrollIntoView({ block: 'start' });
      bioInput.focus({ preventScroll: true });
    }
  } catch (error) {
    showMessage(errorMessage(error), 'error');
  }
}
