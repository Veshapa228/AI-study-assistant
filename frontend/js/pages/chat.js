import { requireAuth } from '../api/auth.js';
import {
  createConversation,
  deleteConversation,
  listConversations,
  listMessages,
  streamMessage,
  visualizeMessage,
} from '../api/chat.js';
import { mountAppShell } from '../components/app-shell.js';
import { diagramSlot } from '../components/diagram.js';
import { ATTACHMENT_MAX_BYTES, attachmentView, formatBytes } from '../components/message-parts.js';
import { t } from '../i18n/index.js';
import { el, icon } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { renderMarkdown } from '../utils/markdown.js';
import { confirmAction } from '../components/confirm-dialog.js';
import { getPreference } from '../preferences.js';

const newChatButton = document.getElementById('new-chat');
const listLoading = document.getElementById('chat-list-loading');
const listError = document.getElementById('chat-list-error');
const listEmpty = document.getElementById('chat-list-empty');
const listEl = document.getElementById('chat-list');
const panelTitle = document.getElementById('chat-panel-title');
const messagesEl = document.getElementById('chat-messages');
const chatError = document.getElementById('chat-error');
const form = document.getElementById('chat-form');
const input = document.getElementById('chat-input');
const sendButton = document.getElementById('chat-send');
const clearButton = document.getElementById('chat-clear');
const webSearchToggle = document.getElementById('chat-web-search');
if (webSearchToggle) webSearchToggle.checked = getPreference('webSearchDefault');
const followupsEl = document.getElementById('chat-followups');
const simplerButton = document.getElementById('chat-simpler');
const deeperButton = document.getElementById('chat-deeper');
const copyButton = document.getElementById('chat-copy');
const mobileTitle = document.getElementById('chat-mobile-title');
const welcomeEl = document.getElementById('chat-welcome');
const sidebarEl = document.getElementById('chat-sidebar');
const scrimEl = document.getElementById('chat-scrim');
const openListButton = document.getElementById('chat-open-list');
const closeListButton = document.getElementById('chat-close-list');
const mobileNewButton = document.getElementById('chat-mobile-new');
const backButton = document.getElementById('chat-back');
const attachButton = document.getElementById('chat-attach');
const fileInput = document.getElementById('chat-file');
const attachmentBar = document.getElementById('chat-attachment');
const phone = window.matchMedia('(max-width: 767px)');

/** @type {Array<{id: string, title: string, scope_type: string, updated_at: string}>} */
let conversations = [];
/** @type {string|null} */
let activeId = null;
let sending = false;
/** @type {string} */
let lastAssistantText = '';

/** The conversation's name, in the panel header and in the phone's top bar. */
function setTitle(text) {
  // A conversation's own name: no longer the page's fixed (translated) title.
  delete panelTitle.dataset.i18n;
  panelTitle.textContent = text;
  if (mobileTitle) {
    delete mobileTitle.dataset.i18n;
    mobileTitle.textContent = text;
  }
}

/** The greeting shows while the conversation has no messages yet. */
function updateWelcome() {
  if (welcomeEl) welcomeEl.hidden = messagesEl.childElementCount > 0;
}

// Phones: the conversation list is a drawer that slides in from the left.
function setListOpen(open) {
  if (!sidebarEl) return;
  sidebarEl.classList.toggle('is-open', open);
  if (scrimEl) scrimEl.hidden = !open;
  openListButton?.setAttribute('aria-expanded', String(open));
  if (open) closeListButton?.focus();
}

// Phones: an open conversation covers the whole screen until Back (the arrow or the phone's
// own back gesture, through a history entry) returns to the chat home.
let fullscreen = false;

function enterFullscreen() {
  if (fullscreen || !phone.matches) return;
  fullscreen = true;
  document.body.classList.add('chat-fullscreen');
  window.history.pushState({ chatOpen: true }, '', window.location.href);
}

