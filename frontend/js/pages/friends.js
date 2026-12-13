import { requireAuth } from '../api/auth.js';
import {
  acceptFriendRequest,
  acceptInvite,
  acceptShare,
  blockUser,
  dismissShare,
  getInvite,
  getSocialProfile,
  listBlocked,
  listFriends,
  listSharedWithMe,
  removeFriendship,
  resetInviteCode,
  searchUsers,
  sendFriendRequest,
  unblockUser,
} from '../api/social.js';
import { mountAppShell } from '../components/app-shell.js';
import { avatar } from '../components/share-dialog.js';
import { chatDockAvailable, openChat } from '../components/chat-dock.js';
import { t } from '../i18n/index.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { confirmAction } from '../components/confirm-dialog.js';

const errorEl = document.getElementById('friends-error');
const inviteInput = document.getElementById('invite-link');
const inviteStatus = document.getElementById('invite-status');
const copyInviteButton = document.getElementById('copy-invite');
const resetInviteButton = document.getElementById('reset-invite');
const searchInput = document.getElementById('friend-search');
const searchResults = document.getElementById('search-results');
const requestsCard = document.getElementById('requests-card');
const incomingList = document.getElementById('incoming-list');
const outgoingList = document.getElementById('outgoing-list');
const sharedList = document.getElementById('shared-list');
const friendsList = document.getElementById('friends-list');
const friendsCount = document.getElementById('friends-count');
const blockedDetails = document.getElementById('blocked-details');
const blockedList = document.getElementById('blocked-list');
const inviteBanner = document.getElementById('invite-banner');

const TYPE_ICONS = { note: 'description', quiz: 'quiz', deck: 'style' };

// Latest lists, so search results can show "Friends" / "Requested" instead of "Add".
let state = { friends: [], incoming: [], outgoing: [] };
let lastShared = [];
let lastBlocked = [];
let lastInviteCode = null;

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = !message;
}

function flash(target, message) {
  target.textContent = message;
  window.setTimeout(() => {
    if (target.textContent === message) target.textContent = '';
  }, 2500);
}

/** Run an action from a button: busy spinner, errors to the page, then reload the lists. */
async function act(button, action, { reload = true } = {}) {
  showError('');
  setBusy(button, true);
  try {
    await action();
    if (reload) await loadLists();
  } catch (error) {
    showError(errorMessage(error));
  } finally {
    if (button.isConnected) setBusy(button, false);
  }
}

function smallButton(label, variant, onClick) {
  const button = el('button', {
    className: `button button--${variant} button--sm`,
    attrs: { type: 'button' },
    text: label,
  });
  button.addEventListener('click', () => void onClick(button));
  return button;
}

function personRow(user, actions, extra = null) {
  return el('li', { className: 'person' }, [
    avatar(user),
    el('div', { className: 'person__names' }, [
      el('span', { className: 'person__name', text: user.display_name }),
      user.username ? el('span', { className: 'person__handle', text: `@${user.username}` }) : null,
      extra,
    ]),
    el('div', { className: 'person__actions' }, actions),
  ]);
}

function emptyRow(text) {
  return el('li', { className: 'people-list__empty', text });
}

// --- profile -----------------------------------------------------------------------------

function inviteUrl(code) {
  return `${window.location.origin}/friends.html?invite=${encodeURIComponent(code)}`;
}

function renderProfile(profile) {
  inviteInput.value = inviteUrl(profile.invite_code);
}

copyInviteButton.addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(inviteInput.value);
  } catch {
    inviteInput.select();
    document.execCommand?.('copy');
  }
  flash(inviteStatus, t('friends.copied'));
});

resetInviteButton.addEventListener('click', async () => {
  const ok = await confirmAction(t('friends.newLinkConfirm'), {
    confirmLabel: t('friends.newLink'),
  });
  if (!ok) return;
  await act(
    resetInviteButton,
    async () => {
      renderProfile(await resetInviteCode());
      flash(inviteStatus, t('friends.newLinkDone'));
    },
    { reload: false },
  );
});

// --- invite link banner ------------------------------------------------------------------

