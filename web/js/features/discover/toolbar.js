// features/discover/toolbar.js — category chip bar + hidden-gem toggle in
// #mode-toolbar, plus a small status pill (loading / count / empty / error).
//
// Chip order: "All" first, then the categories by how many places each has
// locally (the last /places load: within RADIUS_M of the position), most first;
// ties and empty categories keep the CATEGORIES order, empty ones dimmed at the
// end. "Hidden gems" stays last. The order changes only in setCounts(), i.e.
// when new places load, never on a tap or a map pan, so chips do not jump
// under the user's finger. Before the first load: the CATEGORIES order.

import { CATEGORIES, RADIUS_M } from './shared.js';

const READY_VISIBLE_MS = 3500;

/**
 * opts: { getFilter() → {category, hiddenOnly}, onChange({category?, hiddenOnly?}), onRetry(),
 *         onNearest(nearest) }
 * → { render(), setStatus(kind, n, nearest), setCounts(counts) }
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
      t('discover.cat.' + cat.id),
      h('span', { class: 'discover-chip-count', hidden: true })
    );
  });
  const allChip = chips[0];
  const catChips = chips.slice(1); // CATEGORIES order: the tie-break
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
  const sep = h('span', { class: 'discover-chip-sep', 'aria-hidden': 'true' });
  const bar = h(
    'div',
    { class: 'chipbar discover-chipbar', role: 'toolbar', 'aria-label': t('discover.toolbar.label'), dataset: { modeOnly: 'discover' } },
    chips,
    sep,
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

  /**
   * counts: {category id: number of loaded places, all: total}. Shows each count
   * on its chip and re-sorts the category chips (see the top of this file).
   */
  function setCounts(counts) {
    chips.forEach(function (chip) {
      const n = counts[chip.dataset.category] || 0;
      const badge = chip.querySelector('.discover-chip-count');
      badge.textContent = String(n);
      badge.hidden = false;
      chip.classList.toggle('is-empty', n === 0);
      chip.title = t('discover.chip.count', { n: n });
    });
    const sorted = catChips.slice().sort(function (a, b) {
      const diff = (counts[b.dataset.category] || 0) - (counts[a.dataset.category] || 0);
      return diff || catChips.indexOf(a) - catChips.indexOf(b);
    });
    const scroll = bar.scrollLeft;
    [allChip].concat(sorted).forEach(function (chip) { bar.insertBefore(chip, sep); });
    bar.scrollLeft = scroll;
    revealActive();
  }

  /** After a re-sort, scroll the bar (only the bar) so the selected chip is in view. */
  function revealActive() {
    const active = bar.querySelector('.discover-chip.is-active');
    if (!active || bar.scrollWidth <= bar.clientWidth) return;
    const box = bar.getBoundingClientRect();
    const r = active.getBoundingClientRect();
    if (r.left < box.left) bar.scrollLeft -= box.left - r.left + 8;
    else if (r.right > box.right) bar.scrollLeft += r.right - box.right + 8;
  }

  render();
  return { render: render, setStatus: setStatus, setCounts: setCounts };
}
