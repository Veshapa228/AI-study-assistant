// Live quiz competitions: create a room (AI questions from a topic or your documents, or one
// of your quizzes), invite friends, then everyone answers the same question at the same time.
// The server owns the clock; this page polls the room and counts down locally between polls.

import { requireAuth } from '../api/auth.js';
import {
  answerCompetition,
  cancelCompetition,
  createCompetition,
  findCompetitionByCode,
  getCompetition,
  inviteToCompetition,
  joinCompetition,
  leaveCompetition,
  listCompetitions,
  rematchCompetition,
  removeCompetitionQuestion,
  startCompetition,
} from '../api/competitions.js';
import { listDocuments, listSubjects } from '../api/documents.js';
import { listFriends } from '../api/social.js';
import { listQuizzes } from '../api/study.js';
import { mountAppShell } from '../components/app-shell.js';
import { avatar, avatarLink, profileName } from '../components/avatar.js';
import { getLanguage, LANGUAGES, t } from '../i18n/index.js';
import { renderMathText } from '../utils/math.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { confirmAction } from '../components/confirm-dialog.js';

const POLL_MS = { lobby: 2000, countdown: 500, question: 1000, reveal: 1000 };
const COUNT_CHOICES = [3, 5, 8, 10, 15];
const SECONDS_CHOICES = [10, 20, 30];
const OPTION_KEYS = ['A', 'B', 'C', 'D', 'E', 'F'];

const root = document.getElementById('compete-root');
const errorEl = document.getElementById('compete-error');
const pageHeader = document.querySelector('.page-header');

let me = null;
let roomId = null;
let state = null;
let stateKey = '';
let deadline = 0; // performance.now() when the current phase ends
let pollTimer = 0;
let tickTimer = 0;
let friends = null; // loaded on demand for inviting
let pendingAnswer = null; // { position, answer } while the answer request is in flight

const form = {
  source: 'topic',
  topic: '',
  subjectId: '',
  documentId: '',
  quizId: '',
  count: 8,
  seconds: 20,
  language: null, // null: the interface language
};
let homeData = { items: [], subjects: [], quizzes: [], documents: [] };

function showError(message) {
  errorEl.textContent = message || '';
  errorEl.hidden = !message;
}

function button(label, { variant = 'secondary', size = '', iconName = '', onClick, attrs = {} }) {
  return el(
    'button',
    {
      className: `button button--${variant}${size ? ` button--${size}` : ''}`,
      attrs: { type: 'button', ...attrs },
      on: onClick ? { click: onClick } : {},
    },
    [iconName ? icon(iconName, 'icon--sm') : null, el('span', { text: label })],
  );
}

async function run(buttonEl, action) {
  showError('');
  if (buttonEl) setBusy(buttonEl, true);
  try {
    await action();
  } catch (error) {
    showError(errorMessage(error));
  } finally {
    if (buttonEl?.isConnected) setBusy(buttonEl, false);
  }
}

function go(url, { replace = false } = {}) {
  if (replace) history.replaceState(null, '', url);
  else history.pushState(null, '', url);
  void route();
}

function inviteLink(code) {
  return `${window.location.origin}/competitions.html?code=${encodeURIComponent(code)}`;
}

// --- home: create, join, list --------------------------------------------------------------

async function loadHome() {
  const [list, subjects, quizzes] = await Promise.all([
    listCompetitions(),
    listSubjects().catch(() => ({ items: [] })),
    listQuizzes().catch(() => ({ items: [] })),
  ]);
  homeData = {
    items: list.items,
    subjects: subjects.items ?? subjects,
    quizzes: quizzes.items ?? quizzes,
    documents: [],
  };
  if (!form.subjectId && homeData.subjects.length) form.subjectId = homeData.subjects[0].id;
  if (!form.quizId && homeData.quizzes.length) form.quizId = homeData.quizzes[0].id;
  if (form.subjectId) await loadDocuments();
}

async function loadDocuments() {
  try {
    const docs = await listDocuments(form.subjectId);
    homeData.documents = (docs.items ?? docs).filter((d) => d.status === 'ready');
  } catch {
    homeData.documents = [];
  }
}

function select(id, options, value, onChange) {
  const node = el(
    'select',
    { attrs: { id }, on: { change: (event) => onChange(event.target.value) } },
    options.map(([optionValue, label]) =>
      el('option', { attrs: { value: String(optionValue) }, text: label }),
    ),
  );
  node.value = String(value);
  return node;
}

function field(id, label, control, hint = '') {
  return el('div', { className: 'form-field' }, [
    el('label', { attrs: { for: id }, text: label }),
    control,
    hint ? el('p', { className: 'form-hint', text: hint }) : null,
  ]);
}

