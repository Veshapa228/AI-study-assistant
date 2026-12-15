import { requireAuth } from '../api/auth.js';
import {
  deleteDocument,
  deleteSubject,
  getSubject,
  listDocuments,
  retryDocument,
  updateSubject,
  uploadDocumentWithProgress,
} from '../api/documents.js';
import { mountAppShell } from '../components/app-shell.js';
import { openPhotoStudy } from '../components/photo-study.js';
import { getLanguage, hasTranslation, t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { formatDate, formatFileSize } from '../utils/format.js';
import { confirmAction } from '../components/confirm-dialog.js';

const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const ALLOWED_EXTENSIONS = ['pdf', 'docx', 'pptx'];
const POLL_INTERVAL_MS = 3000;
const IN_PROGRESS = new Set(['pending', 'processing']);
const FILE_ICON = { pdf: 'picture_as_pdf', pptx: 'slideshow', docx: 'description' };

const subjectId = new URLSearchParams(window.location.search).get('id');

const subjectError = document.getElementById('subject-error');
const subjectErrorText = document.getElementById('subject-error-text');
const contentEl = document.getElementById('subject-content');
const titleEl = document.getElementById('page-title');
const breadcrumbCurrent = document.getElementById('breadcrumb-current');
const descriptionEl = document.getElementById('subject-description');
const statDocuments = document.getElementById('stat-documents');
const statPages = document.getElementById('stat-pages');
const statUpdated = document.getElementById('stat-updated');
const dropzone = document.getElementById('dropzone');
const fileInput = document.getElementById('file-input');
const browseButton = document.getElementById('browse-files');
const emptyUploadCta = document.getElementById('empty-upload-cta');
const uploadErrorBanner = document.getElementById('upload-error-banner');
const uploadErrorText = document.getElementById('upload-error-text');
const uploadQueueEl = document.getElementById('upload-queue');
const documentsError = document.getElementById('documents-error');
const documentsEmpty = document.getElementById('documents-empty');
const documentsMobile = document.getElementById('documents-mobile');
const tableHost = document.getElementById('documents-table-host');
const editButton = document.getElementById('edit-subject');
const deleteSubjectButton = document.getElementById('delete-subject');
const editDialog = document.getElementById('edit-dialog');
const editForm = document.getElementById('edit-form');
const editName = document.getElementById('edit-name');
const editDescription = document.getElementById('edit-description');
const editError = document.getElementById('edit-error');
const editCancel = document.getElementById('edit-cancel');

/** @type {{id: string, name: string, description: string|null} | null} */
let subject = null;
/** @type {Array<object>} */
let documents = [];
/** @type {Array<object>} */
let queueItems = [];
let pollTimer = null;
let queueSeq = 0;

function setMessage(element, message) {
  element.textContent = message;
  element.hidden = !message;
}

function showSubjectError(message) {
  contentEl.hidden = true;
  subjectErrorText.textContent = message;
  subjectError.hidden = false;
}

function showUploadError(message) {
  uploadErrorText.textContent = message;
  uploadErrorBanner.hidden = !message;
}

function failureReason(item) {
  const key = `error.${item.error_code}`;
  return hasTranslation(key) ? t(key) : t('error.generic');
}

function fileTypeIcon(fileType) {
  return FILE_ICON[fileType] ?? 'description';
}

function extensionOf(filename) {
  return filename.split('.').pop()?.toLowerCase() ?? '';
}

function validateFile(file) {
  const extension = extensionOf(file.name);
  if (!ALLOWED_EXTENSIONS.includes(extension)) return t('error.UNSUPPORTED_MEDIA_TYPE');
  if (file.size > MAX_UPLOAD_BYTES) return t('error.PAYLOAD_TOO_LARGE');
  return '';
}

function lengthLabel(item) {
  if (item.page_count === null) return '—';
  if (item.file_type === 'pptx') {
    return t(item.page_count === 1 ? 'document.slidesOne' : 'document.slides', {
      count: item.page_count,
    });
  }
  return t(item.page_count === 1 ? 'document.pagesOne' : 'document.pages', {
    count: item.page_count,
  });
}

function statusSublabel(item) {
  if (item.status === 'failed') return failureReason(item);
  if (item.status === 'processing') return t('document.stage.extracting');
  if (item.status === 'pending') return t('document.stage.queued');
  return t(`document.type.${item.file_type}`);
}

function statusPill(item) {
  const variant = {
    ready: 'status-pill--ok',
    failed: 'status-pill--error',
    processing: 'status-pill--info',
    pending: 'status-pill--muted',
  }[item.status];
  const iconName = {
    ready: 'check_circle',
    failed: 'error',
    processing: 'progress_activity',
    pending: 'schedule',
  }[item.status];
  const spinning = item.status === 'processing' ? 'icon--spin' : '';
  return el('span', { className: `status-pill ${variant ?? ''}`.trim() }, [
    icon(iconName, spinning),
    el('span', { text: t(`document.status.${item.status}`) }),
  ]);
}

function renderSubject() {
  // After the app shell's own title update (also on a language change), name the subject in
  // the browser tab.
  queueMicrotask(() => {
    document.title = `${subject.name} — GiLu`;
  });
  titleEl.textContent = subject.name;
  titleEl.removeAttribute('data-i18n');
  breadcrumbCurrent.textContent = subject.name;
  if (subject.description) {
    descriptionEl.textContent = subject.description;
    descriptionEl.hidden = false;
  } else {
    descriptionEl.textContent = '';
    descriptionEl.hidden = true;
  }
}

function renderStats() {
  const language = getLanguage();
  statDocuments.textContent = String(documents.length);
  const pages = documents.reduce((sum, item) => sum + (item.page_count ?? 0), 0);
  statPages.textContent = String(pages);
  if (documents.length === 0) {
    statUpdated.textContent = '—';
    return;
  }
  const latest = documents.reduce((best, item) => {
    const time = Date.parse(item.updated_at ?? item.created_at);
    return time > best ? time : best;
  }, 0);
  statUpdated.textContent = formatDate(new Date(latest), language);
}

// --- Upload queue --------------------------------------------------------------------------

function stageState(item, stage) {
  // Stages: uploading | extracting | indexing | ready
  // Indexing is Phase 5; until then ready documents mark it complete with extracting.
  if (item.failed) return stage === 'uploading' && item.uploadPercent > 0 ? 'done' : 'todo';
  if (item.phase === 'uploading') {
    if (stage === 'uploading') return 'active';
    return 'todo';
  }
  if (item.phase === 'pending') {
    if (stage === 'uploading') return 'done';
    return 'todo';
  }
  if (item.phase === 'processing') {
    if (stage === 'uploading') return 'done';
    if (stage === 'extracting') return 'active';
    return 'todo';
  }
  if (item.phase === 'ready') return 'done';
  if (item.phase === 'failed') {
    if (stage === 'uploading') return 'done';
    if (stage === 'extracting') return 'active';
    return 'todo';
  }
  return 'todo';
}

function stageRow(item, stage, labelKey) {
  const state = stageState(item, stage);
  const iconName =
    state === 'done'
      ? 'check_circle'
      : state === 'active'
        ? 'progress_activity'
        : 'radio_button_unchecked';
  const spinning = state === 'active' ? 'icon--spin' : '';
  return el(
    'span',
    {
      className: `upload-stages__item${state === 'done' || state === 'active' ? ' upload-stages__item--active' : ''}`,
    },
    [icon(iconName, `icon--sm ${spinning}`.trim()), el('span', { text: t(labelKey) })],
  );
}

function queueMeta(item) {
  const language = getLanguage();
  const type = extensionOf(item.file.name).toUpperCase();
  const size = formatFileSize(item.file.size, language);
  if (item.failed) return `${type} · ${size} · ${item.error}`;
  if (item.phase === 'uploading') {
    return t('subject.queueUploading', { type, size, percent: item.uploadPercent });
  }
  if (item.phase === 'pending') return t('subject.queuePending', { type, size });
  if (item.phase === 'processing') return t('subject.queueProcessing', { type, size });
  if (item.phase === 'ready') return t('subject.queueReady', { type, size });
  if (item.phase === 'failed') return `${type} · ${size} · ${failureReason(item.doc)}`;
  return `${type} · ${size}`;
}

function renderQueueItem(item) {
  const type = extensionOf(item.file.name);
  const canCancel = item.phase === 'uploading';
  const uploadPercent = item.phase === 'uploading' ? item.uploadPercent : 100;
  const processingIndeterminate = item.phase === 'processing';
  const processingDone = item.phase === 'ready';

  const cancelBtn = canCancel
    ? el(
        'button',
        {
          className: 'button button--secondary button--compact',
          attrs: { type: 'button' },
          on: {
            click: () => {
              item.controller?.abort();
              queueItems = queueItems.filter((entry) => entry.id !== item.id);
              renderQueue();
            },
          },
        },
        [icon('close', 'icon--sm'), el('span', { text: t('common.cancel') })],
      )
    : null;

  const processingBar = el('div', {
    className: `progress-bar__fill${processingIndeterminate ? ' progress-bar__fill--indeterminate' : ''}`,
    style: processingIndeterminate ? {} : { width: processingDone ? '100%' : '0%' },
  });

  return el('article', { className: 'upload-item' }, [
    el('div', { className: 'upload-item__header' }, [
      el('div', { className: 'upload-item__file' }, [
        icon(fileTypeIcon(type)),
        el('div', { className: 'upload-item__copy' }, [
          el('p', { className: 'upload-item__name', text: item.file.name }),
          el('p', { className: 'text-body-sm text-muted tabular-nums', text: queueMeta(item) }),
        ]),
      ]),
      cancelBtn,
    ]),
    el('div', { className: 'upload-item__bars' }, [
      el('div', { className: 'progress-meter' }, [
        el('div', { className: 'progress-meter__label' }, [
          el('span', { text: t('subject.uploadProgress') }),
          el('span', {
            className: 'font-mono tabular-nums',
            text: `${uploadPercent}%`,
          }),
        ]),
        el(
          'div',
          {
            className: 'progress-bar',
            attrs: {
              role: 'progressbar',
              'aria-valuemin': '0',
              'aria-valuemax': '100',
              'aria-valuenow': String(uploadPercent),
              'aria-label': t('subject.uploadProgressNamed', { name: item.file.name }),
            },
          },
          [
            el('div', {
              className: 'progress-bar__fill progress-bar__fill--upload',
              style: { width: `${uploadPercent}%` },
            }),
          ],
        ),
      ]),
      el('div', { className: 'progress-meter' }, [
        el('div', { className: 'progress-meter__label' }, [
          el('span', { text: t('subject.processingProgress') }),
          el('span', {
            className: 'font-mono tabular-nums text-muted',
            text: processingDone ? '100%' : processingIndeterminate ? '…' : '0%',
          }),
        ]),
        el(
          'div',
          {
            className: 'progress-bar',
            attrs: {
              role: 'progressbar',
              'aria-valuemin': '0',
              'aria-valuemax': '100',
              'aria-valuenow': processingDone ? '100' : '0',
              'aria-busy': processingIndeterminate ? 'true' : 'false',
              'aria-label': t('subject.processingProgressNamed', { name: item.file.name }),
            },
          },
          [processingBar],
        ),
      ]),
    ]),
    el(
      'div',
      {
        className: 'upload-stages',
        attrs: { 'aria-label': t('subject.processingStages') },
      },
      [
        stageRow(item, 'uploading', 'document.stage.uploading'),
        stageRow(item, 'extracting', 'document.stage.extracting'),
        stageRow(item, 'indexing', 'document.stage.indexing'),
        stageRow(item, 'ready', 'document.stage.ready'),
      ],
    ),
  ]);
}

function renderQueue() {
  uploadQueueEl.hidden = queueItems.length === 0;
  uploadQueueEl.replaceChildren(...queueItems.map(renderQueueItem));
}

function syncQueueWithDocuments() {
  let changed = false;
  for (const item of queueItems) {
    if (!item.documentId) continue;
    const doc = documents.find((entry) => entry.id === item.documentId);
    if (!doc) continue;
    if (item.phase !== doc.status) {
      item.phase = doc.status;
      item.doc = doc;
      changed = true;
    }
  }
  const before = queueItems.length;
  queueItems = queueItems.filter((item) => {
    if (item.phase === 'ready') return false;
    if (item.phase === 'failed' && item.documentId) return false;
    return true;
  });
  if (changed || queueItems.length !== before) renderQueue();
}

async function enqueueFiles(fileList) {
  const files = [...fileList];
  if (files.length === 0) return;
  showUploadError('');
  for (const file of files) {
    const problem = validateFile(file);
    if (problem) {
      showUploadError(`${file.name}: ${problem}`);
      continue;
    }
    const item = {
      id: `q-${++queueSeq}`,
      file,
      phase: 'uploading',
      uploadPercent: 0,
      documentId: null,
      doc: null,
      failed: false,
      error: '',
      controller: new AbortController(),
    };
    queueItems = [item, ...queueItems];
    renderQueue();
    startUpload(item);
  }
  fileInput.value = '';
}

async function startUpload(item) {
  try {
    const doc = await uploadDocumentWithProgress(subjectId, item.file, {
      signal: item.controller.signal,
      onProgress: (percent) => {
        item.uploadPercent = percent;
        renderQueue();
      },
    });
    item.uploadPercent = 100;
    item.documentId = doc.id;
    item.doc = doc;
    item.phase = doc.status;
    renderQueue();
    await refreshDocuments();
  } catch (error) {
    if (error?.name === 'AbortError') return;
    item.failed = true;
    item.error = errorMessage(error);
    showUploadError(`${item.file.name}: ${item.error}`);
    queueItems = queueItems.filter((entry) => entry.id !== item.id);
    renderQueue();
  }
}

// --- Documents -----------------------------------------------------------------------------

// Study tools for a ready document: chat about it, or make notes, a quiz or flashcards from it.
const STUDY_LINKS = [
  { key: 'document.chatAbout', iconName: 'forum', page: '/chat.html', generate: false },
  { key: 'document.makeNotes', iconName: 'description', page: '/notes.html', generate: true },
  { key: 'document.makeQuiz', iconName: 'quiz', page: '/quizzes.html', generate: true },
  { key: 'document.makeCards', iconName: 'style', page: '/flashcards.html', generate: true },
];

function studyHref(link, item) {
  const params = new URLSearchParams({ document: item.id });
  if (link.generate) {
    params.set('generate', '1');
    params.set('subject', subjectId);
  }
  return `${link.page}?${params}`;
}

function documentActions(item) {
  const name = item.original_filename;
  const actions = el('div', { className: 'data-table__actions' });
  if (item.status === 'ready') {
    for (const link of STUDY_LINKS) {
      const label = t(link.key, { name });
      actions.append(
        el(
          'a',
          {
            className: 'icon-button doc-study-link',
            attrs: { href: studyHref(link, item), 'aria-label': label, title: label },
          },
          [icon(link.iconName)],
        ),
      );
    }
  }
  if (item.status === 'failed') {
    actions.append(
      el(
        'button',
        {
          className: 'button button--danger-outline button--compact',
          attrs: {
            type: 'button',
            'aria-label': t('document.retryNamed', { name }),
          },
          on: { click: () => runDocumentAction(() => retryDocument(item.id)) },
        },
        [icon('refresh', 'icon--sm'), el('span', { text: t('document.retry') })],
      ),
    );
  }
  actions.append(
    el(
      'button',
      {
        className: 'icon-button',
        attrs: {
          type: 'button',
          'aria-label': t('document.deleteNamed', { name }),
        },
        on: {
          click: async () => {
            const ok = await confirmAction(t('document.confirmDelete', { name }), {
              confirmLabel: t('common.delete'),
            });
            if (!ok) return;
            runDocumentAction(() => deleteDocument(item.id));
          },
        },
      },
      [icon('delete')],
    ),
  );
  return actions;
}

function documentRow(item) {
  const language = getLanguage();
  const name = item.original_filename;
  const sublineClass =
    item.status === 'failed'
      ? 'text-body-sm doc-subline doc-subline--error'
      : 'text-body-sm text-muted';
  return el('tr', {}, [
    el('td', {}, [
      el('div', { className: 'doc-name' }, [
        icon(fileTypeIcon(item.file_type)),
        el('div', { className: 'doc-name__text' }, [
          el('span', { className: 'data-table__name', text: name }),
          el('span', { className: sublineClass, text: statusSublabel(item) }),
        ]),
      ]),
    ]),
    el('td', { className: 'tabular-nums', text: lengthLabel(item) }),
    el('td', { className: 'tabular-nums', text: formatFileSize(item.size_bytes, language) }),
    el('td', {
      className: 'tabular-nums',
      text: formatDate(new Date(item.created_at), language),
    }),
    el('td', {}, [statusPill(item)]),
    el('td', {}, [documentActions(item)]),
  ]);
}

function documentCard(item) {
  const language = getLanguage();
  const name = item.original_filename;
  return el('article', { className: 'doc-card' }, [
    el('div', { className: 'doc-card__top' }, [
      el('div', { className: 'doc-name' }, [
        icon(fileTypeIcon(item.file_type)),
        el('span', { className: 'doc-card__title', text: name }),
      ]),
      statusPill(item),
    ]),
    el('div', { className: 'doc-card__meta text-body-sm text-muted tabular-nums' }, [
      el('span', {
        text: `${lengthLabel(item)} · ${formatFileSize(item.size_bytes, language)}`,
      }),
      el('span', {
        text:
          item.status === 'failed'
            ? failureReason(item)
            : formatDate(new Date(item.created_at), language),
      }),
    ]),
    el('div', { className: 'doc-card__actions' }, [documentActions(item)]),
  ]);
}

function renderDocuments() {
  renderStats();
  const empty = documents.length === 0;
  documentsEmpty.hidden = !empty;
  documentsMobile.hidden = empty;
  tableHost.hidden = empty;
  if (empty) {
    documentsMobile.replaceChildren();
    tableHost.replaceChildren();
    return;
  }
  documentsMobile.replaceChildren(...documents.map(documentCard));
  const header = el('thead', {}, [
    el(
      'tr',
      {},
      [
        'document.colDocument',
        'document.colLength',
        'document.colSize',
        'document.colUploaded',
        'document.colStatus',
        'document.colActions',
      ].map((key) => el('th', { text: t(key), attrs: { scope: 'col' } })),
    ),
  ]);
  tableHost.replaceChildren(
    el('table', { className: 'data-table' }, [header, el('tbody', {}, documents.map(documentRow))]),
  );
}

async function refreshDocuments() {
  clearTimeout(pollTimer);
  try {
    documents = (await listDocuments(subjectId)).items;
    setMessage(documentsError, '');
    renderDocuments();
    syncQueueWithDocuments();
  } catch (error) {
    setMessage(documentsError, errorMessage(error));
  }
  schedulePoll();
}

function schedulePoll() {
  clearTimeout(pollTimer);
  const busy =
    documents.some((item) => IN_PROGRESS.has(item.status)) ||
    queueItems.some((item) => item.phase === 'pending' || item.phase === 'processing');
  if (document.hidden || !busy) return;
  pollTimer = setTimeout(refreshDocuments, POLL_INTERVAL_MS);
}

async function runDocumentAction(action) {
  setMessage(documentsError, '');
  try {
    await action();
  } catch (error) {
    setMessage(documentsError, errorMessage(error));
  }
  await refreshDocuments();
}

// --- Subject edit / delete -----------------------------------------------------------------

function openEditDialog() {
  editName.value = subject.name;
  editDescription.value = subject.description ?? '';
  setMessage(editError, '');
  editDialog.showModal();
  editName.focus();
}

editButton.addEventListener('click', openEditDialog);
editCancel.addEventListener('click', () => editDialog.close());

editForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const name = editName.value.trim();
  if (!name) {
    setMessage(editError, t('subjects.nameRequired'));
    editName.focus();
    return;
  }
  setMessage(editError, '');
  try {
    subject = await updateSubject(subjectId, {
      name,
      description: editDescription.value,
    });
    renderSubject();
    editDialog.close();
  } catch (error) {
    setMessage(
      editError,
      error.code === 'CONFLICT' ? t('subjects.duplicateName') : errorMessage(error),
    );
  }
});

