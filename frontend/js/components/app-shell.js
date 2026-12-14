// Application shell shared by every signed-in page: top bar with pill navigation (desktop),
// navigation drawer (smaller screens), language picker and theme toggle. Pages contain empty <aside id="app-sidebar"> and
// <header id="app-topbar"> landmarks; this module fills them, so navigation is defined once.

import { getUnreadMessageCount } from '../api/messages.js';
import { notifyNewMessages } from './message-toasts.js';
import { mountChatDock } from './chat-dock.js';
import { mountGlobalSearch } from './global-search.js';
import { mountNotificationsPanel } from './notifications-panel.js';
import { avatar } from './avatar.js';
import { createLanguageMenu } from './language-menu.js';
import { t, translatePage } from '../i18n/index.js';
import { followSystemTheme, getTheme, toggleTheme } from '../theme.js';
import { el, icon } from '../utils/dom.js';

const NAV_ITEMS = [
  { id: 'dashboard', href: '/', icon: 'dashboard', activeIcon: 'dashboard-fill' },
  { id: 'subjects', href: '/subjects.html', icon: 'menu_book' },
  { id: 'chat', href: '/chat.html', icon: 'forum' },
  { id: 'notes', href: '/notes.html', icon: 'description' },
  { id: 'quizzes', href: '/quizzes.html', icon: 'quiz' },
  { id: 'flashcards', href: '/flashcards.html', icon: 'style' },
  { id: 'messages', href: '/messages.html', icon: 'chat', countId: 'messages' },
  { id: 'competitions', href: '/competitions.html', icon: 'emoji_events' },
];
const ACCOUNT_ITEM = { id: 'account', href: '/account.html', icon: 'account_circle' };
const PROFILE_ITEM = { id: 'profile', href: '/profile.html', icon: 'badge' };
// Friends lives behind the add-friend icon in the top bar instead of the page menu.
const FRIENDS_ITEM = { id: 'friends', href: '/friends.html', icon: 'group' };
const ADMIN_ITEM = { id: 'admin', href: '/admin.html', icon: 'dns' };

// Matches the CSS breakpoint where navigation moves from the drawer to the top bar.
const wideScreen = window.matchMedia('(min-width: 1024px)');

/** Small unread counter next to a navigation item; filled in by watchUnreadMessages(). */
function navCount(id) {
  return el('span', { className: 'nav-count', attrs: { 'data-nav-count': id, hidden: '' } });
}

const UNREAD_POLL_MS = 10_000;

/**
 * Keep the Messages counter current and pop up new messages in the corner.
 * Pages may dispatch app:unreadchange after reading a thread to refresh at once.
 */
function watchUnreadMessages(user) {
  let previous = null;
  const update = async () => {
    if (document.hidden) return;
    let count;
    try {
      count = (await getUnreadMessageCount()).unread_count;
    } catch {
      return; // keep the last value if a poll fails
    }
    for (const badge of document.querySelectorAll('[data-nav-count="messages"]')) {
      badge.hidden = count === 0;
      badge.textContent = count > 99 ? '99+' : String(count);
      badge.setAttribute('aria-label', t('messages.unreadBadge', { count }));
    }
    if (previous === null || count > previous) {
      void notifyNewMessages(user, count);
      if (previous !== null) document.dispatchEvent(new CustomEvent('app:newmessage'));
    }
    previous = count;
  };
  void update();
  window.setInterval(update, UNREAD_POLL_MS);
  document.addEventListener('visibilitychange', () => void update());
  document.addEventListener('app:unreadchange', () => void update());
}

function navItem(item, activeId) {
  const label = el('span', {
    className: 'nav-link__label',
    attrs: { 'data-i18n': `nav.${item.id}` },
  });

  if (!item.href) {
    const placeholder = el(
      'span',
      {
        className: 'nav-link',
        attrs: { 'aria-disabled': 'true', 'data-i18n-attr': 'title:shell.comingSoonHint' },
      },
      [
        icon(item.icon),
        label,
        el('span', { className: 'badge', attrs: { 'data-i18n': 'shell.comingSoon' } }),
      ],
    );
    return el('li', {}, [placeholder]);
  }

  const isActive = item.id === activeId;
  const attrs = { href: item.href, 'data-i18n-attr': `title:nav.${item.id}` };
  if (isActive) attrs['aria-current'] = 'page';
  const link = el('a', { className: 'nav-link', attrs }, [
    icon(isActive ? (item.activeIcon ?? item.icon) : item.icon),
    label,
    item.countId ? navCount(item.countId) : null,
  ]);
  return el('li', {}, [link]);
}

/** One pill tab in the desktop navigation row. */
function topNavItem(item, activeId) {
  const attrs = { href: item.href };
  if (item.id === activeId) attrs['aria-current'] = 'page';
  return el('li', {}, [
    el('a', { className: 'topnav__link', attrs }, [
      el('span', { attrs: { 'data-i18n': `nav.${item.id}` } }),
      item.countId ? navCount(item.countId) : null,
    ]),
  ]);
}

