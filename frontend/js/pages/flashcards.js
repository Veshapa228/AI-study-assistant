import { requireAuth } from '../api/auth.js';
import { createDeck, deleteDeck, listDecks, reviewCard, reviewSession } from '../api/study.js';
import { mountAppShell } from '../components/app-shell.js';
import { t } from '../i18n/index.js';
import { el } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { populateSubjectSelect, selectedSubjectId } from '../utils/study-scope.js';

const listEl = document.getElementById('decks-list');
const panelEl = document.getElementById('review-panel');
const errorEl = document.getElementById('flashcards-error');
const generateButton = document.getElementById('generate-deck');
const subjectSelect = document.getElementById('deck-subject');

/** @type {Array<object>} */
let queue = [];
let showingBack = false;

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = !message;
}

async function load() {
  const data = await listDecks();
  if (!data.items.length) {
    listEl.replaceChildren(
      el('p', { className: 'text-body-sm text-muted', text: t('flashcards.empty') }),
    );
    return;
  }
  listEl.replaceChildren(
    ...data.items.map((deck) =>
      el('article', { className: 'study-card' }, [
        el('h2', { className: 'study-card__title', text: deck.title }),
        el('p', {
          className: 'text-body-sm text-muted',
          text: t('flashcards.dueCount', { due: deck.due_count, total: deck.card_count }),
        }),
        el('div', { className: 'study-card__actions' }, [
          el(
            'button',
            {
              className: 'button button--primary button--sm',
              attrs: { type: 'button' },
              on: { click: () => void startReview(deck.id, false) },
            },
            [t('flashcards.reviewDue')],
          ),
          el(
            'button',
            {
              className: 'button button--secondary button--sm',
              attrs: { type: 'button' },
              on: { click: () => void startReview(deck.id, true) },
            },
            [t('flashcards.practiceAll')],
          ),
          el(
            'button',
            {
              className: 'button button--secondary button--sm',
              attrs: { type: 'button' },
              on: {
                click: async () => {
                  if (!window.confirm(t('flashcards.deleteConfirm'))) return;
                  await deleteDeck(deck.id);
                  await load();
                },
              },
            },
            [t('flashcards.delete')],
          ),
        ]),
      ]),
    ),
  );
}

function renderCard() {
  panelEl.hidden = false;
  if (!queue.length) {
    panelEl.replaceChildren(el('p', { text: t('flashcards.sessionDone') }));
    void load();
    return;
  }
  const card = queue[0];
  panelEl.replaceChildren(
    el('article', { className: 'study-card' }, [
      el('p', {
        className: 'text-body-sm text-muted',
        text: t('flashcards.box', { box: card.leitner_box }),
      }),
      el('h2', { text: showingBack ? card.back : card.front }),
      el('div', { className: 'study-card__actions' }, [
        el(
          'button',
          {
            className: 'button button--secondary',
            attrs: { type: 'button' },
            on: {
              click: () => {
                showingBack = !showingBack;
                renderCard();
              },
            },
          },
          [showingBack ? t('flashcards.showFront') : t('flashcards.showBack')],
        ),
        el(
          'button',
          {
            className: 'button button--primary',
            attrs: { type: 'button' },
            on: { click: () => void answer(true) },
          },
          [t('flashcards.known')],
        ),
        el(
          'button',
          {
            className: 'button button--secondary',
            attrs: { type: 'button' },
            on: { click: () => void answer(false) },
          },
          [t('flashcards.learning')],
        ),
      ]),
    ]),
  );
}

async function startReview(deckId, practiceAll) {
  showError('');
  queue = await reviewSession(deckId, practiceAll);
  showingBack = false;
  renderCard();
}

async function answer(known) {
  const card = queue[0];
  if (!card) return;
  try {
    await reviewCard(card.id, known);
    queue = queue.slice(1);
    showingBack = false;
    renderCard();
  } catch (error) {
    showError(errorMessage(error));
  }
}

generateButton.addEventListener('click', async () => {
  showError('');
  const subjectId = selectedSubjectId(subjectSelect);
  if (!subjectId) {
    showError(t('study.needSubjectPick'));
    return;
  }
  generateButton.disabled = true;
  try {
    await createDeck(subjectId, null, 8);
    await load();
  } catch (error) {
    showError(errorMessage(error));
  } finally {
    generateButton.disabled = false;
  }
});

const user = await requireAuth();
mountAppShell({ activeNav: 'flashcards', titleKey: 'flashcards.documentTitle', user });
try {
  await populateSubjectSelect(subjectSelect);
  await load();
  const deepLinkId = new URLSearchParams(window.location.search).get('id');
  if (deepLinkId) {
    await startReview(deepLinkId, false);
  }
} catch (error) {
  showError(errorMessage(error));
}
