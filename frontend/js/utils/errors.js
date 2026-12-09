// Turn errors into messages for users, in the interface language.

import { ApiError } from '../api/client.js';
import { hasTranslation, t } from '../i18n/index.js';

/**
 * A translated, user-friendly message for an error. Server messages are in English and meant
 * for developers, so the stable error code is translated instead.
 * @param {unknown} error
 * @returns {string}
 */
export function errorMessage(error) {
  if (error instanceof ApiError && hasTranslation(`error.${error.code}`)) {
    return t(`error.${error.code}`);
  }
  return t('error.generic');
}