function sourceFields() {
  if (form.source === 'topic') {
    const input = el('input', {
      attrs: {
        id: 'compete-topic',
        type: 'text',
        maxlength: '200',
        autocomplete: 'off',
        placeholder: t('compete.topicPlaceholder'),
      },
      on: { input: (event) => (form.topic = event.target.value) },
    });
    input.value = form.topic;
    return [field('compete-topic', t('compete.topicLabel'), input, t('compete.topicHint'))];
  }
  if (form.source === 'documents') {
    if (!homeData.subjects.length) {
      return [el('p', { className: 'text-body-sm text-muted', text: t('compete.noSubjects') })];
    }
    const subject = select(
      'compete-subject',
      homeData.subjects.map((s) => [s.id, s.name]),
      form.subjectId,
      async (value) => {
        form.subjectId = value;
        form.documentId = '';
        await loadDocuments();
        renderHome();
      },
    );
    const documentSelect = select(
      'compete-document',
      [
        ['', t('compete.allDocuments')],
        ...homeData.documents.map((d) => [d.id, d.original_filename]),
      ],
      form.documentId,
      (value) => (form.documentId = value),
    );
    return [
      field('compete-subject', t('compete.subjectLabel'), subject),
      field('compete-document', t('compete.documentLabel'), documentSelect),
    ];
  }
  if (!homeData.quizzes.length) {
    return [el('p', { className: 'text-body-sm text-muted', text: t('compete.noQuizzes') })];
  }
  const quiz = select(
    'compete-quiz',
    homeData.quizzes.map((q) => [q.id, `${q.title} (${q.question_count})`]),
    form.quizId,
    (value) => (form.quizId = value),
  );
  return [field('compete-quiz', t('compete.quizLabel'), quiz)];
}

/** Language the AI writes new questions in; a saved quiz keeps its own language. */
function languageField() {
  if (form.source === 'quiz') return null;
  return field(
    'compete-language',
    t('generate.language'),
    select(
      'compete-language',
      LANGUAGES.map(({ code, name }) => [code, name]),
      form.language ?? getLanguage(),
      (value) => (form.language = value),
    ),
  );
}

function createCard() {
  const sources = [
    ['topic', 'compete.sourceTopic', 'auto_awesome'],
    ['documents', 'compete.sourceDocuments', 'description'],
    ['quiz', 'compete.sourceQuiz', 'quiz'],
  ];
  const picker = el(
    'div',
    {
      className: 'source-picker',
      attrs: { role: 'group', 'aria-label': t('compete.sourceLabel') },
    },
    sources.map(([value, key, iconName]) =>
      el(
        'button',
        {
          className: `source-picker__option${form.source === value ? ' is-selected' : ''}`,
          attrs: { type: 'button', 'aria-pressed': String(form.source === value) },
          on: {
            click: () => {
              form.source = value;
              renderHome();
            },
          },
        },
        [
          el('span', { className: 'source-picker__icon' }, [icon(iconName)]),
          el('span', { className: 'source-picker__label', text: t(key) }),
        ],
      ),
    ),
  );
  const status = el('p', { className: 'form-hint', attrs: { 'aria-live': 'polite' } });
  const submit = el('button', { className: 'button button--primary', attrs: { type: 'submit' } }, [
    icon('emoji_events', 'icon--sm'),
    el('span', { text: t('compete.create') }),
  ]);
  const formEl = el(
    'form',
    {
      className: 'compete-form',
      attrs: { novalidate: '' },
      on: {
        submit: (event) => {
          event.preventDefault();
          const body = {
            source: form.source,
            question_count: form.count,
            question_seconds: form.seconds,
          };
          if (form.source !== 'quiz') body.language = form.language ?? getLanguage();
          if (form.source === 'topic') body.topic = form.topic.trim();
          if (form.source === 'documents') {
            body.subject_id = form.subjectId || null;
            body.document_id = form.documentId || null;
          }
          if (form.source === 'quiz') body.quiz_id = form.quizId || null;
          if (form.source !== 'quiz') status.textContent = t('compete.generating');
          void run(submit, async () => {
            try {
              const created = await createCompetition(body);
              go(`/competitions.html?room=${encodeURIComponent(created.id)}`);
            } finally {
              status.textContent = '';
            }
          });
        },
      },
    },
    [
      picker,
      ...sourceFields(),
      languageField(),
      el('div', { className: 'compete-form__row' }, [
        field(
          'compete-count',
          t('compete.countLabel'),
          select(
            'compete-count',
            COUNT_CHOICES.map((n) => [n, String(n)]),
            form.count,
            (value) => (form.count = Number(value)),
          ),
        ),
        field(
          'compete-seconds',
          t('compete.secondsLabel'),
          select(
            'compete-seconds',
            SECONDS_CHOICES.map((n) => [n, t('compete.secondsOption', { count: n })]),
            form.seconds,
            (value) => (form.seconds = Number(value)),
          ),
        ),
      ]),
      el('div', { className: 'form-actions' }, [submit]),
      status,
    ],
  );
  return el('section', { className: 'card', attrs: { 'aria-labelledby': 'create-heading' } }, [
    el('h2', { attrs: { id: 'create-heading' }, text: t('compete.createTitle') }),
    el('p', { className: 'text-body-sm text-muted', text: t('compete.createHint') }),
    formEl,
  ]);
}

