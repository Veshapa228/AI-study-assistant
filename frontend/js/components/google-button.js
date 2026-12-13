// "Continue with Google" on the log-in and registration pages. The button only appears when
// the server has Google sign-in configured.

import { apiRequest } from '../api/client.js';
import { t } from '../i18n/index.js';
import { el } from '../utils/dom.js';

function nextPath() {
  const next = new URLSearchParams(window.location.search).get('next');
  return next && next.startsWith('/') && !next.startsWith('//') ? next : '/';
}

/** Fill `container` with the Google button and an "or" divider, if Google is set up. */
export async function mountGoogleButton(container) {
  if (!container) return;
  let enabled;
  try {
    enabled = (await apiRequest('/auth/google/config')).enabled;
  } catch {
    return; // no button if the server cannot be asked
  }
  if (!enabled) return;
  const label = el('span', { attrs: { 'data-i18n': 'auth.continueWithGoogle' } });
  label.textContent = t('auth.continueWithGoogle');
  const divider = el('span', { attrs: { 'data-i18n': 'auth.orDivider' } });
  divider.textContent = t('auth.orDivider');
  container.replaceChildren(
    el(
      'a',
      {
        className: 'button button--block google-button',
        attrs: {
          href: `/api/v1/auth/google/start?next=${encodeURIComponent(nextPath())}`,
        },
      },
      [
        el('img', {
          attrs: { src: '/assets/google-g.svg', alt: '', width: '20', height: '20' },
        }),
        label,
      ],
    ),
    el('p', { className: 'auth-divider' }, [divider]),
  );
  container.hidden = false;
}