function leaveFullscreen() {
  if (!fullscreen) return;
  fullscreen = false;
  document.body.classList.remove('chat-fullscreen');
  if (sending) return;
  activeId = null;
  clearMessages();
  lastAssistantText = '';
  setFollowupsVisible(false);
  showChatError('');
  panelTitle.dataset.i18n = 'chat.readyTitle';
  panelTitle.textContent = t('chat.readyTitle');
  if (mobileTitle) {
    mobileTitle.dataset.i18n = 'chat.title';
    mobileTitle.textContent = t('chat.title');
  }
  renderConversationList();
}

window.addEventListener('popstate', () => leaveFullscreen());

function showChatError(message) {
  chatError.textContent = message;
  chatError.hidden = !message;
}

function showListError(message) {
  listError.textContent = message;
  listError.hidden = !message;
}

// The picture or file waiting to be sent with the next question.
let pendingFile = null;
let pendingPreview = '';

function setPendingFile(file) {
  if (pendingPreview) URL.revokeObjectURL(pendingPreview);
  pendingPreview = '';
  if (file && file.size > ATTACHMENT_MAX_BYTES) {
    showChatError(t('error.reason.attachment_too_large'));
    file = null;
  }
  pendingFile = file;
  if (fileInput) fileInput.value = '';
  if (!attachmentBar) return;
  if (!file) {
    attachmentBar.replaceChildren();
    attachmentBar.hidden = true;
    return;
  }
  if (/^image\/(png|jpeg|gif|webp)$/.test(file.type)) pendingPreview = URL.createObjectURL(file);
  const remove = el(
    'button',
    {
      className: 'composer-extras__clear',
      attrs: { type: 'button', 'aria-label': t('chat.removeFile'), title: t('chat.removeFile') },
      on: { click: () => setPendingFile(null) },
    },
    [icon('close', 'icon--sm')],
  );
  attachmentBar.replaceChildren(
    el('div', { className: 'composer-extras__row' }, [
      pendingPreview
        ? el('img', {
            className: 'composer-extras__thumb',
            attrs: { src: pendingPreview, alt: '' },
          })
        : icon('description', 'icon--sm'),
      el('span', { className: 'composer-extras__text' }, [
        el('strong', { text: file.name }),
        el('span', { text: formatBytes(file.size) }),
      ]),
      remove,
    ]),
  );
  attachmentBar.hidden = false;
}

function setSending(value) {
  sending = value;
  sendButton.disabled = value;
  if (attachButton) attachButton.disabled = value;
  input.disabled = value;
  newChatButton.disabled = value;
  if (clearButton) clearButton.disabled = value;
  if (webSearchToggle) webSearchToggle.disabled = value;
  if (simplerButton) simplerButton.disabled = value;
  if (deeperButton) deeperButton.disabled = value;
  if (copyButton) copyButton.disabled = value;
}

function setFollowupsVisible(visible) {
  if (followupsEl) followupsEl.hidden = !visible;
}

function conversationItem(conversation) {
  const isActive = conversation.id === activeId;
  // Two sibling buttons in one pill: a button inside a button is invalid HTML.
  const select = el(
    'button',
    {
      className: 'chat-list__select',
      attrs: {
        type: 'button',
        'aria-current': isActive ? 'true' : 'false',
        title: conversation.title,
      },
      on: {
        click: () => {
          void selectConversation(conversation.id);
        },
      },
    },
    [el('span', { className: 'chat-list__item-title', text: conversation.title })],
  );
  const remove = el(
    'button',
    {
      className: 'chat-list__delete',
      attrs: {
        type: 'button',
        'aria-label': t('chat.delete'),
        title: t('chat.delete'),
      },
      on: {
        click: () => {
          void removeConversation(conversation.id);
        },
      },
    },
    [icon('close', 'icon--sm')],
  );
  return el('li', { className: `chat-list__item${isActive ? ' is-active' : ''}` }, [
    select,
    remove,
  ]);
}

