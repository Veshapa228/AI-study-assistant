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
  if (!(error instanceof ApiError)) return t('error.generic');
  // A stable reason in the details (e.g. "no_document_text") is more specific than the code.
  const reason = error.details?.reason;
  if (typeof reason === 'string' && hasTranslation(`error.reason.${reason}`)) {
    return t(`error.reason.${reason}`);
  }
  if (hasTranslation(`error.${error.code}`)) return t(`error.${error.code}`);
  return t('error.generic');
}

/**
 * The message for pages opened from an e-mail link (verify e-mail, reset password), where a
 * validation error means the link itself is invalid or has expired.
 * @param {unknown} error
 * @returns {string}
 */
export function linkErrorMessage(error) {
  if (error instanceof ApiError && error.code === 'VALIDATION_ERROR') {
    return t('error.invalidLink');
  }
  return errorMessage(error);
}

/**
 * A specific message when the server rejected a password for the length policy (its generic
 * VALIDATION_ERROR text is about links and would not tell the user what to change).
 * @param {unknown} error
 * @returns {string|null}
 */
export function serverPasswordMessage(error) {
  if (!(error instanceof ApiError) || error.code !== 'VALIDATION_ERROR') return null;
  const details = error.details ?? {};
  if (typeof details.min_length === 'number') {
    return t('auth.passwordTooShort', { min: details.min_length });
  }
  const fields = Array.isArray(details.fields) ? details.fields : [];
  const passwordField = fields.find((field) =>
    (field.location ?? []).some((part) => part === 'password' || part === 'new_password'),
  );
  return passwordField ? t('auth.passwordTooLong', { max: 128 }) : null;
}