function joinCard() {
  const input = el('input', {
    attrs: {
      id: 'compete-code',
      type: 'text',
      maxlength: '12',
      autocomplete: 'off',
      autocapitalize: 'characters',
      spellcheck: 'false',
      placeholder: 'ABC123',
      'aria-label': t('compete.codeLabel'),
    },
  });
  const submit = el('button', {
    className: 'button button--primary button--sm',
    attrs: { type: 'submit' },
    text: t('compete.join'),
  });
  return el('section', { className: 'card', attrs: { 'aria-labelledby': 'join-heading' } }, [
    el('h2', { attrs: { id: 'join-heading' }, text: t('compete.joinTitle') }),
    el(
      'form',
      {
        attrs: { novalidate: '' },
        on: {
          submit: (event) => {
            event.preventDefault();
            const code = input.value.trim();
            if (!code) return;
            void run(submit, async () => {
              const found = await findCompetitionByCode(code);
              go(`/competitions.html?room=${encodeURIComponent(found.id)}`);
            });
          },
        },
      },
      [el('div', { className: 'input-row' }, [input, submit])],
    ),
  ]);
}

function statusPill(item) {
  if (item.my_status === 'invited' && item.status === 'lobby') {
    return el('span', { className: 'compete-tag compete-tag--invited' }, [
      el('span', { className: 'compete-tag__dot' }),
      el('span', { text: t('compete.statusInvited') }),
    ]);
  }
  const key = {
    lobby: 'compete.statusLobby',
    running: 'compete.statusLive',
    finished: 'compete.statusFinished',
  }[item.status];
  return el('span', { className: `compete-tag compete-tag--${item.status}` }, [
    el('span', { className: 'compete-tag__dot' }),
    el('span', { text: t(key) }),
  ]);
}

function listCard() {
  const items = homeData.items;
  const list = items.length
    ? el(
        'ul',
        { className: 'compete-history' },
        items.map((item) => {
          const href = `/competitions.html?room=${encodeURIComponent(item.id)}`;
          const finished = item.status === 'finished';
          return el('li', {}, [
            el(
              'a',
              {
                className: `compete-history__item compete-history__item--${item.status}`,
                attrs: { href },
                on: {
                  click: (event) => {
                    event.preventDefault();
                    go(href);
                  },
                },
              },
              [
                el('span', { className: 'compete-history__icon' }, [icon('emoji_events')]),
                el('span', { className: 'compete-history__body' }, [
                  el('span', { className: 'compete-history__title', text: item.title }),
                  el('span', { className: 'compete-history__meta' }, [
                    statusPill(item),
                    el('span', {
                      text: t('compete.listMetaShort', {
                        host: item.is_host ? t('compete.you') : item.host.display_name,
                        players: item.player_count,
                        questions: item.question_count,
                      }),
                    }),
                  ]),
                ]),
                el('span', { className: 'compete-history__go' }, [
                  el('span', {
                    className: 'compete-history__go-label',
                    text: t(finished ? 'compete.results' : 'compete.open'),
                  }),
                  icon('chevron_right', 'icon--sm'),
                ]),
              ],
            ),
          ]);
        }),
      )
    : el('p', { className: 'people-list__empty', text: t('compete.noCompetitions') });
  return el('section', { className: 'card', attrs: { 'aria-labelledby': 'list-heading' } }, [
    el('h2', { attrs: { id: 'list-heading' }, text: t('compete.yourCompetitions') }),
    list,
  ]);
}

function renderHome() {
  pageHeader.hidden = false;
  const focused = document.activeElement?.id;
  root.replaceChildren(
    el('div', { className: 'friends-layout' }, [
      el('div', { className: 'friends-layout__column' }, [createCard()]),
      el('div', { className: 'friends-layout__column' }, [joinCard(), listCard()]),
    ]),
  );
  if (focused) document.getElementById(focused)?.focus();
}

// --- room ------------------------------------------------------------------------------------

function keyOf(s) {
  return JSON.stringify({ ...s, phase_remaining_ms: 0 });
}