function renderConversationList() {
  listEmpty.hidden = conversations.length > 0;
  listEl.hidden = conversations.length === 0;
  listEl.replaceChildren(...conversations.map(conversationItem));
}

function sourceList(sources) {
  if (!sources?.length) return null;
  const documentSources = sources.filter((source) => source.source_type !== 'web');
  const webSources = sources.filter((source) => source.source_type === 'web');
  /** @type {HTMLElement[]} */
  const children = [];
  if (documentSources.length) {
    children.push(el('li', { className: 'chat-sources__heading', text: t('chat.sources') }));
    for (const source of documentSources) {
      children.push(
        el('li', {
          className: 'chat-sources__item',
          text: `[${source.rank}] ${source.source_label}`,
        }),
      );
    }
  }
  if (webSources.length) {
    children.push(el('li', { className: 'chat-sources__heading', text: t('chat.webSources') }));
    for (const source of webSources) {
      children.push(
        el('li', { className: 'chat-sources__item' }, [
          el('span', { text: `[${source.rank}] ` }),
          source.url
            ? el('a', {
                text: source.source_label,
                attrs: { href: source.url, target: '_blank', rel: 'noopener noreferrer' },
              })
            : el('span', { text: source.source_label }),
        ]),
      );
    }
  }
  return el('ul', { className: 'chat-sources' }, children);
}

function fillMessageBody(body, role, content) {
  body.replaceChildren();
  if (role === 'assistant') {
    body.classList.add('md-content');
    body.append(renderMarkdown(content));
  } else {
    body.classList.remove('md-content');
    body.textContent = content;
  }
}

/**
 * Add the "Visualize" button (or the saved diagram) under an assistant answer.
 * @param {HTMLElement} bubble
 * @param {string} conversationId
 * @param {string} messageId
 * @param {object|null} [diagram]
 */
function addDiagramSlot(bubble, conversationId, messageId, diagram = null) {
  if (bubble.querySelector('.chat-diagram')) return;
  const slot = diagramSlot({
    diagram,
    load: async () => (await visualizeMessage(conversationId, messageId)).diagram,
    onError: (error) => showChatError(errorMessage(error)),
  });
  bubble.querySelector('.chat-message__body')?.after(slot);
}

function appendMessage({ role, content, sources = [], attachment = null }) {
  const body = el('div', { className: 'chat-message__body' });
  fillMessageBody(body, role, content);
  if (!content && role === 'user') body.hidden = true;
  const bubble = el(
    'article',
    {
      className: `chat-message chat-message--${role}`,
    },
    [
      el('p', { className: 'chat-message__role' }, [
        role === 'assistant'
          ? el('img', {
              className: 'chat-message__avatar',
              attrs: { src: '/assets/logo-mark.png', alt: '', width: '28', height: '28' },
            })
          : null,
        el('span', { text: t(`chat.role.${role}`) }),
      ]),
      attachment
        ? el('div', { className: 'chat-message__file' }, [attachmentView(attachment)])
        : null,
      body,
      sourceList(sources),
    ],
  );
  messagesEl.append(bubble);
  updateWelcome();
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return bubble;
}

