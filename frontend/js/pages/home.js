// Home dashboard: Continue studying + progress summary (FR-PROG-1, FR-PROG-2).

import { requireAuth } from '../api/auth.js';
import { getProgressSummary, getWeakTopics } from '../api/progress.js';
import { mountAppShell } from '../components/app-shell.js';
import { mountNationalProgress } from '../components/national-dashboard.js';
import { openPhotoStudy } from '../components/photo-study.js';
import { t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

const user = await requireAuth();
mountAppShell({ activeNav: 'dashboard', titleKey: 'home.documentTitle', user });
mountNationalProgress(document.getElementById('national-progress'));
document.getElementById('open-photo-study')?.addEventListener('click', () => {
  void openPhotoStudy();
});

const continueCard = document.getElementById('continue-card');
const continueTitle = document.getElementById('continue-title');
const continueAction = document.getElementById('continue-action');
const continueLink = document.getElementById('continue-link');
const progressError = document.getElementById('progress-error');
const progressStats = document.getElementById('progress-stats');
const activityChart = document.getElementById('activity-chart');
const scoresList = document.getElementById('scores-list');
const weakList = document.getElementById('weak-list');

function showError(error) {
  progressError.replaceChildren(
    icon('error'),
    el('div', { className: 'alert__body' }, [
      el('p', { className: 'text-label-md', text: t('progress.loadFailed') }),
      el('p', { text: errorMessage(error) }),
    ]),
  );
  progressError.hidden = false;
}

function emptyBlock(messageKey) {
  return el('div', { className: 'empty-state' }, [
    el('p', { className: 'empty-state__copy text-body-sm text-muted', text: t(messageKey) }),
  ]);
}

function renderContinue(item) {
  if (!item) {
    continueCard.hidden = true;
    return;
  }
  continueTitle.textContent = item.title;
  continueAction.textContent = t(item.suggested_action);
  continueLink.href = item.href;
  continueLink.replaceChildren(
    el('span', { text: t('progress.continueCta') }),
    icon('arrow_forward', 'icon--sm'),
  );
  continueCard.hidden = false;
}

// Flame levels: the flame grows with every day and changes look at these day counts.
const STREAK_TIERS = [1, 3, 7, 14, 30];
const STREAK_FULL_SIZE_DAYS = 30;

function renderStreak(days) {
  const card = document.getElementById('streak-card');
  const tier = STREAK_TIERS.filter((threshold) => days >= threshold).length;
  // 0 days: a small ember. Then the flame grows a little each day up to full size at 30 days.
  const growth = Math.min(days, STREAK_FULL_SIZE_DAYS) / STREAK_FULL_SIZE_DAYS;
  const scale = days > 0 ? 0.4 + 0.6 * growth : 0.35;
  card.dataset.tier = String(tier);
  // CSSOM, not a style attribute: the CSP blocks inline styles.
  card.style.setProperty('--flame-scale', scale.toFixed(3));

  document.getElementById('stat-streak').textContent = String(days);
  document.getElementById('stat-streak-unit').textContent = t(
    days === 1 ? 'progress.streakDay' : 'progress.streakDays',
  );
  const next = STREAK_TIERS.find((threshold) => threshold > days);
  const hint = document.getElementById('stat-streak-hint');
  if (days === 0) hint.textContent = t('progress.streakStart');
  else if (next === undefined) hint.textContent = t('progress.streakMax');
  else hint.textContent = t('progress.streakNext', { count: next - days });
}

function renderStats(summary) {
  renderStreak(summary.streak_days);
  document.getElementById('stat-unlearned').textContent = String(summary.flashcards.learning);
  document.getElementById('stat-known').textContent = String(summary.flashcards.known);
  document.getElementById('flash-total').textContent = String(summary.flashcards.total);
  document.getElementById('flash-learning').textContent = String(summary.flashcards.learning);
  document.getElementById('flash-known').textContent = String(summary.flashcards.known);
  progressStats.setAttribute('aria-busy', 'false');
}

function renderActivity(days) {
  const max = Math.max(1, ...days.map((day) => day.count));
  activityChart.replaceChildren(
    ...days.map((day) => {
      const height = Math.round((day.count / max) * 100);
      return el('div', { className: 'activity-chart__day' }, [
        el('div', {
          className: 'activity-chart__bar',
          style: { height: `${Math.max(day.count > 0 ? 12 : 4, height)}%` },
          attrs: {
            title: `${day.date}: ${day.count}`,
            'aria-label': t('progress.activityBar', { date: day.date, count: day.count }),
          },
        }),
        el('span', {
          className: 'activity-chart__label tabular-nums',
          text: day.date.slice(5),
        }),
      ]);
    }),
  );
}

function renderScores(scores) {
  if (!scores.length) {
    scoresList.replaceChildren(emptyBlock('progress.scoresEmpty'));
    return;
  }
  scoresList.replaceChildren(
    ...scores.map((row) => {
      const scoreText =
        row.score === null || row.max_score === null ? '—' : `${row.score}/${row.max_score}`;
      return el('div', { className: 'list-row' }, [
        el('div', { className: 'list-row__main' }, [
          el('p', { className: 'text-label-md', text: row.quiz_title }),
          el('p', { className: 'text-body-sm text-muted', text: row.subject_name }),
        ]),
        el('span', { className: 'status-pill status-pill--info tabular-nums', text: scoreText }),
      ]);
    }),
  );
}

function renderWeakTopics(items) {
  if (!items.length) {
    weakList.replaceChildren(emptyBlock('progress.weakEmpty'));
    return;
  }
  weakList.replaceChildren(
    ...items.map((item) =>
      el('div', { className: 'list-row' }, [
        el('p', { className: 'text-label-md', text: item.topic }),
        el('span', {
          className: 'status-pill status-pill--muted tabular-nums',
          text: t('progress.wrongCount', { count: item.wrong_count }),
        }),
      ]),
    ),
  );
}

async function loadDashboard() {
  progressStats.setAttribute('aria-busy', 'true');
  try {
    const [summary, weak] = await Promise.all([getProgressSummary(), getWeakTopics()]);
    progressError.hidden = true;
    progressError.replaceChildren();
    renderContinue(summary.continue_studying);
    renderStats(summary);
    renderActivity(summary.activity_last_7_days);
    renderScores(summary.quiz_scores);
    renderWeakTopics(weak.items);
  } catch (error) {
    showError(error);
    progressStats.setAttribute('aria-busy', 'false');
  }
}

document.addEventListener('app:languagechange', loadDashboard);
loadDashboard();
