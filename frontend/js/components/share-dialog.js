// Dialog for sending a copy of a note, quiz or flashcard deck to friends. The user ticks
// friends, adds an optional message and sends; each friend gets the item in "Shared with you"
// on their Friends page.

import { listFriends, shareItem } from '../api/social.js';
import { t } from '../i18n/index.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

let dialogApi = null;

function initials(name) {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join('') || '?'
  );
}

export function avatar(user, extraClass = '') {
  return el('span', {
    className: `avatar ${extraClass}`.trim(),
    text: initials(user.display_name),
    attrs: { 'aria-hidden': 'true' },
  });
}

function createDialog() {
  let current = null; // { itemType, itemId, title }
  let busy = false;

  const heading = el('h2', { attrs: { id: 'share-dialog-title' } });
  const subtitle = el('p', { className: 'text-body-sm text-muted' });
  const listLabel = el('p', { className: 'share-dialog__label' });
  const friendList = el('ul', { className: 'share-dialog__friends', attrs: { role: 'list' } });
  const messageLabel = el('label', { attrs: { for: 'share-dialog-message' } });
  const messageInput = el('textarea', {
    attrs: { id: 'share-dialog-message', rows: '2', maxlength: '500' },
  });
  const errorEl = el('p', { className: 'form-error', attrs: { role: 'alert' } });
  errorEl.hidden = true;
  const statusEl = el('p', { className: 'form-success', attrs: { role: 'status' } });
  const sendButton = el('button', {
    className: 'button button--primary',
    attrs: { type: 'submit' },
  });
  const cancelButton = el('button', {
    className: 'button button--secondary',
    attrs: { type: 'button' },
    on: { click: () => dialog.close() },
  });

  const form = el('form', { className: 'modal__panel', attrs: { novalidate: '' } }, [
    el('div', { className: 'generate-dialog__heading' }, [heading, subtitle]),
    listLabel,
    friendList,
    el('div', { className: 'form-field' }, [messageLabel, messageInput]),
    errorEl,
    statusEl,
    el('div', { className: 'form-actions' }, [sendButton, cancelButton]),
  ]);
  const dialog = el(
    'dialog',
    { className: 'modal share-dialog', attrs: { 'aria-labelledby': 'share-dialog-title' } },
    [form],
  );
  document.body.append(dialog);
  dialog.addEventListener('cancel', (event) => {
    if (busy) event.preventDefault();
  });

  function showError(message) {
    errorEl.textContent = message;
    errorEl.hidden = !message;
  }

  function selectedIds() {
    return [...friendList.querySelectorAll('input[type="checkbox"]:checked')].map(
      (box) => box.value,
    );
  }

  function updateSendState() {
    sendButton.disabled = busy || selectedIds().length === 0;
  }

  function translate() {
    heading.textContent = t(`share.title.${current?.itemType ?? 'note'}`);
    subtitle.textContent = current ? t('share.subtitle', { title: current.title }) : '';
    listLabel.textContent = t('share.chooseFriends');
    messageLabel.textContent = t('share.messageLabel');
    messageInput.placeholder = t('share.messagePlaceholder');
    sendButton.textContent = t('share.send');
    cancelButton.textContent = t('common.cancel');
  }

  async function loadFriends() {
    friendList.replaceChildren(el('li', { className: 'text-muted', text: t('common.loading') }));
    const data = await listFriends();
    if (!data.friends.length) {
      friendList.replaceChildren(
        el('li', { className: 'share-dialog__empty' }, [
          el('span', { text: `${t('share.noFriends')} ` }),
          el('a', { attrs: { href: '/friends.html' }, text: t('share.addFriends') }),
        ]),
      );
      return;
    }
    friendList.replaceChildren(
      ...data.friends.map(({ user }) => {
        const box = el('input', {
          attrs: { type: 'checkbox', value: user.id, id: `share-friend-${user.id}` },
          on: { change: updateSendState },
        });
        return el('li', {}, [
          el(
            'label',
            { className: 'share-dialog__friend', attrs: { for: `share-friend-${user.id}` } },
            [
              box,
              avatar(user),
              el('span', { className: 'share-dialog__names' }, [
                el('span', { className: 'share-dialog__name', text: user.display_name }),
                user.username
                  ? el('span', { className: 'text-muted', text: `@${user.username}` })
                  : null,
              ]),
              icon('check_circle', 'share-dialog__check'),
            ],
          ),
        ]);
      }),
    );
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const recipientIds = selectedIds();
    if (!current || !recipientIds.length) return;
    showError('');
    busy = true;
    setBusy(sendButton, true);
    try {
      const result = await shareItem({
        itemType: current.itemType,
        itemId: current.itemId,
        recipientIds,
        message: messageInput.value.trim(),
      });
      statusEl.textContent = t('share.sent', { count: result.sent });
      window.setTimeout(() => dialog.close(), 1200);
    } catch (error) {
      showError(errorMessage(error));
    } finally {
      busy = false;
      setBusy(sendButton, false);
      updateSendState();
    }
  });

  document.addEventListener('app:languagechange', translate);

  return {
    async open(item) {
      current = item;
      messageInput.value = '';
      statusEl.textContent = '';
      showError('');
      translate();
      sendButton.disabled = true;
      dialog.showModal();
      try {
        await loadFriends();
      } catch (error) {
        friendList.replaceChildren();
        showError(errorMessage(error));
      }
      updateSendState();
    },
  };
}

/**
 * Open the share dialog for one item.
 * @param {{itemType: 'note'|'quiz'|'deck', itemId: string, title: string}} item
 */
export function openShareDialog(item) {
  dialogApi ??= createDialog();
  return dialogApi.open(item);
}

/** A small "Share" button for study cards. */
export function shareButton(item) {
  return el(
    'button',
    {
      className: 'button button--secondary button--sm',
      attrs: { type: 'button' },
      on: { click: () => void openShareDialog(item) },
    },
    [icon('share', 'icon--sm'), el('span', { text: t('share.button') })],
  );
}
