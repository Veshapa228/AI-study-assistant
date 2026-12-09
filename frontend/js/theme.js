// Light/dark theme (FR-UI-1). The initial theme is applied by js/boot.js before first paint;
// this module handles switching and following the operating-system preference.

import { readPreference, writePreference } from './utils/storage.js';

const STORAGE_KEY = 'ui-theme';
const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');

export function getTheme() {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  document.dispatchEvent(new CustomEvent('app:themechange', { detail: { theme } }));
}

/** Switch theme and remember the explicit choice in this browser. */
export function toggleTheme() {
  const next = getTheme() === 'dark' ? 'light' : 'dark';
  writePreference(STORAGE_KEY, next);
  applyTheme(next);
}

/** Follow operating-system theme changes until the user makes an explicit choice. */
export function followSystemTheme() {
  darkQuery.addEventListener('change', (event) => {
    const saved = readPreference(STORAGE_KEY);
    if (saved !== 'light' && saved !== 'dark') applyTheme(event.matches ? 'dark' : 'light');
  });
}
