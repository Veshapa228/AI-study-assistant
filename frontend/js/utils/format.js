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

/**
 * @param {Date} date
 * @param {string} language
 * @returns {string} e.g. "9 Dec 2026, 17:42"
 */
export function formatDateTime(date, language) {
  return new Intl.DateTimeFormat(language, {
    dateStyle: 'medium',
    timeStyle: 'short',
    hourCycle: 'h23',
  }).format(date);
}

/**
 * @param {Date} date
 * @param {string} language
 * @returns {string} e.g. "Dec 9, 2026"
 */
export function formatDate(date, language) {
  return new Intl.DateTimeFormat(language, { dateStyle: 'medium' }).format(date);
}

/**
 * @param {number} bytes
 * @param {string} language
 * @returns {string} e.g. "1.4 MB" or "820 kB"
 */
export function formatFileSize(bytes, language) {
  const megabytes = bytes / (1024 * 1024);
  const [value, unit] = megabytes >= 1 ? [megabytes, 'megabyte'] : [bytes / 1024, 'kilobyte'];
  return new Intl.NumberFormat(language, {
    style: 'unit',
    unit,
    maximumFractionDigits: 1,
  }).format(value);
}
