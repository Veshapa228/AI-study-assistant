// Home page: application shell plus a live system-status card.
// Becomes the student dashboard (FR-PROG-1) once accounts and study data exist.

import { requireAuth } from '../api/auth.js';
import { getReadiness } from '../api/health.js';
import { mountAppShell } from '../components/app-shell.js';
import { getLanguage, t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { formatTime } from '../utils/format.js';

const user = await requireAuth();
mountAppShell({ activeNav: 'dashboard', titleKey: 'home.documentTitle', user });

const card = document.getElementById('status-card');
const pills = {
  server: card.querySelector('[data-status-for="server"]'),
  database: card.querySelector('[data-status-for="database"]'),
};
const lastChecked = document.getElementById('status-last-checked');
const refreshButton = document.getElementById('status-refresh');
const errorBox = document.getElementById('status-error');

/** @type {{ loading: boolean, result: object|null, error: unknown, checkedAt: Date|null }} */
let state = { loading: false, result: null, error: null, checkedAt: null };
let controller = null;

const PILL_VARIANTS = { ok: 'status-pill--ok', unavailable: 'status-pill--error' };

function renderPill(pill, status) {
  pill.className = `status-pill ${PILL_VARIANTS[status] ?? ''}`.trim();
  const indicator =
    status === 'checking'
      ? el('span', { className: 'spinner', attrs: { 'aria-hidden': 'true' } })
      : status === 'ok'
        ? icon('check_circle', 'icon--sm')
        : status === 'unavailable'
          ? icon('error', 'icon--sm')
          : null;
  pill.replaceChildren(...[indicator, t(`status.${status}`)].filter(Boolean));
}

function statuses() {
  if (state.loading) return { server: 'checking', database: 'checking' };
  if (state.result) {
    return {
      server: 'ok',
      database: state.result.checks?.database === 'ok' ? 'ok' : 'unavailable',
    };
  }
  if (state.error) return { server: 'unavailable', database: 'unknown' };
  return { server: 'unknown', database: 'unknown' };
}

function render() {
  card.setAttribute('aria-busy', String(state.loading));
  refreshButton.disabled = state.loading;

  const current = statuses();
  renderPill(pills.server, current.server);
  renderPill(pills.database, current.database);

  lastChecked.textContent = state.checkedAt
    ? t('status.lastChecked', { time: formatTime(state.checkedAt, getLanguage()) })
    : t('status.notChecked');

  if (state.error) {
    const reference = state.error.requestId
      ? el('p', {
          className: 'text-body-sm',
          text: t('status.reference', { id: state.error.requestId }),
        })
      : null;
    errorBox.replaceChildren(
      icon('error'),
      el('div', { className: 'alert__body' }, [
        el('p', { className: 'text-label-md', text: t('status.failed') }),
        el('p', { text: errorMessage(state.error) }),
        reference,
      ]),
    );
    errorBox.hidden = false;
  } else {
    errorBox.hidden = true;
    errorBox.replaceChildren();
  }
}

async function checkStatus() {
  controller?.abort();
  controller = new AbortController();
  const { signal } = controller;

  state = { ...state, loading: true };
  render();
  try {
    const result = await getReadiness({ signal });
    state = { loading: false, result, error: null, checkedAt: new Date() };
  } catch (error) {
    if (signal.aborted) return; // superseded by a newer check
    state = { loading: false, result: null, error, checkedAt: new Date() };
  }
  render();
}

refreshButton.addEventListener('click', checkStatus);
document.addEventListener('app:languagechange', render);
checkStatus();
