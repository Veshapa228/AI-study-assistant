import { requireAuth } from '../api/auth.js';
import {
  createQuiz,
  deleteQuiz,
  getQuiz,
  listQuizzes,
  startAttempt,
  submitAttempt,
} from '../api/study.js';
import { mountAppShell } from '../components/app-shell.js';
import { shareButton } from '../components/share-dialog.js';
import { createGenerateDialog } from '../components/generate-dialog.js';
import { t } from '../i18n/index.js';
import { el, emptyState } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { confirmAction } from '../components/confirm-dialog.js';

const listEl = document.getElementById('quizzes-list');
const panelEl = document.getElementById('quiz-panel');
const errorEl = document.getElementById('quizzes-error');
const generateButton = document.getElementById('generate-quiz');

const generator = createGenerateDialog({
  kind: 'quiz',
  onGenerate: async ({ subjectId, documentId, count }) => {
    await createQuiz(subjectId, documentId, count);
    await load();
  },
});

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = !message;
}

async function load() {
  const data = await listQuizzes();
  if (!data.items.length) {
    listEl.replaceChildren(
      emptyState({
        iconName: 'quiz',
        title: t('quizzes.emptyTitle'),
        text: t('quizzes.empty'),
        action: el(
          'button',
          {
            className: 'button button--primary',
            attrs: { type: 'button' },
            on: { click: () => void generator.open() },
          },
          [t('quizzes.generate')],
        ),
      }),
    );
    return;
  }
  listEl.replaceChildren(
    ...data.items.map((quiz) =>
      el('article', { className: 'study-card' }, [
        el('h2', { className: 'study-card__title', text: quiz.title }),
        el('p', {
          className: 'text-body-sm text-muted',
          text: t('quizzes.questionCount', { count: quiz.question_count }),
        }),
        el('div', { className: 'study-card__actions' }, [
          el(
            'button',
            {
              className: 'button button--primary button--sm',
              attrs: { type: 'button' },
              on: { click: () => void takeQuiz(quiz.id) },
            },
            [t('quizzes.take')],
          ),
          shareButton({ itemType: 'quiz', itemId: quiz.id, title: quiz.title }),
          el(
            'button',
            {
              className: 'button button--secondary button--sm',
              attrs: { type: 'button' },
              on: {
                click: async () => {
                  if (
                    !(await confirmAction(t('quizzes.deleteConfirm'), {
                      confirmLabel: t('common.delete'),
                    }))
                  )
                    return;
                  try {
                    await deleteQuiz(quiz.id);
                    await load();
                  } catch (error) {
                    showError(errorMessage(error));
                  }
                },
              },
            },
            [t('quizzes.delete')],
          ),
        ]),
      ]),
    ),
  );
}

async function takeQuiz(quizId) {
  showError('');
  const quiz = await getQuiz(quizId);
  const attempt = await startAttempt(quizId);
  const answers = new Map();
  panelEl.hidden = false;
  panelEl.replaceChildren(
    el('h2', { text: quiz.title }),
    ...quiz.questions.map((question) => {
      const options = question.options || [];
      return el('fieldset', { className: 'study-card' }, [
        el('legend', { text: question.question_text }),
        ...options.map((option) =>
          el('label', { className: 'chat-composer__web' }, [
            el('input', {
              attrs: { type: 'radio', name: question.id, value: option },
              on: {
                change: () => answers.set(question.id, option),
              },
            }),
            el('span', { text: option }),
          ]),
        ),
      ]);
    }),
    el(
      'button',
      {
        className: 'button button--primary',
        attrs: { type: 'button' },
        on: {
          click: async () => {
            try {
              const payload = quiz.questions.map((question) => ({
                question_id: question.id,
                given_answer: answers.get(question.id) || '',
              }));
              if (payload.some((item) => !item.given_answer)) {
                showError(t('quizzes.answerAll'));
                return;
              }
              const result = await submitAttempt(quizId, attempt.id, payload);
              panelEl.replaceChildren(
                el('h2', { text: t('quizzes.resultTitle') }),
                el('p', {
                  text: t('quizzes.score', {
                    score: result.attempt.score,
                    max: result.attempt.max_score,
                  }),
                }),
                ...result.answers.map((answer) =>
                  el('p', {
                    className: 'text-body-sm',
                    text: `${answer.is_correct ? '✓' : '✗'} ${answer.given_answer} → ${answer.correct_answer}. ${answer.explanation}`,
                  }),
                ),
              );
            } catch (error) {
              showError(errorMessage(error));
            }
          },
        },
      },
      [t('quizzes.submit')],
    ),
  );
}

generateButton.addEventListener('click', () => void generator.open());

const user = await requireAuth();
mountAppShell({ activeNav: 'quizzes', titleKey: 'quizzes.documentTitle', user });
try {
  await load();
  const deepLinkId = new URLSearchParams(window.location.search).get('id');
  if (deepLinkId) {
    await takeQuiz(deepLinkId);
  }
} catch (error) {
  showError(errorMessage(error));
}