async function refreshRoom() {
  window.clearTimeout(pollTimer);
  if (!roomId) return;
  const id = roomId;
  try {
    const next = await getCompetition(id);
    if (id !== roomId) return;
    state = next;
    deadline = performance.now() + next.phase_remaining_ms;
    const key = keyOf(next);
    if (key !== stateKey) {
      stateKey = key;
      renderRoom();
    }
    updateClock();
  } catch (error) {
    if (id !== roomId) return;
    showError(errorMessage(error));
  }
  schedulePoll();
}

function schedulePoll() {
  window.clearTimeout(pollTimer);
  if (!state || document.hidden) return;
  const delay = POLL_MS[state.phase];
  if (!delay) return; // finished or cancelled: nothing more will change
  const untilPhaseEnds = Math.max(150, deadline - performance.now() + 120);
  pollTimer = window.setTimeout(refreshRoom, Math.min(delay, untilPhaseEnds));
}

function secondsLeft() {
  return Math.max(0, Math.ceil((deadline - performance.now()) / 1000));
}

function updateClock() {
  if (!state) return;
  const ms = Math.max(0, deadline - performance.now());
  for (const node of root.querySelectorAll('[data-clock]'))
    node.textContent = String(secondsLeft());
  const bar = root.querySelector('.compete-timer__bar');
  if (bar && state.phase === 'question') {
    const total = state.question_seconds * 1000;
    bar.style.transform = `scaleX(${Math.min(1, ms / total)})`;
    bar.classList.toggle('is-low', ms < 5000);
  }
}

function startTicking() {
  window.clearInterval(tickTimer);
  tickTimer = window.setInterval(updateClock, 200);
}

function roomHeader() {
  return el('div', { className: 'compete-room__header' }, [
    el(
      'a',
      {
        className: 'button button--text button--sm',
        attrs: { href: '/competitions.html' },
        on: {
          click: (event) => {
            event.preventDefault();
            go('/competitions.html');
          },
        },
      },
      [icon('arrow_back', 'icon--sm'), el('span', { text: t('compete.back') })],
    ),
    el('div', { className: 'compete-room__titles' }, [
      el('h1', { className: 'compete-room__title', text: state.title }),
      el('p', {
        className: 'text-body-sm text-muted',
        text: t('compete.roomMeta', {
          host: state.host.display_name,
          questions: state.question_count,
          seconds: state.question_seconds,
        }),
      }),
    ]),
  ]);
}

function isChampion(player) {
  return (state.champion_ids || []).includes(player.user.id);
}

/** The player's avatar; a winner gets the GiLu bird perched on it. */
function playerAvatar(player, extraClass = '') {
  const champion = isChampion(player);
  return el('span', { className: `compete-avatar${champion ? ' is-champion' : ''}` }, [
    avatarLink(player.user, extraClass),
    champion
      ? el('img', {
          className: 'compete-avatar__bird',
          attrs: { src: '/assets/logo-mark.png', alt: '', width: '28', height: '28' },
        })
      : null,
  ]);
}

function playerRow(player, { showScore = false, rank = null } = {}) {
  const isMe = player.user.id === me.id;
  const badges = [];
  if (player.user.id === state.host.id && !showScore) {
    badges.push(el('span', { className: 'status-pill', text: t('compete.host') }));
  }
  if (player.status === 'invited') {
    badges.push(el('span', { className: 'status-pill', text: t('compete.invitedBadge') }));
  }
  if (player.status === 'left') {
    badges.push(el('span', { className: 'status-pill', text: t('compete.leftBadge') }));
  }
  if (state.phase === 'question' && player.answered) {
    badges.push(el('span', { className: 'compete-answered', text: t('compete.answeredBadge') }));
  }
  if (state.phase === 'reveal' && (player.last_points ?? null) !== null) {
    badges.push(
      el('span', {
        className: `compete-delta${player.last_points > 0 ? ' is-positive' : ''}`,
        text: `+${player.last_points}`,
      }),
    );
  }
  if (isChampion(player)) {
    badges.unshift(
      el('span', { className: 'compete-champion-tag', text: t('compete.championBadge') }),
    );
  }
  return el(
    'li',
    {
      className: `person compete-player${isMe ? ' is-me' : ''}${isChampion(player) ? ' is-champion' : ''}`,
    },
    [
      (rank ?? null) !== null
        ? el('span', { className: 'compete-rank', text: String(rank) })
        : null,
      playerAvatar(player),
      el('span', { className: 'person__names' }, [
        isMe
          ? el('span', {
              className: 'person__name',
              text: t('compete.youName', { name: player.user.display_name }),
            })
          : profileName(player.user, 'person__name'),
        showScore
          ? el('span', {
              className: 'person__username',
              text: t('compete.correctCount', { count: player.correct_count }),
            })
          : null,
      ]),
      el('span', { className: 'person__actions' }, [
        ...badges,
        showScore ? el('strong', { className: 'compete-score', text: String(player.score) }) : null,
      ]),
    ],
  );
}

