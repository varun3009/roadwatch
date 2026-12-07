import { ref } from 'vue';

export const theme = ref(document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');

function applyTheme(value) {
  theme.value = value;
  document.documentElement.dataset.theme = value;
  document.documentElement.style.colorScheme = value;
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', value === 'dark' ? '#081727' : '#005bbb');
}

export function toggleTheme() {
  applyTheme(theme.value === 'dark' ? 'light' : 'dark');
  try {
    localStorage.setItem('roadwatch-theme', theme.value);
  } catch { /* Keep the selected theme even if it cannot be saved. */ }
}

// Keep multiple RoadWatch tabs in sync with the saved preference.
window.addEventListener('storage', (event) => {
  if (event.key === 'roadwatch-theme') applyTheme(event.newValue === 'dark' ? 'dark' : 'light');
});

applyTheme(theme.value);
