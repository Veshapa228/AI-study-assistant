// Dialog for sending a copy of a note, quiz or flashcard deck to friends. The user ticks
// friends, adds an optional message and sends; each friend gets the item in "Shared with you"
// on their Friends page.

import { listFriends, shareItem } from '../api/social.js';
import { createNoteLink, deleteNoteLink } from '../api/study.js';
import { avatar } from './avatar.js';
import { t } from '../i18n/index.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

export { avatar } from './avatar.js';

let dialogApi = null;

/** Full address of a note's public page. */
export function noteLinkUrl(token) {
  return `${window.location.origin}/shared-note.html?t=${encodeURIComponent(token)}`;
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

  // Public link (notes only): anyone with the link can read the note, without signing in.
  const linkTitle = el('p', { className: 'share-dialog__label' });
  const linkText = el('p', { className: 'text-body-sm text-muted' });
  const linkBody = el('div', { className: 'share-link__body' });
  const linkSection = el('section', { className: 'share-link' }, [
    el('div', { className: 'share-link__head' }, [
      icon('link', 'share-link__icon'),
      el('div', {}, [linkTitle, linkText]),
    ]),
    linkBody,
  ]);
  const friendsTitle = el('p', { className: 'share-dialog__label' });

  function renderLink() {
    linkTitle.textContent = t('share.link.title');
    const token = current?.shareToken ?? null;
    linkText.textContent = t(token ? 'share.link.on' : 'share.link.off');
    if (!token) {
      linkBody.replaceChildren(
        el(
          'button',
          {
            className: 'button button--secondary button--sm',
            attrs: { type: 'button' },
            on: { click: (event) => void setLink(event.currentTarget, true) },
          },
          [icon('add_link', 'icon--sm'), el('span', { text: t('share.link.create') })],
        ),
      );
      return;
    }
    const url = noteLinkUrl(token);
    const input = el('input', {
      className: 'share-link__url',
      attrs: { type: 'text', readonly: '', value: url, 'aria-label': t('share.link.title') },
      on: { focus: (event) => event.currentTarget.select() },
    });
    const copyLabel = el('span', { text: t('share.link.copy') });
    const copy = el(
      'button',
      {
        className: 'button button--primary button--sm',
        attrs: { type: 'button' },
        on: {
          click: async () => {
            try {
              await navigator.clipboard.writeText(url);
            } catch {
              input.select();
              document.execCommand?.('copy');
            }
            copyLabel.textContent = t('share.link.copied');
            window.setTimeout(() => (copyLabel.textContent = t('share.link.copy')), 1600);
          },
        },
      },
      [icon('content_copy', 'icon--sm'), copyLabel],
    );
    const open = el(
      'a',
      {
        className: 'icon-button',
        attrs: {
          href: url,
          target: '_blank',
          rel: 'noopener',
          'aria-label': t('share.link.open'),
          title: t('share.link.open'),
        },
      },
      [icon('open_in_new')],
    );
    const off = el('button', {
      className: 'button button--ghost button--sm share-link__off',
      attrs: { type: 'button' },
      text: t('share.link.turnOff'),
      on: { click: (event) => void setLink(event.currentTarget, false) },
    });
    linkBody.replaceChildren(el('div', { className: 'share-link__row' }, [input, copy, open]), off);
  }

  async function setLink(button, on) {
    if (!current) return;
    showError('');
    setBusy(button, true);
    try {
      if (on) {
        const result = await createNoteLink(current.itemId);
        current.shareToken = result.share_token;
      } else {
        await deleteNoteLink(current.itemId);
        current.shareToken = null;
      }
      current.onLinkChange?.(current.shareToken);
      renderLink();
    } catch (error) {
      setBusy(button, false);
      showError(errorMessage(error));
    }
  }

  const form = el('form', { className: 'modal__panel', attrs: { novalidate: '' } }, [
    el('div', { className: 'generate-dialog__heading' }, [heading, subtitle]),
    linkSection,
    friendsTitle,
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
    subtitle.textContent = current
      ? t(current.itemType === 'note' ? 'share.subtitleNote' : 'share.subtitle', {
          title: current.title,
        })
      : '';
    listLabel.textContent = t('share.chooseFriends');
    const linkable = current?.itemType === 'note';
    linkSection.hidden = !linkable;
    friendsTitle.hidden = !linkable;
    listLabel.hidden = linkable; // the "Send a copy to friends" title says it already
    friendsTitle.textContent = t('share.friendsTitle');
    if (linkable) renderLink();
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
 * Notes also get a public link section; pass `shareToken` (current token or null) and
 * `onLinkChange(token)` to keep the page in step when the link is turned on or off.
 * @param {{itemType: 'note'|'quiz'|'deck', itemId: string, title: string,
 *   shareToken?: string|null, onLinkChange?: (token: string|null) => void}} item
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
