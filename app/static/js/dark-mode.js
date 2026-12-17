(function () {
  const STORAGE_KEY = 'apartis-theme';
  const root = document.documentElement;

  const getSystemTheme = () =>
    window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';

  const getSavedTheme = () => {
    try {
      const val = localStorage.getItem(STORAGE_KEY);
      return val === 'dark' || val === 'light' ? val : null;
    } catch (_e) {
      return null;
    }
  };

  const syncButtons = (theme) => {
    const isDark = theme === 'dark';
    document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
      const icon = btn.querySelector('[data-theme-icon]');
      const label = btn.querySelector('[data-theme-label]');
      if (icon) {
        icon.className = isDark ? 'bi bi-sun-fill' : 'bi bi-moon-stars';
      }
      if (label) {
        label.textContent = isDark ? 'Açık Tema' : 'Koyu Tema';
      }
      btn.setAttribute('aria-label', isDark ? 'Açık temaya geç' : 'Koyu temaya geç');
      btn.setAttribute('title', isDark ? 'Açık Temaya Geç' : 'Koyu Temaya Geç');
    });
  };

  const applyTheme = (theme, persist) => {
    const resolved = theme === 'dark' ? 'dark' : 'light';
    root.setAttribute('data-bs-theme', resolved);
    if (persist) {
      try {
        localStorage.setItem(STORAGE_KEY, resolved);
      } catch (_e) {}
    }
    syncButtons(resolved);
    window.dispatchEvent(new CustomEvent('apartis:themechange', { detail: { theme: resolved } }));
  };

  document.addEventListener('DOMContentLoaded', () => {
    const current = getSavedTheme() || getSystemTheme();
    applyTheme(current, false);

    document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = root.getAttribute('data-bs-theme') === 'dark' ? 'light' : 'dark';
        applyTheme(next, true);
      });
    });

    if (window.matchMedia) {
      const mq = window.matchMedia('(prefers-color-scheme: dark)');
      const onSystemChange = (e) => {
        if (!getSavedTheme()) {
          applyTheme(e.matches ? 'dark' : 'light', false);
        }
      };
      if (mq.addEventListener) {
        mq.addEventListener('change', onSystemChange);
      }
    }
  });
})();
