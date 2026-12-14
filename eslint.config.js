// ESLint configuration (flat config). Run: npm run lint
import js from '@eslint/js';
import { defineConfig } from 'eslint/config';
import globals from 'globals';

const UNSAFE_HTML =
  'Builds HTML from strings (XSS risk). Use el() / textContent from utils/dom.js.';

export default defineConfig([
  { ignores: ['node_modules/', '.venv/', 'frontend/assets/', 'frontend/vendor/'] },
  js.configs.recommended,
  {
    files: ['frontend/js/**/*.js'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: globals.browser,
    },
    rules: {
      eqeqeq: 'error',
      'no-var': 'error',
      'prefer-const': 'error',
      'no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      'no-restricted-properties': [
        'error',
        { property: 'innerHTML', message: UNSAFE_HTML },
        { property: 'outerHTML', message: UNSAFE_HTML },
        { property: 'insertAdjacentHTML', message: UNSAFE_HTML },
        { object: 'document', property: 'write', message: UNSAFE_HTML },
      ],
      'no-eval': 'error',
      'no-implied-eval': 'error',
      'no-new-func': 'error',
    },
  },
  {
    // Classic script that runs before first paint; it cannot be a module.
    files: ['frontend/js/boot.js'],
    languageOptions: { sourceType: 'script' },
  },
  {
    files: ['eslint.config.js'],
    languageOptions: { globals: globals.node },
  },
]);
