// Read the non-HttpOnly CSRF cookie set by login (ADR 0002). The session cookie is HttpOnly
// and cannot be read here; the CSRF cookie exists so JavaScript can send X-CSRF-Token.

const CSRF_COOKIE = 'csrf';
const HOST_CSRF_COOKIE = '__Host-csrf';

/** @returns {string|null} */
export function readCsrfToken() {
  const cookies = document.cookie ? document.cookie.split('; ') : [];
  for (const name of [HOST_CSRF_COOKIE, CSRF_COOKIE]) {
    const prefix = `${name}=`;
    const row = cookies.find((part) => part.startsWith(prefix));
    if (row) return decodeURIComponent(row.slice(prefix.length));
  }
  return null;
}