function updateAssistantBubble(bubble, content, sources) {
  const body = bubble.querySelector('.chat-message__body');
  if (body) fillMessageBody(body, 'assistant', content);
  const existing = bubble.querySelector('.chat-sources');
  existing?.remove();
  const list = sourceList(sources);
  if (list) bubble.append(list);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

async function loadConversations() {
  showListError('');
  try {
    const data = await listConversations();
    conversations = data.items;
    renderConversationList();
  } catch (error) {
    showListError(errorMessage(error));
  } finally {
    listLoading.hidden = true;
  }
}

function clearMessages() {
  messagesEl.replaceChildren();
  updateWelcome();
}

async function selectConversation(conversationId) {
  if (sending) return;
  setListOpen(false);
  enterFullscreen();
  activeId = conversationId;
  renderConversationList();
  showChatError('');
  clearMessages();
  const conversation = conversations.find((item) => item.id === conversationId);
  setTitle(conversation?.title ?? t('chat.readyTitle'));

  try {
    const data = await listMessages(conversationId);
    for (const message of data.items) {
      const bubble = appendMessage({
        role: message.role,
        content: message.content,
        sources: message.sources ?? [],
        attachment: message.attachment ?? null,
      });
      if (message.role === 'assistant') {
        addDiagramSlot(bubble, conversationId, message.id, message.diagram);
      }
    }
  } catch (error) {
    showChatError(errorMessage(error));
  }
}

async function startNewChat() {
  if (sending) return;
  showChatError('');
  try {
    const conversation = await createConversation({ scope_type: 'all' });
    conversations = [conversation, ...conversations.filter((item) => item.id !== conversation.id)];
    renderConversationList();
    activeId = conversation.id;
    clearMessages();
    setTitle(conversation.title);
    enterFullscreen();
    input.focus();
    renderConversationList();
  } catch (error) {
    showChatError(errorMessage(error));
  }
}

async function removeConversation(conversationId) {
  if (sending) return;
  if (!(await confirmAction(t('chat.deleteConfirm'), { confirmLabel: t('common.delete') }))) return;
  try {
    await deleteConversation(conversationId);
    conversations = conversations.filter((item) => item.id !== conversationId);
    if (activeId === conversationId) {
      activeId = null;
      clearMessages();
      setTitle(t('chat.readyTitle'));
    }
    renderConversationList();
  } catch (error) {
    showChatError(errorMessage(error));
  }
}

async function ensureConversation() {
  if (activeId) return activeId;
  const conversation = await createConversation({ scope_type: 'all' });
  conversations = [conversation, ...conversations];
  activeId = conversation.id;
  renderConversationList();
  setTitle(conversation.title);
  return activeId;
}

async function handleSubmit(event) {
  event.preventDefault();
  if (sending) return;
  const content = input.value.trim();
  const file = pendingFile;
  if (!content && !file) {
    showChatError(t('chat.emptyMessage'));
    return;
  }
  showChatError('');
  setSending(true);
  enterFullscreen();

  let conversationId;
  try {
    conversationId = await ensureConversation();
  } catch (error) {
    setSending(false);
    showChatError(errorMessage(error));
    return;
  }

  setFollowupsVisible(false);
  // While sending, a picture is shown from the browser's copy; files as a chip.
  const localAttachment = file
    ? {
        name: file.name,
        size: file.size,
        is_image: Boolean(pendingPreview),
        url: pendingPreview || '#',
      }
    : null;
  if (file) {
    // Keep the preview address alive for the bubble; the next file gets a new one.
    pendingPreview = '';
    setPendingFile(null);
  }
  appendMessage({ role: 'user', content, attachment: localAttachment });
  input.value = '';
  fitInput();
  const assistantBubble = appendMessage({ role: 'assistant', content: '' });
  let answer = '';
  /** @type {import('../api/chat.js').ChatSource[]} */
  let sources = [];

  const useWebSearch = Boolean(webSearchToggle?.checked);

  try {
    await streamMessage(conversationId, content, {
      webSearch: useWebSearch,
      file,
      onToken(text) {
        answer += text;
        updateAssistantBubble(assistantBubble, answer, sources);
      },
      onSources(items) {
        sources = items;
        updateAssistantBubble(assistantBubble, answer, sources);
      },
      onDone(payload) {
        if (payload?.truncated && typeof payload.content === 'string') {
          answer = payload.content;
          updateAssistantBubble(assistantBubble, answer, []);
          showChatError(t('chat.truncated'));
        } else if (typeof payload?.content === 'string' && payload.content && !answer) {
          answer = payload.content;
          updateAssistantBubble(assistantBubble, answer, sources);
        }
        lastAssistantText = answer;
        setFollowupsVisible(Boolean(answer));
        if (payload?.message_id && !payload.truncated) {
          addDiagramSlot(assistantBubble, conversationId, payload.message_id);
        }
        void loadConversations().then(() => {
          const current = conversations.find((item) => item.id === conversationId);
          if (current) setTitle(current.title);
          renderConversationList();
        });
      },
      onError(error) {
        showChatError(error.message || t('error.generic'));
        if (!answer) {
          updateAssistantBubble(assistantBubble, t('chat.failedAnswer'), []);
        }
        setFollowupsVisible(false);
      },
    });
  } catch (error) {
    showChatError(errorMessage(error));
    if (!answer) {
      updateAssistantBubble(assistantBubble, t('chat.failedAnswer'), []);
    }
    setFollowupsVisible(false);
  } finally {
    setSending(false);
    input.focus();
  }
}

async function sendPreset(prompt) {
  if (sending) return;
  input.value = prompt;
  form.requestSubmit();
}

openListButton?.addEventListener('click', () => setListOpen(true));
closeListButton?.addEventListener('click', () => {
  setListOpen(false);
  openListButton?.focus();
});
scrimEl?.addEventListener('click', () => setListOpen(false));
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && sidebarEl?.classList.contains('is-open')) {
    setListOpen(false);
    openListButton?.focus();
  }
});
mobileNewButton?.addEventListener('click', () => newChatButton.click());
attachButton?.addEventListener('click', () => fileInput?.click());
fileInput?.addEventListener('change', () => setPendingFile(fileInput.files?.[0] ?? null));
// Pasting a screenshot attaches it.
input.addEventListener('paste', (event) => {
  const pasted = event.clipboardData?.files?.[0];
  if (!pasted || sending) return;
  event.preventDefault();
  setPendingFile(pasted);
});
backButton?.addEventListener('click', () => {
  if (fullscreen) window.history.back();
});
newChatButton.addEventListener('click', () => {
  setListOpen(false);
  setFollowupsVisible(false);
  lastAssistantText = '';
  void startNewChat();
});
clearButton?.addEventListener('click', () => {
  if (sending) return;
  clearMessages();
  lastAssistantText = '';
  setFollowupsVisible(false);
  showChatError('');
  input.focus();
});
simplerButton?.addEventListener('click', () => {
  void sendPreset(t('chat.explainSimpler'));
});
deeperButton?.addEventListener('click', () => {
  void sendPreset(t('chat.goDeeper'));
});
copyButton?.addEventListener('click', async () => {
  if (!lastAssistantText) return;
  try {
    await navigator.clipboard.writeText(lastAssistantText);
    copyButton.textContent = t('chat.copied');
    window.setTimeout(() => {
      copyButton.textContent = t('chat.copyAnswer');
    }, 1500);
  } catch {
    showChatError(t('error.generic'));
  }
});
// Messages are drawn from code (labels, Visualize, sources), so redraw them in the new language.
document.addEventListener('app:languagechange', () => {
  if (activeId && !sending) void selectConversation(activeId);
});
form.addEventListener('submit', (event) => {
  void handleSubmit(event);
});
// The box grows with the question up to a few lines, then scrolls (style set from JS: CSP).
const INPUT_MAX_HEIGHT = 160;
function fitInput() {
  input.style.height = 'auto';
  input.style.height = `${Math.min(input.scrollHeight + 2, INPUT_MAX_HEIGHT)}px`;
}
input.addEventListener('input', fitInput);
input.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

const user = await requireAuth();
mountAppShell({ activeNav: 'chat', titleKey: 'chat.documentTitle', user });
await loadConversations();
// Desktop opens the latest conversation; phones start on the chat home (greeting and list).
if (conversations.length > 0 && !phone.matches) {
  await selectConversation(conversations[0].id);
} else if (!phone.matches) {
  input.focus();
}
