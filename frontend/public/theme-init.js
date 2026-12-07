// Resolve the saved theme before the first paint.
(() => {
  let theme = 'light';
  try {
    const saved = localStorage.getItem('roadwatch-theme');
    if (saved === 'light' || saved === 'dark') theme = saved;
  } catch { /* Storage may be disabled. */ }
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.colorScheme = theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#081727' : '#005bbb');
})();
