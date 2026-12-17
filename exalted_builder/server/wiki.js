(() => {
  function read(key, fallback) {
    try { return JSON.parse(localStorage.getItem('wiki.' + key)) ?? fallback; }
    catch { return fallback; }
  }
  function save(key, value) {
    try { localStorage.setItem('wiki.' + key, JSON.stringify(value)); return true; }
    catch { return false; }
  }
  function entries(key) {
    const rows = read(key, []);
    return Array.isArray(rows) ? rows.filter(row =>
      typeof row?.title === 'string' && typeof row.url === 'string' && row.url.startsWith('/wiki/')) : [];
  }
  function link(url, title) {
    const a = document.createElement('a');
    a.href = url;
    a.textContent = title;
    return a;
  }
  function library() {
    const host = document.querySelector('#wiki-library');
    if (!host) return;
    host.replaceChildren();
    for (const [key, title] of [['saved', 'Bookmarks'], ['recent', 'Recently viewed']]) {
      const rows = entries(key);
      if (!rows.length) continue;
      const group = document.createElement('details');
      const heading = document.createElement('summary');
      heading.textContent = title + ' (' + rows.length + ')';
      const list = document.createElement('nav');
      list.className = 'browse';
      for (const row of rows) list.append(link(row.url, row.title));
      group.append(heading, list);
      host.append(group);
    }
  }
  window.trackWikiEntry = (body, href) => {
    const button = body.querySelector('.bookmark');
    if (!button) return;
    const url = new URL(href, location.href).pathname;
    const item = {url, title: body.querySelector('h1').textContent};
    const others = key => entries(key).filter(row => row.url !== url);
    save('recent', [item, ...others('recent')].slice(0, 8));
    const saved = () => entries('saved').some(row => row.url === url);
    function render() {
      button.hidden = false;
      button.textContent = saved() ? 'Remove bookmark' : 'Bookmark';
      button.setAttribute('aria-pressed', String(saved()));
      library();
    }
    button.onclick = () => {
      const rows = others('saved');
      if (!saved()) rows.unshift(item);
      if (save('saved', rows)) render();
      else button.textContent = 'Browser storage unavailable';
    };
    render();
  };
  window.trackWikiEntry(document.querySelector('main'), location.href);
  window.addEventListener('pageshow', library);

  document.addEventListener('click', e => {
    const toggle = e.target.closest('a.tree-link');
    if (toggle) save('tree', new URL(toggle.href).searchParams.has('tree'));
  });
  function preferTree() {
    for (const a of document.querySelectorAll('nav.browse a')) {
      const url = new URL(a.href);
      if (!url.pathname.startsWith('/wiki/martial-arts/') &&
          !(url.pathname === '/wiki/charms' && url.searchParams.has('category') && url.searchParams.has('splat'))) continue;
      if (read('tree', false)) url.searchParams.set('tree', '1');
      else url.searchParams.delete('tree');
      a.href = url;
    }
  }
  window.addEventListener('pageshow', preferTree);

  const form = document.querySelector('form[role=search]');
  if (!form) return;
  const section = new URL(form.action).pathname;
  const field = form.querySelector('input[type=search]');
  const results = document.createElement('nav');
  results.className = 'wiki-suggestions';
  results.setAttribute('aria-label', 'Suggested entries');
  results.hidden = true;
  form.after(results);
  let catalog;
  field.addEventListener('input', async () => {
    const query = field.value.trim().toLowerCase();
    results.hidden = true;
    if (query.length < 2) return;
    try {
      catalog ??= fetch('/wiki/titles.json').then(r => r.json()).then(Object.entries);
      const rows = await catalog;
      if (query !== field.value.trim().toLowerCase() || document.activeElement !== field) return;
      const words = query.split(/\s+/);
      const matches = rows.filter(([url, title]) =>
        (section === '/wiki' || url.startsWith(section + '/')) &&
        words.every(word => title.toLowerCase().includes(word)));
      matches.sort((a, b) => Number(b[1].toLowerCase().startsWith(query)) -
                             Number(a[1].toLowerCase().startsWith(query)));
      results.replaceChildren(...matches.slice(0, 6).map(([url, title]) => link(url, title)));
      results.hidden = !matches.length;
    } catch { catalog = null; }
  });
  field.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' && !results.hidden) {
      e.preventDefault();
      results.firstChild.focus();
    }
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !results.hidden) {
      results.hidden = true;
      field.focus();
    }
  });
  document.addEventListener('click', e => {
    if (e.target !== field && !results.contains(e.target)) results.hidden = true;
  });
})();
