// Names for Georgian national exam subjects, variants and attempts.

import { t } from '../i18n/index.js';

const ROMAN = { 1: 'I', 2: 'II', 3: 'III', 4: 'IV' };
// A colour per subject for its badge (hue in degrees).
const HUES = {
  georgian: 160,
  english: 210,
  german: 30,
  french: 250,
  russian: 0,
  math: 190,
  history: 35,
  geography: 120,
  biology: 140,
  chemistry: 280,
  physics: 225,
  literature: 330,
  civics: 15,
  art: 300,
  skills: 50,
  ossetian: 95,
};

export function subjectName(key) {
  return t(`national.subject.${key}`);
}

/** Up to two letters for a subject's badge, from its name in the current language. */
export function subjectInitials(key) {
  const words = subjectName(key).split(/\s+/).filter(Boolean);
  return (
    words.length > 1 && key !== 'georgian' ? words[0][0] + words[1][0] : words[0].slice(0, 2)
  ).toLocaleUpperCase();
}

export function subjectHue(key) {
  return String(HUES[key] ?? 160);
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
