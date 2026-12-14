// Public profiles: someone's profile page, and your own picture, "about me" and subjects.

import { apiRequest } from './client.js';

export function getProfile(username) {
  return apiRequest(`/profiles/${encodeURIComponent(username)}`);
}

export function getMyProfile() {
  return apiRequest('/profiles/me');
}

/** @param {{bio?: string, visibility?: 'everyone'|'friends', shown_subject_ids?: string[]}} body */
export function updateMyProfile(body) {
  return apiRequest('/profiles/me', { method: 'PATCH', body });
}

export function uploadAvatar(file) {
  const body = new FormData();
  body.append('file', file);
  return apiRequest('/profiles/me/avatar', { method: 'PUT', body, timeoutMs: 60_000 });
}

export function deleteAvatar() {
  return apiRequest('/profiles/me/avatar', { method: 'DELETE' });
}
