// Group chats: the "New group" dialog (a name and some friends) and the group's info dialog
// (members, rename, add people, leave or delete). Each opens a fresh <dialog> and removes it
// when closed.

import {
  addGroupMembers,
  createGroup,
  deleteGroup,
  removeGroupMember,
  renameGroup,
} from '../api/messages.js';
import { listFriends } from '../api/social.js';
import { t } from '../i18n/index.js';
import { el, icon, setBusy } from '../utils/dom.js';
import { errorMessage } from '../utils/errors.js';
import { avatar, avatarLink, profileName } from './avatar.js';
import { confirmAction } from './confirm-dialog.js';

const TITLE_MAX = 80;

function openDialog(labelId, children) {
  const dialog = el(
    'dialog',
    { className: 'modal group-dialog', attrs: { 'aria-labelledby': labelId } },
    [el('div', { className: 'modal__panel group-dialog__panel' }, children)],
  );
  dialog.addEventListener('close', () => dialog.remove());
  // A click on the dimmed background closes it, like the other dialogs.
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

function closeButton(dialog) {
  return el(
    'button',
    {
      className: 'icon-button group-dialog__close',
      attrs: { type: 'button', 'aria-label': t('common.close'), title: t('common.close') },
      on: { click: () => dialog.close() },
    },
    [icon('close', 'icon--sm')],
  );
}

/** Checkbox rows for choosing friends; returns the list and a way to read the choice. */
function friendPicker(friends, onChange) {
  const list = el('ul', { className: 'share-dialog__friends group-dialog__friends' });
  list.replaceChildren(
    ...friends.map((user) => {
      const id = `group-friend-${user.id}`;
      return el('li', {}, [
        el('label', { className: 'share-dialog__friend', attrs: { for: id } }, [
          el('input', {
            attrs: { type: 'checkbox', value: user.id, id },
            on: { change: onChange },
          }),
          avatar(user),
          el('span', { className: 'share-dialog__names' }, [
            el('span', { className: 'share-dialog__name', text: user.display_name }),
            user.username
              ? el('span', { className: 'text-muted', text: `@${user.username}` })
              : null,
          ]),
          icon('check_circle', 'share-dialog__check'),
        ]),
      ]);
    }),
  );
  const selected = () => [...list.querySelectorAll('input:checked')].map((input) => input.value);
  return { list, selected };
}

function errorLine() {
  const error = el('p', { className: 'form-error', attrs: { role: 'alert' } });
  error.hidden = true;
  const show = (text) => {
    error.textContent = text;
    error.hidden = !text;
  };
  return { error, show };
}

/**
 * Ask for a group name and some friends, create the group and pass it to `onCreated`.
 * @param {{ onCreated: (thread: object) => void }} options
 */
export async function openNewGroupDialog({ onCreated }) {
  const titleId = 'group-new-title';
  const nameInput = el('input', {
    attrs: {
      id: 'group-new-name',
      type: 'text',
      maxlength: String(TITLE_MAX),
      required: '',
      autocomplete: 'off',
      placeholder: t('groups.namePlaceholder'),
    },
  });
  const createButton = el('button', {
    className: 'button button--primary',
    attrs: { type: 'submit', disabled: '' },
    text: t('groups.create'),
  });
  const { error, show } = errorLine();
  const friendsHost = el('div', { className: 'group-dialog__picker' }, [
    el('p', { className: 'text-muted', text: t('common.loading') }),
  ]);
  let picker = null;
  const update = () => {
    createButton.disabled = !nameInput.value.trim() || !picker || !picker.selected().length;
  };
  nameInput.addEventListener('input', update);

  const form = el('form', { className: 'group-dialog__form', attrs: { novalidate: '' } }, [
    el('div', { className: 'form-field' }, [
      el('label', { attrs: { for: nameInput.id }, text: t('groups.nameLabel') }),
      nameInput,
    ]),
    el('p', { className: 'group-dialog__label', text: t('groups.chooseFriends') }),
    friendsHost,
    error,
    el('div', { className: 'form-actions' }, [createButton]),
  ]);
  const dialog = openDialog(titleId, [
    el('div', { className: 'group-dialog__head' }, [
      el('span', { className: 'avatar avatar--group' }, [icon('group')]),
      el('h2', { attrs: { id: titleId }, text: t('groups.newTitle') }),
      null,
    ]),
    form,
  ]);
  dialog.querySelector('.group-dialog__head').append(closeButton(dialog));
  nameInput.focus();

  try {
    const data = await listFriends();
    const friends = data.friends.map((entry) => entry.user);
    if (!friends.length) {
      friendsHost.replaceChildren(
        el('p', { className: 'share-dialog__empty' }, [
          el('span', { text: `${t('share.noFriends')} ` }),
          el('a', { attrs: { href: '/friends.html' }, text: t('share.addFriends') }),
        ]),
      );
    } else {
      picker = friendPicker(friends, update);
      friendsHost.replaceChildren(picker.list);
    }
  } catch (err) {
    show(errorMessage(err));
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (createButton.disabled || !picker) return;
    show('');
    setBusy(createButton, true);
    try {
      const thread = await createGroup(nameInput.value.trim(), picker.selected());
      dialog.close();
      onCreated(thread);
    } catch (err) {
      show(errorMessage(err));
    } finally {
      setBusy(createButton, false);
    }
  });
}

