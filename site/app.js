// SPDX-License-Identifier: Apache-2.0
(() => {
  const THEME_KEY = 'protocol-atlas-theme';
  const root = document.documentElement;
  const media = window.matchMedia('(prefers-color-scheme: dark)');
  const themeIconUse = document.querySelector('#theme-icon use');

  const themeSymbols = {
    system: '#ms-contrast',
    light: '#ms-light-mode',
    dark: '#ms-dark-mode',
  };

  function readTheme() {
    try {
      const saved = window.localStorage.getItem(THEME_KEY);
      return saved === 'light' || saved === 'dark' ? saved : 'system';
    } catch {
      return 'system';
    }
  }

  function applyTheme(choice) {
    const resolved = choice === 'system' ? (media.matches ? 'dark' : 'light') : choice;
    root.dataset.theme = resolved;
    root.style.colorScheme = resolved;
    if (themeIconUse) {
      themeIconUse.setAttribute('href', themeSymbols[choice] || '#ms-contrast');
    }
  }

  const select = document.getElementById('theme-select');
  let choice = readTheme();
  applyTheme(choice);

  if (select) {
    select.value = choice;
    select.addEventListener('change', () => {
      choice = select.value;
      applyTheme(choice);
      try {
        if (choice === 'system') window.localStorage.removeItem(THEME_KEY);
        else window.localStorage.setItem(THEME_KEY, choice);
      } catch {
        // Storage blocked; session theme still applies.
      }
    });
  }

  media.addEventListener('change', () => {
    if (choice === 'system') applyTheme('system');
  });

  // Workload filter buttons
  const filterButtons = [...document.querySelectorAll('[data-workload-filter]')];
  const workloadRows = [...document.querySelectorAll('[data-workload-group]')];
  const filterStatus = document.getElementById('workload-filter-status');

  for (const button of filterButtons) {
    button.addEventListener('click', () => {
      const target = button.dataset.workloadFilter;
      let visible = 0;
      for (const btn of filterButtons) {
        btn.setAttribute('aria-pressed', String(btn === button));
      }
      for (const row of workloadRows) {
        const groups = (row.dataset.workloadGroup || '').split(' ');
        const show = target === 'all' || groups.includes(target);
        row.hidden = !show;
        if (show) visible += 1;
      }
      if (filterStatus) {
        filterStatus.textContent = `Showing ${visible} of ${workloadRows.length} workloads.`;
      }
    });
  }

  // Generic accessible tab groups (assembly specimens & quickstart)
  for (const group of document.querySelectorAll('[data-tab-group]')) {
    const tabs = [...group.querySelectorAll('[role="tab"]')];
    const panels = [...group.querySelectorAll('[role="tabpanel"]')];

    const activate = (selected) => {
      for (const tab of tabs) {
        const isSelected = tab === selected;
        tab.setAttribute('aria-selected', String(isSelected));
        tab.tabIndex = isSelected ? 0 : -1;
      }
      for (const panel of panels) {
        panel.hidden = panel.id !== selected.getAttribute('aria-controls');
      }
    };

    for (const tab of tabs) {
      tab.addEventListener('click', () => activate(tab));
      tab.addEventListener('keydown', (event) => {
        const idx = tabs.indexOf(tab);
        if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
          event.preventDefault();
          const next = tabs[(idx + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
          next.focus();
          activate(next);
        }
      });
    }
  }

  // Copy buttons for quickstart code snippets
  const copyStatus = document.getElementById('copy-status');
  for (const button of document.querySelectorAll('[data-copy-target]')) {
    button.addEventListener('click', async () => {
      const panel = document.getElementById(button.dataset.copyTarget);
      const code = panel?.querySelector('code')?.textContent ?? '';
      if (!code) return;
      const label = button.querySelector('.copy-label');
      const icon = button.querySelector('svg');
      const use = button.querySelector('use');
      const originalText = label ? label.textContent : button.textContent;
      try {
        await navigator.clipboard.writeText(code.trim());
        if (label) label.textContent = 'Copied';
        if (use) use.setAttribute('href', '#ms-check');
        if (icon) icon.classList.add('ms-pass');
        if (copyStatus) copyStatus.textContent = 'Commands copied to clipboard.';
      } catch {
        if (label) label.textContent = 'Copy unavailable';
        if (copyStatus) copyStatus.textContent = 'Clipboard unavailable; select commands manually.';
      }
      window.setTimeout(() => {
        if (label) label.textContent = originalText;
        if (use) use.setAttribute('href', '#ms-content-copy');
        if (icon) icon.classList.remove('ms-pass');
      }, 1800);
    });
  }
})();
