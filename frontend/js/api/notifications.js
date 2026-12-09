// In-app notifications (FR-NOTIF-1).

import { apiRequest } from './client.js';

export function listNotifications(limit = 30) {
  return apiRequest(`/notifications?limit=${encodeURIComponent(String(limit))}`);
}

export function getUnreadCount() {
  return apiRequest('/notifications/unread-count');
}

export function markNotificationRead(id) {
  return apiRequest(`/notifications/${encodeURIComponent(id)}/read`, { method: 'POST' });
}

export function markAllNotificationsRead() {
  return apiRequest('/notifications/read-all', { method: 'POST' });
}

export function deleteNotification(id) {
  return apiRequest(`/notifications/${encodeURIComponent(id)}`, { method: 'DELETE' });
}