function createBrand() {
  return el('a', { className: 'brand', attrs: { href: '/' } }, [
    el('span', { className: 'brand__mark' }, [
      el('img', { attrs: { src: '/assets/logo-mark.png', alt: '', width: '36', height: '36' } }),
    ]),
    el('span', { className: 'brand__name', attrs: { 'data-i18n': 'app.name' } }),
  ]);
}

function createDrawer({ sidebar, column, backdrop }) {
  let menuButton = null;
  let isOpen = false;

  function open() {
    isOpen = true;
    sidebar.classList.add('is-open');
    backdrop.hidden = false;
    column.inert = true; // keyboard focus and screen readers stay inside the drawer
    menuButton?.setAttribute('aria-expanded', 'true');
    sidebar.querySelector('.sidebar__close')?.focus();
  }

  function close({ restoreFocus = true } = {}) {
    if (!isOpen) return;
    isOpen = false;
    sidebar.classList.remove('is-open');
    backdrop.hidden = true;
    column.inert = false;
    menuButton?.setAttribute('aria-expanded', 'false');
    if (restoreFocus) menuButton?.focus();
  }

  backdrop.addEventListener('click', () => close());
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') close();
  });
  wideScreen.addEventListener('change', (event) => {
    if (event.matches) close({ restoreFocus: false });
  });

  return {
    open,
    close,
    setMenuButton(button) {
      menuButton = button;
    },
  };
}

function sidebarNavItems(user) {
  const items = [...NAV_ITEMS];
  if (user?.role === 'admin') items.push(ADMIN_ITEM);
  return items;
}

function buildSidebar(sidebar, activeNav, drawer, user) {
  const closeButton = el(
    'button',
    {
      className: 'icon-button sidebar__close',
      attrs: { type: 'button', 'data-i18n-attr': 'aria-label:shell.closeMenu' },
      on: { click: () => drawer.close() },
    },
    [icon('close')],
  );

  const brand = createBrand();

  const mainNav = el('nav', { attrs: { 'data-i18n-attr': 'aria-label:shell.mainMenu' } }, [
    el(
      'ul',
      { className: 'nav-list' },
      sidebarNavItems(user).map((item) => navItem(item, activeNav)),
    ),
  ]);

  sidebar.replaceChildren(
    el('div', { className: 'sidebar__section' }, [
      el('div', { className: 'sidebar__brand' }, [brand, closeButton]),
      mainNav,
    ]),
    el('div', { className: 'sidebar__section sidebar__section--bottom' }, [
      el('ul', { className: 'nav-list' }, [
        navItem(FRIENDS_ITEM, activeNav),
        navItem(PROFILE_ITEM, activeNav),
        navItem(ACCOUNT_ITEM, activeNav),
      ]),
    ]),
  );
}

/** The person's picture in the top bar, opening a small menu: profile and account settings. */
function createAccountMenu(user, activeNav) {
  const wrap = el('div', { className: 'topbar__account-wrap' });
  const button = el('button', {
    className: `topbar__account${[ACCOUNT_ITEM.id, PROFILE_ITEM.id].includes(activeNav) ? ' is-current' : ''}`,
    attrs: {
      type: 'button',
      'aria-haspopup': 'menu',
      'aria-expanded': 'false',
      'data-i18n-attr': 'aria-label:shell.accountMenu;title:shell.accountMenu',
    },
  });
  const renderButton = (person) => {
    button.replaceChildren(
      person ? avatar(person, 'avatar--sm topbar__avatar') : icon('account_circle'),
    );
  };
  renderButton(user);
  document.addEventListener('app:avatarchange', (event) => {
    if (user) {
      user.avatar_url = event.detail.avatar_url;
      renderButton(user);
    }
  });

  const profileHref = user?.username
    ? `${PROFILE_ITEM.href}?u=${encodeURIComponent(user.username)}`
    : PROFILE_ITEM.href;
  const menuItem = (href, iconName, key, id) =>
    el(
      'a',
      {
        className: 'account-menu__item',
        attrs: { href, role: 'menuitem', ...(activeNav === id ? { 'aria-current': 'page' } : {}) },
      },
      [icon(iconName), el('span', { attrs: { 'data-i18n': key } })],
    );
  const menu = el('div', { className: 'account-menu', attrs: { role: 'menu', hidden: '' } }, [
    user
      ? el('div', { className: 'account-menu__header' }, [
          el('span', { className: 'account-menu__name', text: user.display_name }),
          user.username
            ? el('span', { className: 'account-menu__handle', text: `@${user.username}` })
            : null,
        ])
      : null,
    menuItem(profileHref, PROFILE_ITEM.icon, 'shell.myProfile', PROFILE_ITEM.id),
    menuItem(ACCOUNT_ITEM.href, 'settings', 'shell.accountSettings', ACCOUNT_ITEM.id),
    menuItem(FRIENDS_ITEM.href, FRIENDS_ITEM.icon, 'nav.friends', FRIENDS_ITEM.id),
  ]);

  const close = ({ focus = false } = {}) => {
    menu.hidden = true;
    button.setAttribute('aria-expanded', 'false');
    if (focus) button.focus();
  };
  button.addEventListener('click', () => {
    const opening = menu.hidden;
    menu.hidden = !opening;
    button.setAttribute('aria-expanded', String(opening));
    if (opening) menu.querySelector('a')?.focus();
  });
  document.addEventListener('click', (event) => {
    if (!menu.hidden && !wrap.contains(event.target)) close();
  });
  wrap.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !menu.hidden) {
      event.stopPropagation();
      close({ focus: true });
    }
  });
  wrap.append(button, menu);
  return wrap;
}

