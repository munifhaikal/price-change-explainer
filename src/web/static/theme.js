// Light and dark switch. Loaded in <head> so the saved look is set before the page is drawn.
(function () {
  const root = document.documentElement;
  let saved = null;
  try { saved = localStorage.getItem('theme'); } catch (e) { /* storage can be blocked */ }
  root.dataset.theme = saved === 'dark' ? 'dark' : 'light';
  const mark = () => document.querySelectorAll('[data-theme-switch]').forEach(
    (b) => b.setAttribute('aria-checked', String(root.dataset.theme === 'dark')));
  document.addEventListener('DOMContentLoaded', mark);
  document.addEventListener('click', (e) => {
    if (!e.target.closest('[data-theme-switch]')) return;
    root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
    try { localStorage.setItem('theme', root.dataset.theme); } catch (err) { /* keep for this page only */ }
    mark();
  });
})();
