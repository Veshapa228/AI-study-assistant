// Safe wrappers around localStorage, which throws when storage is disabled or full.
// Only non-sensitive preferences are stored here — never tokens or personal data.

export function readPreference(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writePreference(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // The preference simply is not remembered.
  }
}
