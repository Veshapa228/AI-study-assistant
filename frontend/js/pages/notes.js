import { requireAuth } from '../api/auth.js';
import { createNote, deleteNote, getNote, listNotes, notePdfUrl } from '../api/study.js';
import { mountAppShell } from '../components/app-shell.js';
import { createGenerateDialog } from '../components/generate-dialog.js';
import { shareButton } from '../components/share-dialog.js';
import { t } from '../i18n/index.js';
import { el, emptyState, icon } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { renderMarkdown } from '../utils/markdown.js';
import { confirmAction } from '../components/confirm-dialog.js';

const listEl = document.getElementById('notes-list');
const errorEl = document.getElementById('notes-error');
const generateButton = document.getElementById('generate-note');

// Notes longer than this start collapsed, with a "Show more" toggle.
const COLLAPSE_AFTER_CHARS = 700;

const generator = createGenerateDialog({
  kind: 'note',
  onGenerate: async ({ subjectId, documentId, language }) => {
    await createNote(subjectId, documentId, language);
    await load();
  },
});

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = !message;
}

function noteCard(note, expanded) {
  const body = el('div', { className: 'study-card__body md-content' }, [
    renderMarkdown(note.content, { skipTitle: note.title }),
  ]);
  const actions = [];
  if (note.content.length > COLLAPSE_AFTER_CHARS) {
    const bodyId = `note-body-${note.id}`;
    body.id = bodyId;
    const toggle = el('button', {
      className: 'button button--secondary button--sm',
      attrs: { type: 'button', 'aria-controls': bodyId },
    });
    const setExpanded = (open) => {
      body.classList.toggle('study-card__body--collapsed', !open);
      toggle.setAttribute('aria-expanded', String(open));
      toggle.textContent = t(open ? 'notes.showLess' : 'notes.showMore');
    };
    toggle.addEventListener('click', () =>
      setExpanded(body.classList.contains('study-card__body--collapsed')),
    );
    setExpanded(expanded);
    actions.push(toggle);
  }
  actions.push(
    el(
      'a',
      {
        className: 'button button--secondary button--sm',
        attrs: { href: notePdfUrl(note.id), download: '', title: t('notes.downloadPdfHint') },
      },
      [icon('picture_as_pdf', 'icon--sm'), el('span', { text: t('notes.downloadPdf') })],
    ),
  );
  const linkBadge = el('span', { className: 'note-link-badge' }, [
    icon('public', 'icon--sm'),
    el('span', { text: t('notes.publicLinkOn') }),
  ]);
  linkBadge.hidden = !note.share_token;
  actions.push(
    shareButton({
      itemType: 'note',
      itemId: note.id,
      title: note.title,
      shareToken: note.share_token ?? null,
      onLinkChange: (token) => {
        note.share_token = token;
        linkBadge.hidden = !token;
      },
    }),
  );
  actions.push(
    el(
      'button',
      {
        className: 'button button--secondary button--sm',
        attrs: { type: 'button' },
        on: {
          click: async () => {
            if (
              !(await confirmAction(t('notes.deleteConfirm'), { confirmLabel: t('common.delete') }))
            )
              return;
            try {
              await deleteNote(note.id);
              await load();
            } catch (error) {
              showError(errorMessage(error));
            }
          },
        },
      },
      [t('notes.delete')],
    ),
  );
  return el('article', { className: 'study-card' }, [
    el('div', { className: 'note-card__head' }, [
      el('h2', { className: 'study-card__title', text: note.title }),
      linkBadge,
    ]),
    body,
    el('div', { className: 'study-card__actions' }, actions),
  ]);
}

function renderNotes(items, expandedId = null) {
  if (!items.length) {
    listEl.replaceChildren(
      emptyState({
        iconName: 'description',
        title: t('notes.emptyTitle'),
        text: t('notes.empty'),
        action: el(
          'button',
          {
            className: 'button button--primary',
            attrs: { type: 'button' },
            on: { click: () => void generator.open() },
          },
          [t('notes.generate')],
        ),
      }),
    );
    return;
  }
  listEl.replaceChildren(...items.map((note) => noteCard(note, note.id === expandedId)));
}

async function load() {
  showError('');
  const data = await listNotes();
  const deepLinkId = new URLSearchParams(window.location.search).get('id');
  let items = data.items;
  if (deepLinkId) {
    try {
      const note = await getNote(deepLinkId);
      items = [note, ...data.items.filter((item) => item.id !== note.id)];
    } catch {
      // Keep the full list if the deep link is missing or inaccessible.
    }
  }
  renderNotes(items, deepLinkId);
}

generateButton.addEventListener('click', () => void generator.open());

const user = await requireAuth();
mountAppShell({ activeNav: 'notes', titleKey: 'notes.documentTitle', user });
try {
  await load();
} catch (error) {
  showError(errorMessage(error));
}
