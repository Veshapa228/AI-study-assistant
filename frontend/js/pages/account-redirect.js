// The old Account page now lives in Settings; keep old links and bookmarks working.
const section = window.location.hash === '#public-profile' ? '#profile' : '#account';
window.location.replace(`/settings.html${section}`);
