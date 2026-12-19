// features/discover/toolbar.js — category chip bar + hidden-gem toggle in
// #mode-toolbar, plus a small status pill (loading / count / empty / error).

import { CATEGORIES, RADIUS_M } from './shared.js';

const READY_VISIBLE_MS = 3500;

/**
 * opts: { getFilter() → {category, hiddenOnly}, onChange({category?, hiddenOnly?}), onRetry(),
 *         onNearest(nearest) }
 * → { render(), setStatus(kind, n, nearest) }
 */
export function createToolbar(ctx, opts) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const host = ctx.dom.qs('#mode-toolbar');

  const chips = [{ id: 'all', emoji: '' }].concat(CATEGORIES).map(function (cat) {
    return h(
      'button',
      {
        type: 'button',
        class: 'chipbar-chip discover-chip',
        dataset: { category: cat.id },
        'on:click': function () { opts.onChange({ category: cat.id }); },
      },
      cat.emoji ? h('span', { 'aria-hidden': 'true' }, cat.emoji) : null,
      t('discover.cat.' + cat.id)
    );
  });
  const gemChip = h(
    'button',
    {
      type: 'button',
      class: 'chipbar-chip discover-chip discover-chip--gem',
      'on:click': function () { opts.onChange({ hiddenOnly: !opts.getFilter().hiddenOnly }); },
    },
    h('span', { 'aria-hidden': 'true' }, '💎'),
    t('discover.gem.toggle')
  );
  const bar = h(
    'div',
    { class: 'chipbar discover-chipbar', role: 'toolbar', 'aria-label': t('discover.toolbar.label'), dataset: { modeOnly: 'discover' } },
    chips,
    h('span', { class: 'discover-chip-sep', 'aria-hidden': 'true' }),
    gemChip
  );
  const status = h('div', { class: 'discover-status', role: 'status', 'aria-live': 'polite', hidden: true, dataset: { modeOnly: 'discover' } });

  if (host) {
    host.appendChild(bar);
    host.appendChild(status);
  }
  let hideTimer = null;

  /** Sync chip states with the current filter. */
  function render() {
    const filter = opts.getFilter();
    chips.forEach(function (chip) {
      const active = chip.dataset.category === filter.category;
      chip.classList.toggle('is-active', active);
      chip.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    gemChip.classList.toggle('is-active', !!filter.hiddenOnly);
    gemChip.setAttribute('aria-pressed', filter.hiddenOnly ? 'true' : 'false');
  }

  /**
   * kind: 'loading' | 'ready' | 'empty' | 'error'. `n` = number of places when ready.
   * `nearest` ({name, distance_m, area} | null): with 'empty', a button to show that area.
   */
  function setStatus(kind, n, nearest) {
    window.clearTimeout(hideTimer);
    // The count is informative but not essential: let it fade out to free the map.
    if (kind === 'ready') hideTimer = window.setTimeout(function () { status.hidden = true; }, READY_VISIBLE_MS);
    const filter = opts.getFilter();
    const filtered = filter.category !== 'all' || filter.hiddenOnly;
    ctx.dom.clear(status);
    status.className = 'discover-status discover-status--' + kind;
    status.hidden = false;
    if (kind === 'loading') {
      status.appendChild(h('span', { class: 'spinner discover-status-spinner', 'aria-hidden': 'true' }));
      status.appendChild(h('span', null, t('discover.status.loading')));
    } else if (kind === 'ready') {
      status.appendChild(h('span', null, t('discover.status.count', { n: n })));
    } else if (kind === 'empty') {
      status.appendChild(h('span', null, filtered ? t('discover.status.emptyFiltered') : t('discover.status.empty', { km: RADIUS_M / 1000 })));
      if (nearest) {
        status.appendChild(h('button', {
          type: 'button',
          class: 'discover-status-nearest',
          'on:click': function () { opts.onNearest(nearest); },
        }, t('discover.status.nearest', { name: nearest.name, dist: ctx.geo.formatDistance(nearest.distance_m) })));
      }
    } else if (kind === 'error') {
      status.appendChild(h('button', { type: 'button', class: 'discover-status-retry', 'on:click': opts.onRetry }, '⚠️ ' + t('discover.status.error')));
    } else {
      status.hidden = true;
    }
  }

  render();
  return { render: render, setStatus: setStatus };
}
