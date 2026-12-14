// Pieces shared by the docked chat windows and the full Messages page: reply quotes,
// photo and file attachments, and the composer's "replying to" / "attached file" bar.

import { sendAttachment, sendMessage } from '../api/messages.js';
import { t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';
import { avatar } from './avatar.js';

export const ATTACHMENT_MAX_BYTES = 10 * 1024 * 1024;
// What the file picker offers; the server checks the real type of every file again.
export const ATTACHMENT_ACCEPT =
  'image/png,image/jpeg,image/gif,image/webp,.pdf,.docx,.pptx,.xlsx,.txt,.md,.csv,.zip';
const QUOTE_CHARS = 90;

export function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function shorten(text, limit = QUOTE_CHARS) {
  return text.length > limit ? `${text.slice(0, limit)}…` : text;
}

/**
 * Who a conversation is with, shaped like a user (display_name, avatar_url...): the other
 * person, or for a group its name, with `members` so senders can be named.
 */
export function threadPeer(thread) {
  if (!thread.is_group) return thread.user;
  return {
    id: thread.id,
    display_name: thread.title,
    username: null,
    avatar_url: null,
    isGroup: true,
    members: thread.members || [],
    ownerId: thread.owner_id,
  };
}

/** The round picture of a conversation: the person's avatar, or a group icon. */
export function peerAvatar(peer, extraClass = '') {
  if (!peer.isGroup) return avatar(peer, extraClass);
  return el(
    'span',
    {
      className: `avatar avatar--group ${extraClass}`.trim(),
      attrs: { 'aria-hidden': 'true' },
    },
    [icon('group')],
  );
}

/** The name of whoever sent a message in this conversation. */
export function senderName(senderId, me, peer) {
  if (senderId === me.id) return t('messages.you');
  if (peer.isGroup) {
    return peer.members.find((m) => m.id === senderId)?.display_name ?? t('groups.formerMember');
  }
  return peer.display_name;
}

/** The sender of a group message, shown above other people's bubbles. */
export function senderOf(senderId, peer) {
  return peer.isGroup ? (peer.members.find((m) => m.id === senderId) ?? null) : null;
}

/** The text of a message for previews, or the file name when it is only a file. */
export function messageSummary(message) {
  if (message.deleted) return t('messages.deleted');
  if (message.body) return message.body;
  if (message.attachment) {
    return message.attachment.is_image
      ? `📷 ${t('messages.photo')}`
      : `📎 ${message.attachment.name}`;
  }
  return '';
}

/** What a quoted message says, in one short line. */
function quoteText(reply) {
  if (reply.deleted) return t('messages.deleted');
  if (reply.body) return shorten(reply.body);
  if (reply.attachment_name) return `📎 ${reply.attachment_name}`;
  return '';
}

/**
 * Small quote above a reply, showing who wrote the original and what it said.
 * @param {object} reply - MessageOut.reply_to
 * @param {{ id: string }} me
 * @param {{ display_name: string }} other - The conversation's peer (see threadPeer).
 * @param {(id: number) => void} [onJump] - Scroll to the original message when clicked.
 */
export function replyQuote(reply, me, other, onJump) {
  const author = senderName(reply.sender_id, me, other);
  return el(
    'button',
    {
      className: 'msg-quote',
      attrs: { type: 'button', title: t('messages.jumpToOriginal') },
      on: { click: () => onJump?.(reply.id) },
    },
    [
      el('span', { className: 'msg-quote__author', text: author }),
      el('span', { className: 'msg-quote__text', text: quoteText(reply) }),
    ],
  );
}

/** A photo shown in the bubble, or a file card that downloads it. */
export function attachmentView(attachment) {
  if (attachment.is_image) {
    return el(
      'a',
      {
        className: 'msg-photo',
        attrs: { href: attachment.url, target: '_blank', rel: 'noopener', title: attachment.name },
      },
      [el('img', { attrs: { src: attachment.url, alt: attachment.name, loading: 'lazy' } })],
    );
  }
  return el(
    'a',
    {
      className: 'msg-file',
      attrs: { href: attachment.url, download: attachment.name, title: t('messages.download') },
    },
    [
      el('span', { className: 'msg-file__icon' }, [icon('description')]),
      el('span', { className: 'msg-file__text' }, [
        el('span', { className: 'msg-file__name', text: attachment.name }),
        el('span', { className: 'msg-file__size', text: formatBytes(attachment.size) }),
      ]),
    ],
  );
}

/**
 * The composer's extra state: the message being answered and the chosen file.
 * `bar` goes above the text box; `attachButton` and `fileInput` go next to it.
 * @param {{ onChange?: () => void, onError: (text: string) => void, other: object, me: object }} options
 */
export function createComposerExtras({ onChange, onError, me, other }) {
  let replyTo = null;
  let file = null;
  let previewUrl = '';

  const bar = el('div', { className: 'composer-extras' });
  bar.hidden = true;
  const fileInput = el('input', {
    className: 'visually-hidden',
    attrs: { type: 'file', accept: ATTACHMENT_ACCEPT, tabindex: '-1', 'aria-hidden': 'true' },
  });
  const attachButton = el(
    'button',
    {
      className: 'icon-button composer-attach',
      attrs: { type: 'button', 'aria-label': t('messages.attach'), title: t('messages.attach') },
      on: { click: () => fileInput.click() },
    },
    [icon('attach_file', 'icon--sm')],
  );

  const clearButton = (label, onClick) =>
    el(
      'button',
      {
        className: 'composer-extras__clear',
        attrs: { type: 'button', 'aria-label': label, title: label },
        on: { click: onClick },
      },
      [icon('close', 'icon--sm')],
    );

  function render() {
    const parts = [];
    if (replyTo) {
      const author = senderName(replyTo.sender_id, me, other);
      parts.push(
        el('div', { className: 'composer-extras__row' }, [
          icon('reply', 'icon--sm'),
          el('span', { className: 'composer-extras__text' }, [
            el('strong', { text: t('messages.replyingTo', { name: author }) }),
            el('span', {
              text: quoteText({ ...replyTo, attachment_name: replyTo.attachment?.name }),
            }),
          ]),
          clearButton(t('messages.cancelReply'), () => setReply(null)),
        ]),
      );
    }
    if (file) {
      parts.push(
        el('div', { className: 'composer-extras__row' }, [
          previewUrl
            ? el('img', {
                className: 'composer-extras__thumb',
                attrs: { src: previewUrl, alt: '' },
              })
            : icon('description', 'icon--sm'),
          el('span', { className: 'composer-extras__text' }, [
            el('strong', { text: file.name }),
            el('span', { text: formatBytes(file.size) }),
          ]),
          clearButton(t('messages.removeFile'), () => setFile(null)),
        ]),
      );
    }
    bar.replaceChildren(...parts);
    bar.hidden = parts.length === 0;
    onChange?.();
  }

  function setReply(message) {
    replyTo = message;
    render();
  }

  function setFile(next) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = '';
    if (next && next.size > ATTACHMENT_MAX_BYTES) {
      onError(t('error.reason.attachment_too_large'));
      next = null;
    }
    file = next;
    if (file && /^image\/(png|jpeg|gif|webp)$/.test(file.type))
      previewUrl = URL.createObjectURL(file);
    fileInput.value = '';
    render();
  }

  fileInput.addEventListener('change', () => setFile(fileInput.files?.[0] ?? null));

  /** Accept a pasted or dropped file. Returns true when one was taken. */
  function takeFile(dataTransfer) {
    const picked = dataTransfer?.files?.[0];
    if (!picked) return false;
    setFile(picked);
    return true;
  }

  /** Send the text with the reply and file, then reset. Returns the new message. */
  async function send(threadId, text) {
    const replyId = replyTo?.id ?? null;
    const message = file
      ? await sendAttachment(threadId, file, text, replyId)
      : await sendMessage(threadId, text, replyId);
    replyTo = null;
    setFile(null);
    return message;
  }

  return {
    bar,
    attachButton,
    fileInput,
    setReply,
    takeFile,
    send,
    hasFile: () => Boolean(file),
  };
}

/**
 * Small hover buttons on a message: reply for any message, delete for your own.
 * @param {{ mine: boolean, deleted: boolean, onReply: () => void, onDelete: () => void,
 *   onReport?: () => void }} options
 */
export function messageActions({ mine, deleted, onReply, onDelete, onReport }) {
  if (deleted) return null;
  const button = (name, label, onClick, extra = '') =>
    el(
      'button',
      {
        className: `msg-action ${extra}`.trim(),
        attrs: { type: 'button', 'aria-label': label, title: label },
        on: { click: onClick },
      },
      [icon(name, 'icon--sm')],
    );
  return el('div', { className: 'msg-actions' }, [
    button('reply', t('messages.reply'), onReply),
    mine ? button('delete', t('messages.delete'), onDelete, 'msg-action--danger') : null,
    !mine && onReport ? button('flag', t('messages.report'), onReport) : null,
  ]);
}