function buildTopbar(header, drawer, activeNav, user) {
  const menuButton = el(
    'button',
    {
      className: 'icon-button topbar__menu-button',
      attrs: {
        type: 'button',
        'aria-controls': 'app-sidebar',
        'aria-expanded': 'false',
        'data-i18n-attr': 'aria-label:shell.openMenu',
      },
      on: { click: () => drawer.open() },
    },
    [icon('menu')],
  );
  drawer.setMenuButton(menuButton);

  const languagePicker = createLanguageMenu({ id: 'language' });

  const themeButton = el('button', {
    className: 'icon-button',
    attrs: { type: 'button', id: 'theme-toggle' },
    on: { click: toggleTheme },
  });
  const renderThemeButton = () => {
    const isDark = getTheme() === 'dark';
    const label = t(isDark ? 'shell.themeToLight' : 'shell.themeToDark');
    themeButton.replaceChildren(icon(isDark ? 'light_mode' : 'dark_mode'));
    themeButton.setAttribute('aria-label', label);
    themeButton.title = label;
  };
  renderThemeButton();
  document.addEventListener('app:themechange', renderThemeButton);
  document.addEventListener('app:languagechange', renderThemeButton);

  const searchMount = el('div', { className: 'topbar__search' });
  mountGlobalSearch(searchMount);
  const notifMount = el('div', { className: 'topbar__notifications' });
  mountNotificationsPanel(notifMount);

  const accountLink = createAccountMenu(user, activeNav);

  const friendsAttrs = {
    href: FRIENDS_ITEM.href,
    'data-i18n-attr': 'aria-label:shell.friendsButton;title:shell.friendsButton',
  };
  if (activeNav === FRIENDS_ITEM.id) friendsAttrs['aria-current'] = 'page';
  const friendsLink = el('a', { className: 'icon-button topbar__friends', attrs: friendsAttrs }, [
    icon('person_add'),
  ]);

  const topNav = el(
    'nav',
    { className: 'topbar__nav', attrs: { 'data-i18n-attr': 'aria-label:shell.mainMenu' } },
    [
      el('div', { className: 'topbar__nav-inner' }, [
        el(
          'ul',
          { className: 'topnav' },
          sidebarNavItems(user).map((item) => topNavItem(item, activeNav)),
        ),
      ]),
    ],
  );

  header.replaceChildren(
    el('div', { className: 'topbar__inner' }, [
      menuButton,
      el('div', { className: 'topbar__brand' }, [createBrand()]),
      searchMount,
      el('div', { className: 'topbar__actions' }, [
        friendsLink,
        notifMount,
        languagePicker,
        themeButton,
        accountLink,
      ]),
    ]),
    topNav,
  );
}

/**
 * Render the shell around the current page and translate the page.
 * @param {object} options
 * @param {string} options.activeNav - Id of the current navigation item, e.g. 'dashboard'.
 * @param {string} options.titleKey - Translation key for the document title.
 * @param {object} [options.user] - Signed-in user (role used for the admin nav link).
 */
export function mountAppShell({ activeNav, titleKey, user = null }) {
  const sidebar = document.getElementById('app-sidebar');
  const header = document.getElementById('app-topbar');
  const column = document.querySelector('.app__column');
  const backdrop = el('div', { className: 'drawer-backdrop', attrs: { hidden: '' } });
  sidebar.before(backdrop);

  const drawer = createDrawer({ sidebar, column, backdrop });
  buildSidebar(sidebar, activeNav, drawer, user);
  buildTopbar(header, drawer, activeNav, user);

  const renderTitle = () => {
    document.title = t(titleKey);
  };
  renderTitle();
  document.addEventListener('app:languagechange', renderTitle);

  translatePage();
  followSystemTheme();
  if (user) {
    mountChatDock(user);
    watchUnreadMessages(user);
  }
}
