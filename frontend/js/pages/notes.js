import { requireAuth } from '../api/auth.js';
import { listSubjects } from '../api/documents.js';
import { createNote, deleteNote, getNote, listNotes } from '../api/study.js';
import { mountAppShell } from '../components/app-shell.js';
import { t } from '../i18n/index.js';
import { el } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';

const listEl = document.getElementById('notes-list');
const errorEl = document.getElementById('notes-error');
const generateButton = document.getElementById('generate-note');

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = !message;
}

function renderNotes(items) {
  if (!items.length) {
    listEl.replaceChildren(
      el('p', { className: 'text-body-sm text-muted', text: t('notes.empty') }),
    );
    return;
  }
  listEl.replaceChildren(
    ...items.map((note) =>
      el('article', { className: 'study-card' }, [
        el('h2', { className: 'study-card__title', text: note.title }),
        el('pre', { className: 'study-card__body', text: note.content.slice(0, 1200) }),
        el(
          'button',
          {
            className: 'button button--secondary button--sm',
            attrs: { type: 'button' },
            on: {
              click: async () => {
                if (!window.confirm(t('notes.deleteConfirm'))) return;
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
      ]),
    ),
  );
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
  renderNotes(items);
}

generateButton.addEventListener('click', async () => {
  showError('');
  generateButton.disabled = true;
  try {
    const subjects = (await listSubjects()).items;
    if (!subjects.length) {
      showError(t('notes.needSubject'));
      return;
    }
    await createNote(subjects[0].id);
    await load();
  } catch (error) {
    showError(errorMessage(error));
  } finally {
    generateButton.disabled = false;
  }
});

const user = await requireAuth();
mountAppShell({ activeNav: 'notes', titleKey: 'notes.documentTitle', user });
try {
  await load();
} catch (error) {
  showError(errorMessage(error));
}