deleteSubjectButton.addEventListener('click', async () => {
  const ok = await confirmAction(t('subject.confirmDelete', { name: subject.name }), {
    confirmLabel: t('common.delete'),
  });
  if (!ok) return;
  deleteSubjectButton.disabled = true;
  try {
    await deleteSubject(subjectId);
    window.location.assign('/subjects.html');
  } catch (error) {
    setMessage(documentsError, errorMessage(error));
    deleteSubjectButton.disabled = false;
  }
});

// --- Dropzone ------------------------------------------------------------------------------

browseButton.addEventListener('click', () => fileInput.click());
document.getElementById('photo-study')?.addEventListener('click', () => {
  void openPhotoStudy({ subjectId, onDone: () => void refreshDocuments() });
});
emptyUploadCta.addEventListener('click', () => fileInput.click());
fileInput.addEventListener('change', () => enqueueFiles(fileInput.files));
document
  .getElementById('dismiss-upload-error')
  .addEventListener('click', () => showUploadError(''));

['dragenter', 'dragover'].forEach((type) => {
  dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    dropzone.classList.add('dropzone--active');
  });
});
['dragleave', 'drop'].forEach((type) => {
  dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    dropzone.classList.remove('dropzone--active');
  });
});
dropzone.addEventListener('drop', (event) => {
  enqueueFiles(event.dataTransfer?.files ?? []);
});

document.addEventListener('visibilitychange', () => {
  if (!document.hidden) refreshDocuments();
});

document.addEventListener('app:languagechange', () => {
  if (!subject) return;
  renderSubject();
  renderDocuments();
  renderQueue();
});

async function init() {
  const user = await requireAuth();
  mountAppShell({ activeNav: 'subjects', titleKey: 'subject.documentTitle', user });
  if (!subjectId) {
    showSubjectError(t('subject.notFound'));
    return;
  }
  try {
    subject = await getSubject(subjectId);
  } catch (error) {
    const missing = ['NOT_FOUND', 'VALIDATION_ERROR'].includes(error.code);
    showSubjectError(missing ? t('subject.notFound') : errorMessage(error));
    return;
  }
  renderSubject();
  contentEl.hidden = false;
  await refreshDocuments();
}

init();
