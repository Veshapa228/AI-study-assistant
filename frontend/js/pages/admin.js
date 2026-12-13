import { requireAuth } from '../api/auth.js';
import { apiRequest, ApiError } from '../api/client.js';
import { listMessageReports, resolveMessageReport } from '../api/messages.js';
import { mountAppShell } from '../components/app-shell.js';
import { t } from '../i18n/index.js';
import { el, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { confirmAction } from '../components/confirm-dialog.js';

const PAGE_SIZE = 20;

const forbiddenEl = document.getElementById('admin-forbidden');
const contentEl = document.getElementById('admin-content');
const usageGrid = document.getElementById('usage-grid');
const tableHost = document.getElementById('users-table-host');
const listError = document.getElementById('admin-list-error');
const pageInfo = document.getElementById('admin-page-info');
const prevButton = document.getElementById('admin-prev');
const nextButton = document.getElementById('admin-next');

/** @type {{ offset: number, total: number, loading: boolean }} */
const pager = { offset: 0, total: 0, loading: false };

async function fetchUsage() {
  return apiRequest('/admin/usage');
}

async function fetchUsers(offset) {
  return apiRequest(`/admin/users?limit=${PAGE_SIZE}&offset=${offset}`);
}

async function setUserActive(userId, is_active) {
  return apiRequest(`/admin/users/${userId}`, { method: 'PATCH', body: { is_active } });
}

async function setUserRole(userId, role) {
  return apiRequest(`/admin/users/${userId}/role`, { method: 'PATCH', body: { role } });
}

async function deleteUser(userId) {
  return apiRequest(`/admin/users/${userId}`, { method: 'DELETE' });
}

function usageCard(labelKey, value) {
  return el('div', { className: 'usage-stat' }, [
    el('span', { className: 'text-body-sm text-muted', text: t(labelKey) }),
    el('span', { className: 'usage-stat__value', text: String(value) }),
  ]);
}

function renderUsage(stats) {
  usageGrid.replaceChildren(
    usageCard('admin.usersTotal', stats.users_total),
    usageCard('admin.usersActive', stats.users_active),
    usageCard('admin.usersVerified', stats.users_verified),
    usageCard('admin.usersAdmin', stats.users_admin),
  );
}

function roleLabel(role) {
  return t(role === 'admin' ? 'admin.roleAdmin' : 'admin.roleUser');
}

function statusLabel(user) {
  return t(user.is_active ? 'admin.statusActive' : 'admin.statusDisabled');
}

async function refreshUsers() {
  if (pager.loading) return;
  pager.loading = true;
  listError.hidden = true;
  prevButton.disabled = true;
  nextButton.disabled = true;
  try {
    const data = await fetchUsers(pager.offset);
    pager.total = data.total;
    renderTable(data.items);
    renderPager();
  } catch (error) {
    listError.textContent = error instanceof ApiError ? errorMessage(error) : t('error.generic');
    listError.hidden = false;
    tableHost.replaceChildren();
  } finally {
    pager.loading = false;
    prevButton.disabled = pager.offset <= 0;
    const maxOffset = Math.max(0, Math.ceil(pager.total / PAGE_SIZE) - 1) * PAGE_SIZE;
    nextButton.disabled = pager.offset >= maxOffset || pager.total === 0;
  }
}

function renderPager() {
  const page = Math.floor(pager.offset / PAGE_SIZE) + 1;
  const pages = Math.max(1, Math.ceil(pager.total / PAGE_SIZE));
  pageInfo.textContent = t('admin.pageInfo', { page, pages, total: pager.total });
}

function actionButton(labelKey, onClick) {
  return el(
    'button',
    {
      className: 'button button--secondary',
      attrs: { type: 'button' },
      on: { click: onClick },
    },
    [el('span', { text: t(labelKey) })],
  );
}

function renderTable(users) {
  const head = el('thead', {}, [
    el('tr', {}, [
      el('th', { attrs: { scope: 'col' }, text: t('admin.colEmail') }),
      el('th', { attrs: { scope: 'col' }, text: t('admin.colName') }),
      el('th', { attrs: { scope: 'col' }, text: t('admin.colRole') }),
      el('th', { attrs: { scope: 'col' }, text: t('admin.colStatus') }),
      el('th', { attrs: { scope: 'col' }, text: t('admin.colActions') }),
    ]),
  ]);

  const body = el(
    'tbody',
    {},
    users.map((user) => {
      const actions = el('div', { className: 'admin-table__actions' }, []);

      if (user.is_active) {
        actions.append(
          actionButton('admin.disable', async () => {
            if (
              !(await confirmAction(t('admin.confirmDisable'), {
                confirmLabel: t('admin.disable'),
              }))
            )
              return;
            try {
              await setUserActive(user.id, false);
              await refreshUsers();
            } catch (error) {
              listError.textContent =
                error instanceof ApiError ? errorMessage(error) : t('error.generic');
              listError.hidden = false;
            }
          }),
        );
      } else {
        actions.append(
          actionButton('admin.enable', async () => {
            const ok = await confirmAction(t('admin.confirmEnable'), {
              confirmLabel: t('admin.enable'),
              danger: false,
            });
            if (!ok) return;
            try {
              await setUserActive(user.id, true);
              await refreshUsers();
            } catch (error) {
              listError.textContent =
                error instanceof ApiError ? errorMessage(error) : t('error.generic');
              listError.hidden = false;
            }
          }),
        );
      }

      if (user.role === 'admin') {
        actions.append(
          actionButton('admin.demoteAdmin', async () => {
            const ok = await confirmAction(t('admin.confirmDemote'), {
              confirmLabel: t('admin.demoteAdmin'),
            });
            if (!ok) return;
            try {
              await setUserRole(user.id, 'user');
              await refreshUsers();
            } catch (error) {
              listError.textContent =
                error instanceof ApiError ? errorMessage(error) : t('error.generic');
              listError.hidden = false;
            }
          }),
        );
      } else {
        actions.append(
          actionButton('admin.promoteAdmin', async () => {
            const ok = await confirmAction(t('admin.confirmPromote'), {
              confirmLabel: t('admin.promoteAdmin'),
              danger: false,
            });
            if (!ok) return;
            try {
              await setUserRole(user.id, 'admin');
              await refreshUsers();
            } catch (error) {
              listError.textContent =
                error instanceof ApiError ? errorMessage(error) : t('error.generic');
              listError.hidden = false;
            }
          }),
        );
      }

      actions.append(
        actionButton('admin.deleteUser', async () => {
          if (
            !(await confirmAction(t('admin.confirmDelete'), { confirmLabel: t('common.delete') }))
          )
            return;
          try {
            await deleteUser(user.id);
            if (pager.offset > 0 && pager.offset >= pager.total - 1) {
              pager.offset = Math.max(0, pager.offset - PAGE_SIZE);
            }
            await refreshUsers();
          } catch (error) {
            listError.textContent =
              error instanceof ApiError ? errorMessage(error) : t('error.generic');
            listError.hidden = false;
          }
        }),
      );

      return el('tr', {}, [
        el('td', { text: user.email }),
        el('td', { text: user.display_name }),
        el('td', { text: roleLabel(user.role) }),
        el('td', { text: statusLabel(user) }),
        el('td', {}, [actions]),
      ]);
    }),
  );

  const table = el('table', { className: 'admin-table' }, [head, body]);
  tableHost.replaceChildren(table);
}

prevButton.addEventListener('click', () => {
  pager.offset = Math.max(0, pager.offset - PAGE_SIZE);
  refreshUsers();
});

nextButton.addEventListener('click', () => {
  pager.offset += PAGE_SIZE;
  refreshUsers();
});

document.addEventListener('app:languagechange', () => {
  if (!contentEl.hidden) {
    refreshUsers();
    fetchUsage()
      .then(renderUsage)
      .catch(() => {});
  }
});

const reportsList = document.getElementById('reports-list');
const reportsCount = document.getElementById('reports-count');
const reportsError = document.getElementById('reports-error');
let lastReports = [];

function personLabel(user) {
  return user.username ? `${user.display_name} (@${user.username})` : user.display_name;
}

function renderReports(items) {
  lastReports = items;
  reportsCount.textContent = items.length ? String(items.length) : '';
  if (!items.length) {
    reportsList.replaceChildren(
      el('li', { className: 'people-list__empty', text: t('admin.reportsEmpty') }),
    );
    return;
  }
  reportsList.replaceChildren(
    ...items.map((report) => {
      const resolve = (action) => async (event) => {
        const button = event.currentTarget;
        reportsError.hidden = true;
        setBusy(button, true);
        try {
          await resolveMessageReport(report.id, action);
          await refreshReports();
        } catch (error) {
          reportsError.textContent = errorMessage(error);
          reportsError.hidden = false;
          setBusy(button, false);
        }
      };
      return el('li', { className: 'report-item' }, [
        el('blockquote', {
          className: 'report-item__message',
          text: report.message.deleted ? t('messages.deleted') : report.message.body,
        }),
        el('p', {
          className: 'text-body-sm text-muted',
          text: t('admin.reportMeta', {
            sender: personLabel(report.sender),
            reporter: personLabel(report.reporter),
            count: report.report_count,
          }),
        }),
        report.reason
          ? el('p', {
              className: 'text-body-sm',
              text: t('admin.reportReason', { reason: report.reason }),
            })
          : null,
        el('div', { className: 'person__actions report-item__actions' }, [
          el('button', {
            className: 'button button--primary button--sm',
            attrs: { type: 'button' },
            text: t('admin.reportDelete'),
            on: { click: resolve('delete_message') },
          }),
          el('button', {
            className: 'button button--secondary button--sm',
            attrs: { type: 'button' },
            text: t('admin.reportDismiss'),
            on: { click: resolve('dismiss') },
          }),
        ]),
      ]);
    }),
  );
}

async function refreshReports() {
  try {
    renderReports((await listMessageReports()).items);
  } catch (error) {
    reportsError.textContent = errorMessage(error);
    reportsError.hidden = false;
  }
}

document.addEventListener('app:languagechange', () => renderReports(lastReports));

async function init() {
  const user = await requireAuth();
  mountAppShell({ activeNav: 'admin', titleKey: 'admin.documentTitle', user });

  if (user.role !== 'admin') {
    forbiddenEl.hidden = false;
    return;
  }

  contentEl.hidden = false;
  try {
    renderUsage(await fetchUsage());
  } catch (error) {
    listError.textContent = error instanceof ApiError ? errorMessage(error) : t('error.generic');
    listError.hidden = false;
  }
  await Promise.all([refreshUsers(), refreshReports()]);
}

init();