function leaderboard({ limit = 0 } = {}) {
  const players = state.players.filter((p) => p.status !== 'invited');
  const shown = limit ? players.slice(0, limit) : players;
  return el(
    'ol',
    { className: 'people-list compete-board' },
    shown.map((p, index) => playerRow(p, { showScore: true, rank: index + 1 })),
  );
}

async function ensureFriends() {
  if (friends) return friends;
  const data = await listFriends();
  friends = data.friends.map((entry) => entry.user);
  return friends;
}

function invitePanel() {
  const panel = el('section', { className: 'card' }, [
    el('h2', { text: t('compete.inviteTitle') }),
  ]);
  const linkInput = el('input', {
    attrs: { type: 'text', readonly: '', 'aria-label': t('compete.inviteLink') },
  });
  linkInput.value = inviteLink(state.join_code);
  const copy = button(t('compete.copy'), {
    variant: 'primary',
    size: 'sm',
    iconName: 'content_copy',
    onClick: async () => {
      try {
        await navigator.clipboard.writeText(linkInput.value);
        copy.querySelector('span').textContent = t('compete.copied');
      } catch {
        linkInput.select();
      }
    },
  });
  panel.append(
    el('p', { className: 'compete-code' }, [
      el('span', { className: 'text-body-sm text-muted', text: t('compete.codeIs') }),
      el('strong', { text: state.join_code }),
    ]),
    el('div', { className: 'input-row' }, [linkInput, copy]),
  );
  const list = el('ul', { className: 'people-list' }, [
    el('li', { className: 'people-list__empty', text: t('compete.loadingFriends') }),
  ]);
  panel.append(
    el('h3', { className: 'compete-subheading', text: t('compete.inviteFriends') }),
    list,
  );
  ensureFriends()
    .then((all) => {
      const inRoom = new Map(state.players.map((p) => [p.user.id, p.status]));
      if (!all.length) {
        list.replaceChildren(
          el('li', { className: 'people-list__empty', text: t('compete.noFriends') }),
        );
        return;
      }
      list.replaceChildren(
        ...all.map((user) => {
          const status = inRoom.get(user.id);
          const action =
            status === 'joined'
              ? el('span', { className: 'status-pill', text: t('compete.joinedBadge') })
              : status === 'invited'
                ? el('span', { className: 'status-pill', text: t('compete.invitedBadge') })
                : button(t('compete.invite'), {
                    variant: 'secondary',
                    size: 'sm',
                    iconName: 'person_add',
                    onClick: (event) =>
                      run(event.currentTarget, async () => {
                        await inviteToCompetition(state.id, [user.id]);
                        await refreshRoom();
                      }),
                  });
          return el('li', { className: 'person' }, [
            avatar(user),
            el('span', { className: 'person__names' }, [
              el('span', { className: 'person__name', text: user.display_name }),
              user.username
                ? el('span', { className: 'person__username', text: `@${user.username}` })
                : null,
            ]),
            el('span', { className: 'person__actions' }, [action]),
          ]);
        }),
      );
    })
    .catch((error) => showError(errorMessage(error)));
  return panel;
}

function questionPreview() {
  const items = state.questions.map((q) =>
    el('li', { className: 'compete-preview__item' }, [
      el('div', { className: 'compete-preview__top' }, [
        el(
          'p',
          {
            className: 'compete-preview__question',
          },
          [renderMathText(`${q.position + 1}. ${q.question_text}`)],
        ),
        state.questions.length > 1
          ? el(
              'button',
              {
                className: 'bubble__action',
                attrs: {
                  type: 'button',
                  'aria-label': t('compete.removeQuestion'),
                  title: t('compete.removeQuestion'),
                },
                on: {
                  click: (event) =>
                    run(event.currentTarget, async () => {
                      await removeCompetitionQuestion(state.id, q.position);
                      await refreshRoom();
                    }),
                },
              },
              [icon('delete', 'icon--sm')],
            )
          : null,
      ]),
      el(
        'ul',
        { className: 'compete-preview__options' },
        q.options.map((option) =>
          el(
            'li',
            {
              className: option === q.correct_answer ? 'is-correct' : '',
            },
            [renderMathText(option)],
          ),
        ),
      ),
    ]),
  );
  return el('details', { className: 'card compete-preview' }, [
    el('summary', { text: t('compete.previewTitle', { count: state.questions.length }) }),
    el('p', { className: 'text-body-sm text-muted', text: t('compete.previewHint') }),
    el('ol', { className: 'compete-preview__list' }, items),
  ]);
}

