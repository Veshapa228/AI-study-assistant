// Locale-aware formatting with the browser's built-in Intl API.

/**
 * @param {Date} date
 * @param {string} language - Interface language code, e.g. 'en' or 'ka'.
 * @returns {string} e.g. "17:42:05" (24-hour clock, as used in Georgia)
 */
export function formatTime(date, language) {
  return new Intl.DateTimeFormat(language, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  }).format(date);
}