/**
 * The group's members and settings.
 * @param {object} thread - ThreadOut of a group.
 * @param {{ id: string }} me
 * @param {{ onChange: (thread: object) => void, onGone: () => void }} handlers
 *   onChange after a rename or new members; onGone after leaving or deleting the group.
 */
export async function openGroupInfoDialog(thread, me, { onChange, onGone }) {
  const titleId = 'group-info-title';
  let current = thread;
  const isOwner = () => current.owner_id === me.id;
  const { error, show } = errorLine();
  const heading = el('h2', { attrs: { id: titleId } });
  const memberCount = el('p', { className: 'text-muted group-dialog__count' });
  const memberList = el('ul', { className: 'group-dialog__members' });
  const renameSection = el('form', {
    className: 'form-field group-dialog__rename',
    attrs: { novalidate: '' },
  });
  const addSection = el('section', { className: 'group-dialog__add' });
  const footer = el('div', { className: 'group-dialog__footer' });

  const dialog = openDialog(titleId, [
    el('div', { className: 'group-dialog__head' }, [
      el('span', { className: 'avatar avatar--group' }, [icon('group')]),
      el('div', { className: 'group-dialog__heading' }, [heading, memberCount]),
    ]),
    renameSection,
    el('h3', { className: 'group-dialog__label', text: t('groups.members') }),
    memberList,
    addSection,
    error,
    footer,
  ]);
  dialog.querySelector('.group-dialog__head').append(closeButton(dialog));

  async function run(button, action) {
    show('');
    setBusy(button, true);
    try {
      await action();
    } catch (err) {
      show(errorMessage(err));
    } finally {
      if (button.isConnected) setBusy(button, false);
    }
  }

  function renderMembers() {
    heading.textContent = current.title;
    memberCount.textContent = t('groups.memberCount', { count: current.members.length });
    memberList.replaceChildren(
      ...current.members.map((member) => {
        const owner = member.id === current.owner_id;
        const tags = [];
        if (owner)
          tags.push(el('span', { className: 'group-dialog__tag', text: t('groups.owner') }));
        if (member.id === me.id)
          tags.push(el('span', { className: 'text-muted', text: t('groups.you') }));
        const remove =
          isOwner() && member.id !== me.id
            ? el(
                'button',
                {
                  className: 'button button--secondary button--sm',
                  attrs: { type: 'button' },
                  text: t('groups.remove'),
                },
                [],
              )
            : null;
        remove?.addEventListener('click', async () => {
          const ok = await confirmAction(t('groups.removeConfirm', { name: member.display_name }), {
            confirmLabel: t('groups.remove'),
          });
          if (!ok) return;
          await run(remove, async () => {
            await removeGroupMember(current.id, member.id);
            current = { ...current, members: current.members.filter((m) => m.id !== member.id) };
            render();
            onChange(current);
          });
        });
        return el('li', { className: 'person group-dialog__member' }, [
          avatarLink(member),
          el('div', { className: 'person__names' }, [
            profileName(member, 'person__name'),
            el('span', { className: 'group-dialog__tags' }, tags),
          ]),
          remove,
        ]);
      }),
    );
  }

  function renderRename() {
    if (!isOwner()) {
      renameSection.hidden = true;
      return;
    }
    renameSection.hidden = false;
    const input = el('input', {
      attrs: {
        id: 'group-rename',
        type: 'text',
        maxlength: String(TITLE_MAX),
        value: current.title,
        autocomplete: 'off',
      },
    });
    const save = el('button', {
      className: 'button button--secondary button--sm',
      attrs: { type: 'submit' },
      text: t('groups.rename'),
    });
    renameSection.replaceChildren(
      el('label', { attrs: { for: input.id }, text: t('groups.nameLabel') }),
      el('div', { className: 'group-dialog__rename-row' }, [input, save]),
    );
    renameSection.onsubmit = (event) => {
      event.preventDefault();
      const title = input.value.trim();
      if (!title || title === current.title) return;
      void run(save, async () => {
        current = await renameGroup(current.id, title);
        render();
        onChange(current);
      });
    };
  }

  async function renderAdd() {
    addSection.replaceChildren(
      el('h3', { className: 'group-dialog__label', text: t('groups.addPeople') }),
      el('p', { className: 'text-muted', text: t('common.loading') }),
    );
    let friends = [];
    try {
      friends = (await listFriends()).friends.map((entry) => entry.user);
    } catch (err) {
      show(errorMessage(err));
    }
    const inGroup = new Set(current.members.map((m) => m.id));
    const candidates = friends.filter((user) => !inGroup.has(user.id));
    if (!candidates.length) {
      addSection.replaceChildren(
        el('h3', { className: 'group-dialog__label', text: t('groups.addPeople') }),
        el('p', { className: 'text-muted', text: t('groups.noOneToAdd') }),
      );
      return;
    }
    const addButton = el('button', {
      className: 'button button--primary button--sm',
      attrs: { type: 'button', disabled: '' },
      text: t('groups.add'),
    });
    const picker = friendPicker(candidates, () => {
      addButton.disabled = !picker.selected().length;
    });
    addButton.addEventListener('click', () =>
      run(addButton, async () => {
        current = await addGroupMembers(current.id, picker.selected());
        render();
        onChange(current);
      }),
    );
    addSection.replaceChildren(
      el('h3', { className: 'group-dialog__label', text: t('groups.addPeople') }),
      picker.list,
      el('div', { className: 'form-actions' }, [addButton]),
    );
  }

  function renderFooter() {
    const leave = el('button', {
      className: 'button button--secondary',
      attrs: { type: 'button' },
      text: t('groups.leave'),
    });
    leave.addEventListener('click', async () => {
      if (!(await confirmAction(t('groups.leaveConfirm'), { confirmLabel: t('groups.leave') })))
        return;
      await run(leave, async () => {
        await removeGroupMember(current.id, me.id);
        dialog.close();
        onGone();
      });
    });
    const parts = [leave];
    if (isOwner()) {
      const remove = el('button', {
        className: 'button button--danger',
        attrs: { type: 'button' },
        text: t('groups.delete'),
      });
      remove.addEventListener('click', async () => {
        if (!(await confirmAction(t('groups.deleteConfirm'), { confirmLabel: t('common.delete') })))
          return;
        await run(remove, async () => {
          await deleteGroup(current.id);
          dialog.close();
          onGone();
        });
      });
      parts.push(remove);
    }
    footer.replaceChildren(...parts);
  }

  function render() {
    renderMembers();
    renderRename();
    renderFooter();
    void renderAdd();
  }

  render();
}
