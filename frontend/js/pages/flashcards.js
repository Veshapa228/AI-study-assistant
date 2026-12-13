import { requireAuth } from '../api/auth.js';
import { createDeck, deleteDeck, listDecks, reviewCard, reviewSession } from '../api/study.js';
import { mountAppShell } from '../components/app-shell.js';
import { shareButton } from '../components/share-dialog.js';
import { createGenerateDialog } from '../components/generate-dialog.js';
import { t } from '../i18n/index.js';
import { el, emptyState } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { confirmAction } from '../components/confirm-dialog.js';

const listEl = document.getElementById('decks-list');
const panelEl = document.getElementById('review-panel');
const errorEl = document.getElementById('flashcards-error');
const generateButton = document.getElementById('generate-deck');

/** @type {Array<object>} */
let queue = [];
let showingBack = false;

const generator = createGenerateDialog({
  kind: 'deck',
  onGenerate: async ({ subjectId, documentId, count }) => {
    await createDeck(subjectId, documentId, count);
    await load();
  },
});

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = !message;
}

async function load() {
  const data = await listDecks();
  if (!data.items.length) {
    listEl.replaceChildren(
      emptyState({
        iconName: 'style',
        title: t('flashcards.emptyTitle'),
        text: t('flashcards.empty'),
        action: el(
          'button',
          {
            className: 'button button--primary',
            attrs: { type: 'button' },
            on: { click: () => void generator.open() },
          },
          [t('flashcards.generate')],
        ),
      }),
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
          shareButton({ itemType: 'deck', itemId: deck.id, title: deck.title }),
          el(
            'button',
            {
              className: 'button button--secondary button--sm',
              attrs: { type: 'button' },
              on: {
                click: async () => {
                  if (
                    !(await confirmAction(t('flashcards.deleteConfirm'), {
                      confirmLabel: t('common.delete'),
                    }))
                  )
                    return;
                  try {
                    await deleteDeck(deck.id);
                    await load();
                  } catch (error) {
                    showError(errorMessage(error));
                  }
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

generateButton.addEventListener('click', () => void generator.open());

const user = await requireAuth();
mountAppShell({ activeNav: 'flashcards', titleKey: 'flashcards.documentTitle', user });
try {
  await load();
  const deepLinkId = new URLSearchParams(window.location.search).get('id');
  if (deepLinkId) {
    await startReview(deepLinkId, false);
  }
} catch (error) {
  showError(errorMessage(error));
}
