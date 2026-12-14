// Personal preferences kept in this browser (Settings → Notifications and Chat & study).
// They are conveniences, not account data, so they live in localStorage like the theme.

import { readPreference, writePreference } from './utils/storage.js';

const DEFAULTS = {
  messagePopups: true,
  chatWindows: true,
  webSearchDefault: false,
};

const KEYS = {
  messagePopups: 'pref-message-popups',
  chatWindows: 'pref-chat-windows',
  webSearchDefault: 'pref-web-search-default',
};

/** @param {keyof typeof DEFAULTS} name */
export function getPreference(name) {
  const saved = readPreference(KEYS[name]);
  if (saved === 'on') return true;
  if (saved === 'off') return false;
  return DEFAULTS[name];
}

/** @param {keyof typeof DEFAULTS} name @param {boolean} value */
export function setPreference(name, value) {
  writePreference(KEYS[name], value ? 'on' : 'off');
}
