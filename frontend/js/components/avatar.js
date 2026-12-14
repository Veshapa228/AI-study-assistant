// A person's round avatar: their profile picture when they have one, otherwise their initials
// on the brand gradient. Used everywhere people appear (friends, messages, competitions...).

import { el } from '../utils/dom.js';

export function initials(name) {
  return (
    (name ?? '')
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join('') || '?'
  );
}

/**
 * @param {{display_name: string, avatar_url?: string|null}} user
 * @param {string} [extraClass] - e.g. 'avatar--sm', 'avatar--lg', 'avatar--xl'.
 */
export function avatar(user, extraClass = '') {
  const node = el('span', {
    className: `avatar ${extraClass}`.trim(),
    text: initials(user.display_name),
    attrs: { 'aria-hidden': 'true' },
  });
  if (user.avatar_url) {
    const img = el('img', {
      className: 'avatar__img',
      attrs: { src: user.avatar_url, alt: '', loading: 'lazy', decoding: 'async' },
    });
    // Keep the initials underneath until the picture has loaded (and if it fails).
    img.addEventListener('load', () => node.classList.add('avatar--has-img'));
    img.addEventListener('error', () => img.remove());
    node.append(img);
  }
  return node;
}

/** Address of someone's profile page, or null when they have no username. */
export function profileHref(user) {
  return user?.username ? `/profile.html?u=${encodeURIComponent(user.username)}` : null;
}

/**
 * The avatar as a link to the person's profile (a plain avatar without a username).
 * The name next to it is the keyboard/screen-reader link, so this one is mouse/touch only.
 */
export function avatarLink(user, extraClass = '') {
  const picture = avatar(user, extraClass);
  const href = profileHref(user);
  if (!href) return picture;
  return el(
    'a',
    {
      className: 'avatar-link',
      attrs: { href, tabindex: '-1', 'aria-hidden': 'true', title: user.display_name },
    },
    [picture],
  );
}

/** The person's name as a link to their profile (plain text without a username). */
export function profileName(user, className = '') {
  const href = profileHref(user);
  return href
    ? el('a', {
        className: `profile-link ${className}`.trim(),
        attrs: { href },
        text: user.display_name,
      })
    : el('span', { className, text: user.display_name });
}