async function showInvite(code) {
  lastInviteCode = code;
  let info;
  try {
    info = await getInvite(code);
  } catch (error) {
    inviteBanner.hidden = false;
    inviteBanner.replaceChildren(el('p', { className: 'form-error', text: errorMessage(error) }));
    return;
  }
  const { user, relation } = info;
  const text = {
    self: t('friends.inviteOwn'),
    friends: t('friends.inviteAlready', { name: user.display_name }),
    pending: t('friends.invitePending', { name: user.display_name }),
    none: t('friends.inviteFrom', { name: user.display_name }),
  }[relation];
  const actions = [];
  if (relation === 'none' || relation === 'pending') {
    actions.push(
      smallButton(t('friends.addFriend'), 'primary', (button) =>
        act(button, async () => {
          await acceptInvite(code);
          inviteBanner.replaceChildren(
            avatar(user, 'avatar--lg'),
            el('p', { text: t('friends.inviteAccepted', { name: user.display_name }) }),
          );
          window.history.replaceState(null, '', '/friends.html');
        }),
      ),
    );
  }
  inviteBanner.hidden = false;
  inviteBanner.replaceChildren(
    avatar(user, 'avatar--lg'),
    el('div', { className: 'invite-banner__text' }, [
      el('p', { className: 'invite-banner__title', text }),
      user.username ? el('p', { className: 'text-muted', text: `@${user.username}` }) : null,
    ]),
    el('div', { className: 'person__actions' }, actions),
  );
}

// --- search ------------------------------------------------------------------------------

let searchTimer = 0;
let searchSeq = 0;

function relationTo(userId) {
  if (state.friends.some((f) => f.user.id === userId)) return 'friends';
  if (state.outgoing.some((f) => f.user.id === userId)) return 'requested';
  if (state.incoming.some((f) => f.user.id === userId)) return 'incoming';
  return 'none';
}

function renderSearch(items, query) {
  if (!query) {
    searchResults.replaceChildren();
    return;
  }
  if (!items.length) {
    searchResults.replaceChildren(emptyRow(t('friends.noResults')));
    return;
  }
  searchResults.replaceChildren(
    ...items.map((user) => {
      const relation = relationTo(user.id);
      let action;
      if (relation === 'friends') {
        action = el('span', { className: 'status-pill', text: t('friends.isFriend') });
      } else if (relation === 'requested') {
        action = el('span', { className: 'status-pill', text: t('friends.requested') });
      } else {
        const label = relation === 'incoming' ? t('friends.accept') : t('friends.add');
        action = smallButton(label, 'primary', (button) =>
          act(button, async () => {
            await sendFriendRequest(user.username);
          }),
        );
      }
      return personRow(user, [action]);
    }),
  );
}

searchInput.addEventListener('input', () => {
  window.clearTimeout(searchTimer);
  const query = searchInput.value.trim().replace(/^@/, '');
  if (query.length < 2) {
    renderSearch([], query.length ? query : '');
    if (query.length) searchResults.replaceChildren(emptyRow(t('friends.keepTyping')));
    return;
  }
  searchTimer = window.setTimeout(async () => {
    const seq = ++searchSeq;
    try {
      const data = await searchUsers(query);
      if (seq === searchSeq) renderSearch(data.items, query);
    } catch (error) {
      showError(errorMessage(error));
    }
  }, 250);
});

// --- lists -------------------------------------------------------------------------------

function renderRequests() {
  requestsCard.hidden = !state.incoming.length && !state.outgoing.length;
  incomingList.replaceChildren(
    ...state.incoming.map(({ friendship_id: id, user }) =>
      personRow(
        user,
        [
          smallButton(t('friends.accept'), 'primary', (button) =>
            act(button, () => acceptFriendRequest(id)),
          ),
          smallButton(t('friends.decline'), 'secondary', (button) =>
            act(button, () => removeFriendship(id)),
          ),
        ],
        el('span', { className: 'person__note', text: t('friends.wantsToBeFriends') }),
      ),
    ),
  );
  outgoingList.replaceChildren(
    ...state.outgoing.map(({ friendship_id: id, user }) =>
      personRow(
        user,
        [
          smallButton(t('friends.cancelRequest'), 'secondary', (button) =>
            act(button, () => removeFriendship(id)),
          ),
        ],
        el('span', { className: 'person__note', text: t('friends.waiting') }),
      ),
    ),
  );
}

