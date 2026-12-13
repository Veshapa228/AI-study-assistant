// Friends, invite links, blocking and sharing study material.

import { apiRequest } from './client.js';

const enc = encodeURIComponent;

export function getSocialProfile() {
  return apiRequest('/social/profile');
}

export function setUsername(username) {
  return apiRequest('/social/profile/username', { method: 'PUT', body: { username } });
}

export function resetInviteCode() {
  return apiRequest('/social/profile/invite-code', { method: 'POST' });
}

export function getInvite(code) {
  return apiRequest(`/social/invites/${enc(code)}`);
}

export function acceptInvite(code) {
  return apiRequest(`/social/invites/${enc(code)}/accept`, { method: 'POST' });
}

export function searchUsers(query) {
  return apiRequest(`/social/users/search?q=${enc(query)}`);
}

export function listFriends() {
  return apiRequest('/social/friends');
}

export function sendFriendRequest(username) {
  return apiRequest('/social/friend-requests', { method: 'POST', body: { username } });
}

export function acceptFriendRequest(friendshipId) {
  return apiRequest(`/social/friend-requests/${enc(friendshipId)}/accept`, { method: 'POST' });
}

export function removeFriendship(friendshipId) {
  return apiRequest(`/social/friendships/${enc(friendshipId)}`, { method: 'DELETE' });
}

export function listBlocked() {
  return apiRequest('/social/blocks');
}

export function blockUser(userId) {
  return apiRequest('/social/blocks', { method: 'POST', body: { user_id: userId } });
}

export function unblockUser(userId) {
  return apiRequest(`/social/blocks/${enc(userId)}`, { method: 'DELETE' });
}

/**
 * Send a copy of a note, quiz or deck to friends.
 * @param {{itemType: 'note'|'quiz'|'deck', itemId: string, recipientIds: string[], message?: string}} share
 */
export function shareItem({ itemType, itemId, recipientIds, message }) {
  return apiRequest('/social/shares', {
    method: 'POST',
    body: {
      item_type: itemType,
      item_id: itemId,
      recipient_ids: recipientIds,
      message: message || null,
    },
  });
}

export function listSharedWithMe() {
  return apiRequest('/social/shares');
}

export function acceptShare(shareId) {
  return apiRequest(`/social/shares/${enc(shareId)}/accept`, { method: 'POST' });
}

export function dismissShare(shareId) {
  return apiRequest(`/social/shares/${enc(shareId)}`, { method: 'DELETE' });
}