function lobbyView() {
  const joined = state.players.filter((p) => p.status === 'joined');
  const players = el('section', { className: 'card' }, [
    el('h2', {}, [
      el('span', { text: t('compete.playersTitle') }),
      el('span', { className: 'count-pill', text: String(joined.length) }),
    ]),
    el(
      'ul',
      { className: 'people-list' },
      state.players.map((p) => playerRow(p)),
    ),
  ]);
  const actions = el('div', { className: 'compete-lobby__actions' });
  if (state.is_host) {
    const start = button(t('compete.start'), {
      variant: 'primary',
      iconName: 'emoji_events',
      attrs: joined.length < 2 ? { disabled: '' } : {},
      onClick: (event) =>
        run(event.currentTarget, async () => {
          await startCompetition(state.id);
          await refreshRoom();
        }),
    });
    actions.append(
      start,
      button(t('compete.cancelRoom'), {
        onClick: async (event) => {
          const target = event.currentTarget; // gone once the dialog has been awaited
          const ok = await confirmAction(t('compete.cancelConfirm'), {
            confirmLabel: t('compete.cancelRoom'),
          });
          if (!ok) return;
          void run(target, async () => {
            await cancelCompetition(state.id);
            await refreshRoom();
          });
        },
      }),
    );
    if (joined.length < 2) {
      actions.append(el('p', { className: 'form-hint', text: t('compete.needPlayers') }));
    }
  } else if (state.my_status === 'joined') {
    actions.append(
      el('p', { className: 'compete-waiting' }, [
        el('span', { className: 'compete-pulse', attrs: { 'aria-hidden': 'true' } }),
        el('span', { text: t('compete.waitingForHost', { host: state.host.display_name }) }),
      ]),
      button(t('compete.leave'), {
        onClick: (event) =>
          run(event.currentTarget, async () => {
            await leaveCompetition(state.id);
            await refreshRoom();
          }),
      }),
    );
  } else {
    actions.append(
      button(t('compete.joinRoom'), {
        variant: 'primary',
        iconName: 'group',
        onClick: (event) =>
          run(event.currentTarget, async () => {
            await joinCompetition(state.id);
            await refreshRoom();
          }),
      }),
    );
  }
  const main = el('div', { className: 'friends-layout__column' }, [
    el('section', { className: 'card compete-hero' }, [
      el('span', { className: 'compete-hero__icon' }, [icon('emoji_events')]),
      el('h2', { text: t('compete.lobbyTitle') }),
      el('p', { className: 'text-body-sm text-muted', text: t('compete.lobbyHint') }),
      actions,
    ]),
    players,
  ]);
  const side = el('div', { className: 'friends-layout__column' });
  if (state.is_host) side.append(invitePanel(), questionPreview());
  else side.append(howToPlayCard());
  return el('div', { className: 'friends-layout compete-lobby' }, [main, side]);
}

function howToPlayCard() {
  const tips = [
    ['quiz', t('compete.howQuestions', { count: state.question_count })],
    ['timer', t('compete.howTime', { seconds: state.question_seconds })],
    ['auto_awesome', t('compete.howPoints')],
    ['emoji_events', t('compete.howWinner')],
  ];
  return el('section', { className: 'card compete-how' }, [
    el('h2', { text: t('compete.howTitle') }),
    el(
      'ul',
      { className: 'compete-how__list' },
      tips.map(([name, text]) =>
        el('li', { className: 'compete-how__item' }, [
          el('span', { className: 'compete-how__icon' }, [icon(name, 'icon--sm')]),
          el('span', { text }),
        ]),
      ),
    ),
  ]);
}

function countdownView() {
  return el('section', { className: 'card compete-stage compete-countdown' }, [
    el('p', { className: 'text-body-sm text-muted', text: t('compete.getReady') }),
    el('p', {
      className: 'compete-countdown__number',
      attrs: { 'data-clock': '', 'aria-live': 'polite' },
    }),
    el('p', { text: t('compete.questionsAhead', { count: state.question_count }) }),
  ]);
}

