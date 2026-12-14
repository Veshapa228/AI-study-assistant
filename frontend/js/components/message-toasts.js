// Discord-style pop-ups in the bottom-right corner when a friend sends a new message.
// app-shell.js calls notifyNewMessages() whenever the unread count goes up.

import { listThreads } from '../api/messages.js';
import { t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';
import { messageSummary, peerAvatar, senderOf, threadPeer } from './message-parts.js';
import { chatDockAvailable, isThreadVisibleInDock, openChat } from './chat-dock.js';
import { getPreference } from '../preferences.js';

const SHOW_MS = 8000;
const MAX_TOASTS = 3;
const PREVIEW_CHARS = 140;

let region = null;
let seeded = false;
const lastShown = new Map(); // thread id -> newest message id already announced

function ensureRegion() {
  if (region?.isConnected) return region;
  region = el('section', {
    className: 'toast-region',
    attrs: { 'aria-live': 'polite', 'aria-label': t('messages.toastRegion') },
  });
  document.body.append(region);
  return region;
}

function openThreadId() {
  if (window.location.pathname !== '/messages.html' || document.hidden) return null;
  return new URLSearchParams(window.location.search).get('thread');
}

function dismiss(toast) {
  if (!toast.isConnected || toast.classList.contains('is-leaving')) return;
  toast.classList.add('is-leaving');
  window.setTimeout(() => toast.remove(), 200);
}

function showToast(thread) {
  const host = ensureRegion();
  const href = `/messages.html?thread=${encodeURIComponent(thread.id)}`;
  const peer = threadPeer(thread);
  const sender = senderOf(thread.last_message.sender_id, peer);
  const summary = messageSummary(thread.last_message);
  // In a group, say who wrote it: "Nino: see you at 5".
  const body = sender
    ? t('groups.senderPrefix', { name: sender.display_name, text: summary })
    : summary;
  const preview = body.length > PREVIEW_CHARS ? `${body.slice(0, PREVIEW_CHARS)}…` : body;
  const extra =
    thread.unread_count > 1 ? t('messages.toastMore', { count: thread.unread_count - 1 }) : '';
  const closeButton = el(
    'button',
    {
      className: 'toast__close',
      attrs: { type: 'button', 'aria-label': t('messages.toastClose') },
    },
    [icon('close', 'icon--sm')],
  );
  const link = el('a', { className: 'toast__link', attrs: { href } }, [
    peerAvatar(peer),
    el('span', { className: 'toast__body' }, [
      el('span', { className: 'toast__title', text: peer.display_name }),
      el('span', { className: 'toast__text', text: preview }),
      extra ? el('span', { className: 'toast__extra', text: extra }) : null,
    ]),
  ]);
  const toast = el('div', { className: 'toast' }, [link, closeButton]);
  // Where the chat dock is available, answer right here instead of leaving the page.
  link.addEventListener('click', (event) => {
    if (!chatDockAvailable() || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    dismiss(toast);
    void openChat({ threadId: thread.id });
  });
  closeButton.addEventListener('click', () => dismiss(toast));

  // Pause the timer while the pointer or keyboard focus is on the pop-up.
  let timer = 0;
  const arm = () => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => dismiss(toast), SHOW_MS);
  };
  toast.addEventListener('mouseenter', () => window.clearTimeout(timer));
  toast.addEventListener('mouseleave', arm);
  toast.addEventListener('focusin', () => window.clearTimeout(timer));
  toast.addEventListener('focusout', arm);
  arm();

  // One pop-up per conversation: a newer message replaces the older one.
  host.querySelector(`[data-thread="${CSS.escape(thread.id)}"]`)?.remove();
  toast.dataset.thread = thread.id;
  host.append(toast);
  while (host.children.length > MAX_TOASTS) host.firstElementChild.remove();
}

/**
 * Look for messages that have not been announced yet and show a pop-up for each conversation.
 * @param {{ id: string }} me - The signed-in user; their own messages never pop up.
 * @param {number} unreadCount - Current total from the unread counter.
 */
export async function notifyNewMessages(me, unreadCount) {
  if (!seeded && unreadCount === 0) {
    seeded = true; // nothing unread yet, so every later message is new
    return;
  }
  let threads;
  try {
    threads = (await listThreads()).items;
  } catch {
    return;
  }
  const openId = openThreadId();
  for (const thread of threads) {
    const message = thread.last_message;
    if (!message) continue;
    const known = lastShown.get(thread.id) ?? 0;
    lastShown.set(thread.id, Math.max(known, message.id));
    if (!seeded) continue; // first look: remember what is already there, announce nothing
    if (
      message.id > known &&
      thread.unread_count > 0 &&
      message.sender_id !== me.id &&
      !message.deleted &&
      thread.id !== openId &&
      !isThreadVisibleInDock(thread.id) &&
      getPreference('messagePopups')
    ) {
      showToast(thread);
    }
  }
  seeded = true;
}
