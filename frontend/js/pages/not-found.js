// Shown for addresses that match no page (the server sends it with status 404).

import { mountAuthShell } from '../components/auth-shell.js';
import { detectLanguage, setLanguage } from '../i18n/index.js';

setLanguage(detectLanguage());
mountAuthShell({ titleKey: 'notFound.documentTitle' });