function answerOptions() {
  const q = state.question;
  const reveal = state.phase === 'reveal';
  const playing = state.my_status === 'joined';
  const chosen =
    state.my_answer ?? (pendingAnswer?.position === q.position ? pendingAnswer.answer : null);
  return el(
    'div',
    { className: 'compete-options' },
    q.options.map((option, index) => {
      const classes = ['compete-option'];
      if (chosen === option) classes.push('is-chosen');
      if (reveal && option === state.correct_answer) classes.push('is-correct');
      if (reveal && chosen === option && option !== state.correct_answer) classes.push('is-wrong');
      return el(
        'button',
        {
          className: classes.join(' '),
          attrs: {
            type: 'button',
            ...(reveal || (chosen ?? null) !== null || !playing ? { disabled: '' } : {}),
            'aria-pressed': String(chosen === option),
          },
          on: {
            click: () => {
              pendingAnswer = { position: q.position, answer: option };
              stateKey = '';
              renderRoom();
              void answerCompetition(state.id, q.position, option)
                .catch((error) => {
                  pendingAnswer = null;
                  showError(errorMessage(error));
                })
                .finally(() => refreshRoom());
            },
          },
        },
        [
          el('span', { className: 'compete-option__key', text: OPTION_KEYS[index] ?? '' }),
          el('span', { className: 'compete-option__text' }, [renderMathText(option)]),
        ],
      );
    }),
  );
}

function questionView() {
  const q = state.question;
  const reveal = state.phase === 'reveal';
  const playing = state.my_status === 'joined';
  const joinedCount = state.players.filter((p) => p.status === 'joined').length;
  const stage = el('section', { className: 'card compete-stage' }, [
    el('div', { className: 'compete-stage__top' }, [
      el('span', {
        className: 'status-pill',
        text: t('compete.questionOf', { n: q.position + 1, total: state.question_count }),
      }),
      reveal
        ? el('span', { className: 'text-body-sm text-muted', text: t('compete.timeUp') }, [])
        : el('span', { className: 'compete-clock' }, [
            icon('timer', 'icon--sm'),
            el('span', { attrs: { 'data-clock': '' } }),
          ]),
    ]),
    reveal
      ? null
      : el('div', { className: 'compete-timer', attrs: { 'aria-hidden': 'true' } }, [
          el('div', { className: 'compete-timer__bar' }),
        ]),
    el('h2', { className: 'compete-question' }, [renderMathText(q.question_text)]),
    answerOptions(),
  ]);
  if (reveal) {
    const mine = state.my_answer;
    let resultText;
    let tone = '';
    if (!playing) resultText = t('compete.watching');
    else if ((mine ?? null) === null) resultText = t('compete.noAnswer');
    else if (mine === state.correct_answer) {
      resultText = t('compete.correct', { points: state.my_points ?? 0 });
      tone = ' is-positive';
    } else resultText = t('compete.wrong');
    stage.append(
      el('div', { className: `compete-result${tone}` }, [
        el('strong', { text: resultText }),
        state.explanation
          ? el('p', { className: 'text-body-sm' }, [renderMathText(state.explanation)])
          : null,
        el('p', { className: 'text-body-sm text-muted' }, [
          el('span', { text: t('compete.nextQuestionIn') }),
          el('span', { text: ' ' }),
          el('strong', { attrs: { 'data-clock': '' } }),
        ]),
      ]),
    );
  } else {
    stage.append(
      el('p', { className: 'compete-progress text-body-sm text-muted' }, [
        el('span', {
          text: playing
            ? (state.my_answer ?? null) !== null || pendingAnswer
              ? t('compete.lockedIn', { answered: state.answered_count, total: joinedCount })
              : t('compete.answeredSoFar', { answered: state.answered_count, total: joinedCount })
            : t('compete.watching'),
        }),
      ]),
    );
  }
  return el('div', { className: 'compete-play' }, [
    stage,
    el('section', { className: 'card compete-side' }, [
      el('h2', { text: t('compete.leaderboard') }),
      leaderboard({ limit: 8 }),
    ]),
  ]);
}

