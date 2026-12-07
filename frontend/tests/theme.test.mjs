import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import 'vue';

const bootstrap = await readFile(new URL('../public/theme-init.js', import.meta.url), 'utf8');
let moduleNumber = 0;

function browser(t, saved, blocked = false) {
  const values = new Map(saved === undefined ? [] : [['roadwatch-theme', saved]]);
  const listeners = new Map();
  const meta = {};
  const document = {
    documentElement: { dataset: {}, style: {} },
    querySelector: () => ({ setAttribute: (name, value) => { meta[name] = value; } }),
  };
  const localStorage = {
    getItem(key) { if (blocked) throw new Error('Storage blocked'); return values.get(key) ?? null; },
    setItem(key, value) { if (blocked) throw new Error('Storage blocked'); values.set(key, value); },
  };
  const window = { addEventListener: (type, listener) => listeners.set(type, listener) };
  for (const [name, value] of Object.entries({ document, localStorage, window })) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, name);
    Object.defineProperty(globalThis, name, { configurable: true, value });
    t.after(() => previous ? Object.defineProperty(globalThis, name, previous) : delete globalThis[name]);
  }
  runInNewContext(bootstrap, { document, localStorage });
  return { document, meta, values, listeners };
}

const loadTheme = () => import(`../src/theme.js?test=${++moduleNumber}`);

test('a new visit starts in the UB light theme', async (t) => {
  const { document, meta } = browser(t);
  assert.equal(document.documentElement.dataset.theme, 'light');
  const { theme } = await loadTheme();
  assert.equal(theme.value, 'light');
  assert.equal(document.documentElement.style.colorScheme, 'light');
  assert.equal(meta.content, '#005bbb');
});

test('a saved dark theme is applied before app startup and survives toggling', async (t) => {
  const { document, meta, values } = browser(t, 'dark');
  assert.equal(document.documentElement.dataset.theme, 'dark');
  assert.equal(document.documentElement.style.colorScheme, 'dark');
  const { theme, toggleTheme } = await loadTheme();
  assert.equal(theme.value, 'dark');
  toggleTheme();
  assert.equal(theme.value, 'light');
  assert.equal(values.get('roadwatch-theme'), 'light');
  assert.equal(meta.content, '#005bbb');
  toggleTheme();
  assert.equal(values.get('roadwatch-theme'), 'dark');
  assert.equal(document.documentElement.style.colorScheme, 'dark');
  assert.equal(meta.content, '#081727');
});

test('blocked storage still allows switching themes for the visit', async (t) => {
  const { document } = browser(t, undefined, true);
  const { theme, toggleTheme } = await loadTheme();
  assert.doesNotThrow(toggleTheme);
  assert.equal(theme.value, 'dark');
  assert.equal(document.documentElement.dataset.theme, 'dark');
});

test('invalid saved values fall back to light', async (t) => {
  browser(t, 'invalid');
  const { theme } = await loadTheme();
  assert.equal(theme.value, 'light');
});

test('theme changes from other tabs update the page without changing other preferences', async (t) => {
  const { document, listeners } = browser(t);
  const { theme } = await loadTheme();
  const onStorage = listeners.get('storage');
  onStorage({ key: 'unrelated-setting', newValue: 'dark' });
  assert.equal(theme.value, 'light');
  onStorage({ key: 'roadwatch-theme', newValue: 'dark' });
  assert.equal(theme.value, 'dark');
  assert.equal(document.documentElement.style.colorScheme, 'dark');
  onStorage({ key: 'roadwatch-theme', newValue: null });
  assert.equal(theme.value, 'light');
});