function renderFriends() {
  friendsCount.textContent = state.friends.length ? String(state.friends.length) : '';
  if (!state.friends.length) {
    friendsList.replaceChildren(emptyRow(t('friends.none')));
    return;
  }
  friendsList.replaceChildren(
    ...state.friends.map(({ friendship_id: id, user }) =>
      personRow(user, [
        el(
          'a',
          {
            className: 'button button--primary button--sm',
            attrs: { href: `/messages.html?user=${encodeURIComponent(user.id)}` },
            on: {
              click: (event) => {
                // Open a docked chat so the person can stay on this page.
                if (!chatDockAvailable() || event.ctrlKey || event.metaKey) return;
                event.preventDefault();
                void openChat({ userId: user.id });
              },
            },
          },
          [icon('chat', 'icon--sm'), el('span', { text: t('friends.message') })],
        ),
        smallButton(t('friends.remove'), 'secondary', async (button) => {
          const ok = await confirmAction(t('friends.removeConfirm', { name: user.display_name }), {
            confirmLabel: t('friends.remove'),
          });
          if (!ok) return;
          return act(button, () => removeFriendship(id));
        }),
        smallButton(t('friends.block'), 'secondary', async (button) => {
          const ok = await confirmAction(t('friends.blockConfirm', { name: user.display_name }), {
            confirmLabel: t('friends.block'),
          });
          if (!ok) return;
          return act(button, () => blockUser(user.id));
        }),
      ]),
    ),
  );
}

function renderBlocked(items) {
  lastBlocked = items;
  blockedDetails.hidden = !items.length;
  blockedList.replaceChildren(
    ...items.map((user) =>
      personRow(user, [
        smallButton(t('friends.unblock'), 'secondary', (button) =>
          act(button, () => unblockUser(user.id)),
        ),
      ]),
    ),
  );
}

function renderShared(items) {
  lastShared = items;
  if (!items.length) {
    sharedList.replaceChildren(emptyRow(t('friends.sharedEmpty')));
    return;
  }
  sharedList.replaceChildren(
    ...items.map((item) => {
      const row = el('li', { className: 'shared-item' });
      const actions = el('div', { className: 'person__actions' }, [
        smallButton(t('friends.saveCopy'), 'primary', (button) =>
          act(
            button,
            async () => {
              const saved = await acceptShare(item.id);
              row.replaceChildren(
                icon('check_circle', 'shared-item__done'),
                el('span', { text: t('friends.savedCopy', { title: item.title }) }),
                el('a', {
                  className: 'button button--secondary button--sm',
                  attrs: { href: saved.href },
                  text: t('friends.open'),
                }),
              );
            },
            { reload: false },
          ),
        ),
        smallButton(t('friends.dismiss'), 'secondary', (button) =>
          act(
            button,
            async () => {
              await dismissShare(item.id);
              row.remove();
              lastShared = lastShared.filter((entry) => entry.id !== item.id);
              if (!sharedList.children.length) renderShared([]);
            },
            { reload: false },
          ),
        ),
      ]);
      row.append(
        el('span', { className: 'shared-item__icon' }, [icon(TYPE_ICONS[item.item_type])]),
        el('div', { className: 'shared-item__body' }, [
          el('span', { className: 'shared-item__title', text: item.title }),
          el('span', {
            className: 'person__note',
            text: t(`friends.sharedMeta.${item.item_type}`, {
              name: item.sender.display_name,
              count: item.item_count,
            }),
          }),
          item.message ? el('q', { className: 'shared-item__message', text: item.message }) : null,
        ]),
        actions,
      );
      return row;
    }),
  );
}

async function loadLists() {
  const [lists, shared, blocked] = await Promise.all([
    listFriends(),
    listSharedWithMe(),
    listBlocked(),
  ]);
  state = lists;
  renderRequests();
  renderFriends();
  renderShared(shared.items);
  renderBlocked(blocked.items);
  if (searchInput.value.trim()) searchInput.dispatchEvent(new Event('input'));
}

// Rows are built by script, so redraw them when the interface language changes.
document.addEventListener('app:languagechange', () => {
  renderRequests();
  renderFriends();
  renderShared(lastShared);
  renderBlocked(lastBlocked);
  if (searchInput.value.trim()) searchInput.dispatchEvent(new Event('input'));
  if (lastInviteCode && !inviteBanner.hidden) void showInvite(lastInviteCode);
});

const user = await requireAuth();
mountAppShell({ activeNav: 'friends', titleKey: 'friends.documentTitle', user });
try {
  const invite = new URLSearchParams(window.location.search).get('invite');
  const [profile] = await Promise.all([getSocialProfile(), loadLists()]);
  renderProfile(profile);
  if (invite) await showInvite(invite);
  if (window.location.hash === '#shared') {
    document.getElementById('shared').scrollIntoView({ block: 'start' });
  }
} catch (error) {
  showError(errorMessage(error));
}