function finishedView() {
  const players = state.players.filter((p) => p.status !== 'invited');
  const winner = players[0];
  const actions = el('div', { className: 'compete-lobby__actions' });
  if (state.rematch_id) {
    actions.append(
      button(t('compete.openRematch'), {
        variant: 'primary',
        iconName: 'emoji_events',
        onClick: () => go(`/competitions.html?room=${encodeURIComponent(state.rematch_id)}`),
      }),
    );
  } else if (state.is_host) {
    actions.append(
      button(t('compete.rematch'), {
        variant: 'primary',
        iconName: 'emoji_events',
        onClick: (event) =>
          run(event.currentTarget, async () => {
            const created = await rematchCompetition(state.id);
            go(`/competitions.html?room=${encodeURIComponent(created.id)}`);
          }),
      }),
    );
  }
  actions.append(button(t('compete.newCompetition'), { onClick: () => go('/competitions.html') }));
  const review = el('details', { className: 'card compete-preview', attrs: { open: '' } }, [
    el('summary', { text: t('compete.reviewTitle') }),
    el(
      'ol',
      { className: 'compete-preview__list' },
      state.questions.map((q) =>
        el('li', { className: 'compete-preview__item' }, [
          el(
            'p',
            {
              className: 'compete-preview__question',
            },
            [renderMathText(`${q.position + 1}. ${q.question_text}`)],
          ),
          el('p', { className: 'compete-preview__answer' }, [
            icon('check', 'icon--sm'),
            el('span', {}, [renderMathText(q.correct_answer)]),
          ]),
          q.explanation
            ? el('p', { className: 'text-body-sm text-muted' }, [renderMathText(q.explanation)])
            : null,
        ]),
      ),
    ),
  ]);
  return el('div', { className: 'compete-finished' }, [
    el('section', { className: 'card compete-hero compete-hero--finished' }, [
      players.length ? podium(players) : null,
      el('h2', {
        text: winner
          ? winner.user.id === me.id
            ? t('compete.youWon')
            : t('compete.winner', { name: winner.user.display_name })
          : t('compete.gameOver'),
      }),
      el('p', { className: 'text-body-sm text-muted', text: t('compete.finalHint') }),
      actions,
    ]),
    el('div', { className: 'compete-finished__grid' }, [
      el('section', { className: 'card' }, [
        el('h2', { text: t('compete.finalScores') }),
        leaderboard(),
      ]),
      state.questions.length ? review : null,
    ]),
  ]);
}

/** Top three on steps: second, first, third. */
function podium(players) {
  const top = players.slice(0, 3);
  const order = [top[1], top[0], top[2]];
  const steps = order.map((player, slot) => {
    if (!player) return el('span', { className: 'compete-podium__slot is-empty' });
    const place = [2, 1, 3][slot];
    return el('div', { className: `compete-podium__slot compete-podium__slot--${place}` }, [
      playerAvatar(player, 'avatar--lg'),
      el('span', {
        className: 'compete-podium__name',
        text: player.user.id === me.id ? t('compete.you') : player.user.display_name,
      }),
      el('span', { className: 'compete-podium__score', text: String(player.score) }),
      el('span', { className: 'compete-podium__step' }, [
        el('span', { className: 'compete-podium__place', text: String(place) }),
      ]),
    ]);
  });
  return el('div', { className: 'compete-podium', attrs: { 'aria-hidden': 'true' } }, steps);
}

function cancelledView() {
  return el('section', { className: 'card compete-hero' }, [
    el('h2', { text: t('compete.cancelledTitle') }),
    el('p', { className: 'text-body-sm text-muted', text: t('compete.cancelledText') }),
    button(t('compete.newCompetition'), {
      variant: 'primary',
      onClick: () => go('/competitions.html'),
    }),
  ]);
}

function renderRoom() {
  if (!state) return;
  pageHeader.hidden = true;
  if ((state.my_answer ?? null) !== null || state.current_index !== pendingAnswer?.position)
    pendingAnswer = null;
  let body;
  if (state.phase === 'lobby') body = lobbyView();
  else if (state.phase === 'countdown') body = countdownView();
  else if (state.phase === 'question' || state.phase === 'reveal') body = questionView();
  else if (state.phase === 'finished') body = finishedView();
  else body = cancelledView();
  root.replaceChildren(el('div', { className: 'compete-room' }, [roomHeader(), body]));
  document.title = `${state.title} — GiLu`;
  updateClock();
}

// --- routing ----------------------------------------------------------------------------

async function route() {
  window.clearTimeout(pollTimer);
  showError('');
  const params = new URLSearchParams(window.location.search);
  const code = params.get('code');
  if (code) {
    try {
      const found = await findCompetitionByCode(code);
      go(`/competitions.html?room=${encodeURIComponent(found.id)}`, { replace: true });
    } catch (error) {
      history.replaceState(null, '', '/competitions.html');
      await route();
      showError(errorMessage(error));
    }
    return;
  }
  roomId = params.get('room');
  state = null;
  stateKey = '';
  pendingAnswer = null;
  if (roomId) {
    root.replaceChildren(el('p', { className: 'text-muted', text: t('compete.loading') }));
    await refreshRoom();
    return;
  }
  document.title = t('compete.documentTitle');
  await loadHome().catch((error) => showError(errorMessage(error)));
  if (!roomId) renderHome();
}

document.addEventListener('visibilitychange', () => {
  if (!document.hidden && roomId) void refreshRoom();
});
window.addEventListener('popstate', () => void route());
document.addEventListener('app:languagechange', () => {
  if (roomId && state) {
    stateKey = '';
    renderRoom();
  } else if (!roomId) {
    renderHome();
  }
});

async function init() {
  me = await requireAuth();
  mountAppShell({ activeNav: 'competitions', titleKey: 'compete.documentTitle', user: me });
  startTicking();
  await route();
}

init();
