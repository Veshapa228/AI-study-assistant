// Top-bar notifications dropdown (FR-NOTIF-1).

import {
  deleteNotification,
  getUnreadCount,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../api/notifications.js';
import { getLanguage, t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { formatTime } from '../utils/format.js';

/**
 * @param {HTMLElement} mountPoint
 */
export function mountNotificationsPanel(mountPoint) {
  const badge = el('span', { className: 'notif-badge', attrs: { hidden: '' } });
  const toggle = el(
    'button',
    {
      className: 'icon-button',
      attrs: {
        type: 'button',
        'aria-haspopup': 'true',
        'aria-expanded': 'false',
        'aria-controls': 'notifications-panel',
        'data-i18n-attr': 'aria-label:notif.open',
      },
    },
    [icon('notifications'), badge],
  );

  const panel = el('div', {
    className: 'notif-panel',
    attrs: { id: 'notifications-panel', hidden: '', role: 'region' },
  });

  const wrap = el('div', { className: 'notif-wrap' }, [toggle, panel]);
  mountPoint.replaceChildren(wrap);

  let open = false;

  function setBadge(count) {
    if (count > 0) {
      badge.hidden = false;
      badge.textContent = count > 99 ? '99+' : String(count);
    } else {
      badge.hidden = true;
      badge.textContent = '';
    }
  }

  function messageFor(item) {
    return t(`notif.event.${item.event_type}`, {
      title: item.resource_title || t('notif.untitled'),
    });
  }

  async function refreshUnread() {
    try {
      const data = await getUnreadCount();
      setBadge(data.unread_count);
    } catch {
      // Keep the last badge value if the poll fails.
    }
  }

  async function renderPanel() {
    panel.replaceChildren(
      el('div', { className: 'notif-panel__header' }, [
        el('h2', { className: 'text-label-md', text: t('notif.title') }),
        el(
          'button',
          {
            className: 'button button--secondary button--sm',
            attrs: { type: 'button' },
            on: {
              click: async () => {
                await markAllNotificationsRead();
                await renderPanel();
                await refreshUnread();
              },
            },
          },
          [t('notif.markAllRead')],
        ),
      ]),
    );
    try {
      const data = await listNotifications();
      setBadge(data.unread_count);
      if (!data.items.length) {
        panel.append(
          el('p', {
            className: 'notif-panel__empty text-body-sm text-muted',
            text: t('notif.empty'),
          }),
        );
        return;
      }
      panel.append(
        el(
          'ul',
          { className: 'notif-panel__list' },
          data.items.map((item) =>
            el('li', { className: `notif-item${item.read_at ? '' : ' notif-item--unread'}` }, [
              el(
                'a',
                {
                  className: 'notif-item__link',
                  attrs: { href: item.href || '#' },
                  on: {
                    click: async () => {
                      if (!item.read_at) {
                        await markNotificationRead(item.id);
                        await refreshUnread();
                        await renderPanel();
                      }
                    },
                  },
                },
                [
                  el('p', { className: 'text-label-md', text: messageFor(item) }),
                  el('p', {
                    className: 'text-body-sm text-muted tabular-nums',
                    text: formatTime(new Date(item.created_at), getLanguage()),
                  }),
                ],
              ),
              el(
                'button',
                {
                  className: 'icon-button icon-button--sm',
                  attrs: {
                    type: 'button',
                    'aria-label': t('notif.delete'),
                  },
                  on: {
                    click: async (event) => {
                      event.preventDefault();
                      event.stopPropagation();
                      await deleteNotification(item.id);
                      await renderPanel();
                      await refreshUnread();
                    },
                  },
                },
                [icon('close', 'icon--sm')],
              ),
            ]),
          ),
        ),
      );
    } catch (error) {
      panel.append(
        el('p', {
          className: 'notif-panel__empty text-body-sm text-muted',
          text: errorMessage(error),
        }),
      );
    }
  }

  async function setOpen(next) {
    open = next;
    panel.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    if (open) {
      await renderPanel();
    }
  }

  toggle.addEventListener('click', () => {
    void setOpen(!open);
  });

  document.addEventListener('click', (event) => {
    if (!wrap.contains(/** @type {Node} */ (event.target)) && open) {
      void setOpen(false);
    }
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && open) {
      void setOpen(false);
    }
  });

  document.addEventListener('app:languagechange', () => {
    if (open) void renderPanel();
  });

  // A new direct message also adds an entry to the bell.
  document.addEventListener('app:newmessage', () => void refreshUnread());

  void refreshUnread();
  // Faster than once a minute so long document processing updates the badge sooner.
  window.setInterval(() => {
    void refreshUnread();
  }, 15_000);
}
