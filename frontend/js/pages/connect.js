// Approval page for apps connecting to GiLu's MCP server (OAuth authorization step).
// /oauth/authorize sends the person here with the app's request in the address.

import { requireAuth } from '../api/auth.js';
import { apiRequest, ApiError } from '../api/client.js';
import { mountAuthShell } from '../components/auth-shell.js';
import { detectLanguage, setLanguage, t } from '../i18n/index.js';
import { errorMessage } from '../utils/errors.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'connect.documentTitle' });

const params = Object.fromEntries(new URLSearchParams(window.location.search));
const loading = document.getElementById('connect-loading');
const errorBox = document.getElementById('connect-error');
const requestBox = document.getElementById('connect-request');
const message = document.getElementById('connect-message');
const allowButton = document.getElementById('connect-allow');
const denyButton = document.getElementById('connect-deny');

function showError(error) {
  loading.hidden = true;
  requestBox.hidden = true;
  errorBox.hidden = false;
  const detail = error instanceof ApiError ? error.body?.error_description : null;
  document.getElementById('connect-error-detail').textContent = detail ?? '';
}

function render(user, info) {
  const title = document.getElementById('connect-title');
  const account = document.getElementById('connect-account');
  const destination = document.getElementById('connect-destination');
  const fill = () => {
    title.textContent = t('connect.title', { app: info.client_name });
    account.textContent = t('connect.signedInAs', {
      name: user.display_name,
      username: user.username ?? '',
    });
    destination.textContent = t('connect.destination', { host: info.redirect_host });
  };
  fill();
  document.addEventListener('app:languagechange', fill);
  loading.hidden = true;
  requestBox.hidden = false;
}

async function answer(path) {
  allowButton.disabled = true;
  denyButton.disabled = true;
  message.hidden = true;
  try {
    const data = await apiRequest(path, { method: 'POST', body: { params } });
    window.location.assign(data.redirect_to);
  } catch (error) {
    message.textContent = error instanceof ApiError ? errorMessage(error) : t('error.generic');
    message.hidden = false;
    allowButton.disabled = false;
    denyButton.disabled = false;
  }
}

async function main() {
  const user = await requireAuth();
  try {
    const info = await apiRequest('/oauth/authorization', { method: 'POST', body: { params } });
    render(user, info);
  } catch (error) {
    showError(error);
    return;
  }
  allowButton.addEventListener('click', () => void answer('/oauth/authorization/approve'));
  denyButton.addEventListener('click', () => void answer('/oauth/authorization/deny'));
}

void main();
