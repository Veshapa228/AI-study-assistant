// Names for Georgian national exam subjects, variants and attempts.

import { t } from '../i18n/index.js';

const ROMAN = { 1: 'I', 2: 'II', 3: 'III', 4: 'IV' };
export function subjectName(key) {
  return t(`national.subject.${key}`);
}

export function variantLabel(variant) {
  if (ROMAN[variant]) return t('national.variant', { number: ROMAN[variant] });
  return t(`national.variant.${variant}`);
}

/** "Mathematics 2026 · Variant I" */
export function attemptTitle(attempt) {
  return t('national.attemptTitle', {
    subject: subjectName(attempt.subject),
    year: attempt.year,
    variant: variantLabel(attempt.variant),
  });
}

export function attemptHref(attempt) {
  return `/national-exam.html?attempt=${encodeURIComponent(attempt.id)}`;
}
