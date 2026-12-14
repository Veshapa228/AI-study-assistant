// Interface translations (FR-I18N-1).
//
// Every interface string is looked up by key with t('key'). Static HTML marks translatable
// text with data-i18n="key" and attributes with data-i18n-attr="attribute:key;attribute:key".
// Before login the language comes from this browser. Signed in, the app shell keeps the
// account setting (which the server uses for AI answers) in step with it.

import { readPreference, writePreference } from '../utils/storage.js';
import en from './en.js';
import ka from './ka.js';

const STORAGE_KEY = 'ui-language';
const DICTIONARIES = { en, ka };

/** Language names are always shown in their own language. */
export const LANGUAGES = [
  { code: 'en', name: 'English' },
  { code: 'ka', name: 'ქართული' },
];

function isSupported(code) {
  return Object.hasOwn(DICTIONARIES, code);
}

/** Resolve the pre-login UI language from storage, then the browser, then English. */
export function detectLanguage() {
  const saved = readPreference(STORAGE_KEY);
  if (isSupported(saved)) return saved;
  // The browser lists languages in the user's order of preference, e.g. ['ka-GE', 'en-US'].
  const preferred = navigator.languages ?? [navigator.language];
  for (const tag of preferred) {
    const code = tag?.toLowerCase().split('-')[0];
    if (isSupported(code)) return code;
  }
  return 'en';
}

let current = detectLanguage();
document.documentElement.lang = current;

export function getLanguage() {
  return current;
}

/** True when the user picked a language in this browser (not just the browser default). */
export function hasLanguagePreference() {
  return isSupported(readPreference(STORAGE_KEY));
}

export function hasTranslation(key) {
  return Object.hasOwn(DICTIONARIES.en, key);
}

/**
 * Translate a key, replacing {placeholders} with values from params.
 * Falls back to English, then to the key itself, so a missing translation is visible but harmless.
 * @param {string} key
 * @param {Record<string, string|number>} [params]
 * @returns {string}
 */
export function t(key, params = {}) {
  const template = DICTIONARIES[current][key] ?? DICTIONARIES.en[key];
  if (template === undefined) {
    console.warn(`Missing translation: ${key}`);
    return key;
  }
  return template.replace(/\{(\w+)\}/g, (placeholder, name) =>
    Object.hasOwn(params, name) ? String(params[name]) : placeholder,
  );
}

/** Translate all marked elements inside root. */
export function translatePage(root = document) {
  for (const element of root.querySelectorAll('[data-i18n]')) {
    element.textContent = t(element.dataset.i18n);
  }
  for (const element of root.querySelectorAll('[data-i18n-attr]')) {
    for (const pair of element.dataset.i18nAttr.split(';')) {
      const [attribute, key] = pair.split(':').map((part) => part.trim());
      if (attribute && key) element.setAttribute(attribute, t(key));
    }
  }
}

/** Change the interface language, remember it in this browser, and re-translate the page. */
export function setLanguage(code) {
  if (!isSupported(code) || code === current) return;
  current = code;
  document.documentElement.lang = code;
  writePreference(STORAGE_KEY, code);
  translatePage();
  document.dispatchEvent(new CustomEvent('app:languagechange', { detail: { language: code } }));
}
