(() => {
  const panel = document.querySelector('.charm-tree');
  const canvas = panel.querySelector('#tree-canvas');
  const select = panel.querySelector('select');
  const read = panel.querySelector('.tree-foot button');
  const colors = getComputedStyle(panel);
  const color = key => colors.getPropertyValue('--' + key).trim();
  const nodes = JSON.parse(canvas.dataset.nodes);
  const edges = nodes.flatMap(n => n.parents.flatMap(group => group.map(source => ({
    data: {source, target: n.id}, classes: group.length > 1 ? 'choice' : ''
  }))));
  const cy = cytoscape({
    container: canvas, autoungrabify: true, boxSelectionEnabled: false, autounselectify: true,
    minZoom: 0.04, maxZoom: 2.5, wheelSensitivity: 0.25, layout: {name: 'preset'},
    elements: {
      nodes: nodes.map(n => ({
        data: {...n, label: [n.name, ...n.counts].join('\n')},
        classes: n.external ? 'external' : ''
      })),
      edges
    },
    style: [
      {selector: 'node', style: {
        shape: 'round-rectangle', width: 176, height: 68, label: 'data(label)',
        'font-size': 14, 'font-weight': 600, 'text-valign': 'center', 'text-wrap': 'wrap',
        'text-max-width': 162, color: color('ink'), 'background-color': color('node'),
        'border-width': 1.5, 'border-color': color('edge')
      }},
      {selector: 'edge', style: {
        width: 2, 'curve-style': 'bezier', 'target-arrow-shape': 'triangle',
        'line-color': color('edge'), 'target-arrow-color': color('edge'), opacity: 0.65
      }},
      {selector: '.external', style: {'border-style': 'dashed', 'border-width': 2}},
      {selector: 'edge.choice', style: {'line-style': 'dashed'}},
      {selector: '.dim', style: {opacity: 0.28}},
      {selector: 'edge.path', style: {width: 3, opacity: 1, 'line-color': color('accent'),
        'target-arrow-color': color('accent')}},
      {selector: 'node.path', style: {'border-color': color('accent'), 'border-width': 3}},
      {selector: 'node.current', style: {color: '#fff', 'background-color': color('accent')}}
    ]
  });

  // Place each Charm below its deepest prerequisite. Keep independent branches together.
  const ranks = new Map();
  function rank(n) {
    if (!ranks.has(n.id())) {
      ranks.set(n.id(), 1 + Math.max(-1, ...n.incomers('node').map(rank)));
    }
    return ranks.get(n.id());
  }
  const branches = [];
  const singles = [];
  cy.elements().components().forEach(part => {
    if (part.length === 1) { singles.push(part[0]); return; }
    const levels = [];
    part.nodes().forEach(n => (levels[rank(n)] ??= []).push(n));
    branches.push(levels);
  });

  // Route long edges around the intervening rows, through the gaps between levels.
  function route(edge, left, width) {
    const a = edge.source().position(), b = edge.target().position();
    const dx = b.x - a.x, dy = b.y - a.y;
    if (dy < 150) return;
    const middle = (left + (width - 1) / 2) * 198;
    const rail = middle + (a.x + b.x < 2 * middle ? -1 : 1) * (width * 99 + 2);
    const length = Math.hypot(dx, dy);
    const bends = [[a.x, a.y + 53], [rail, a.y + 53], [rail, b.y - 53], [b.x, b.y - 53]];
    edge.style({
      'curve-style': 'segments', 'edge-distances': 'node-position',
      'segment-weights': bends.map(([x,y]) => ((x-a.x)*dx + (y-a.y)*dy) / length**2),
      'segment-distances': bends.map(([x,y]) => ((y-a.y)*dx - (x-a.x)*dy) / length)
    });
  }

  function layout() {
    const columns = Math.max(2, Math.round(cy.width() / 140));
    let left = 0, top = 0, bottom = 0;
    for (const levels of branches) {
      const width = Math.max(...levels.map(row => row.length));
      if (left && left + width > columns) { left = 0; top = bottom + 28; }
      levels.forEach((row, level) => {
        const center = n => n.incomers('node').reduce((x, p) => x + p.position('x'), 0) / n.indegree();
        if (level) row.sort((a, b) => center(a) - center(b));
        row.forEach((n, i) => n.position({
          x: (left + i + (width - row.length) / 2) * 198, y: top + level * 106
        }));
      });
      for (const row of levels) {
        for (const n of row) n.incomers('edge').forEach(edge => route(edge, left, width));
      }
      left += width;
      bottom = Math.max(bottom, top + levels.length * 106);
    }
    const cols = Math.min(columns, Math.ceil(Math.sqrt(singles.length)));
    singles.forEach((n, i) => n.position({x: (i % cols) * 198, y: bottom + Math.floor(i / cols) * 106}));
  }

  function fit() {
    cy.fit(cy.elements(), 14);
    if (cy.zoom() > 1.15) { cy.zoom(1.15); cy.center(); }
  }
  function focus(id, center) {
    const node = cy.getElementById(id);
    cy.elements().removeClass('dim path current');
    select.value = node.length ? id : '';
    read.disabled = !node.length;
    if (!node.length) {
      if (!center) return;
      fit();
      if (cy.zoom() < 0.68) {
        cy.zoom(Math.max(0.74, Math.min(0.88, (cy.width() - 20) / 378)));
        const box = cy.elements().boundingBox();
        const across = (cy.width() - box.w * cy.zoom()) / 2;
        const first = branches[0]?.[0][0] ?? singles[0];
        const x = Math.min(12 - box.x1 * cy.zoom(), cy.width()/2 - first.position('x') * cy.zoom());
        cy.pan({x: across > 0 ? across - box.x1 * cy.zoom() : x,
                y: Math.max(12, (cy.height() - box.h * cy.zoom()) / 2) - box.y1 * cy.zoom()});
      }
      return;
    }
    const branch = node.predecessors().union(node.successors()).union(node);
    cy.elements().difference(branch).addClass('dim');
    branch.addClass('path');
    node.addClass('current');
    read.onclick = () => window.previewEntry(node.data('href'), node.data('name'));
    if (center) {
      cy.fit(branch, 14);
      if (cy.zoom() < 0.7 || cy.zoom() > 1.1) {
        cy.zoom(0.95);
        cy.center(node);
      }
    }
  }
  select.onchange = () => focus(select.value, true);
  cy.on('tap', 'node', e => { focus(e.target.id(), false); read.click(); });
  cy.on('tap', e => { if (e.target === cy) focus('', false); });
  const expand = panel.querySelector('[data-tool=expand]');
  function fullscreen() {
    const active = panel.classList.toggle('expanded');
    expand.querySelector('.mi').textContent = active ? 'fullscreen_exit' : 'fullscreen';
    expand.title = active ? 'Exit fullscreen' : 'Fullscreen';
    expand.setAttribute('aria-label', expand.title);
  }
  expand.onclick = fullscreen;
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && panel.classList.contains('expanded') && !document.querySelector('dialog[open]')) fullscreen();
  });
  panel.querySelector('[data-tool=fit]').onclick = fit;
  for (const [key, factor] of [['in', 1.3], ['out', 1 / 1.3]]) {
    panel.querySelector('[data-tool=' + key + ']').onclick = () =>
      cy.zoom({level: cy.zoom() * factor, renderedPosition: {x: cy.width()/2, y: cy.height()/2}});
  }
  select.value = panel.dataset.focus;
  new ResizeObserver(() => {
    cy.resize();
    layout();
    focus(select.value, true);
  }).observe(canvas);
})();
