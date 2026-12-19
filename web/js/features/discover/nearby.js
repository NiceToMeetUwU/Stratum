// features/discover/nearby.js — "📋 Nearby picks" panel: the loaded places sorted by
// live distance. Re-renders when places reload or the user moves.

import { RADIUS_M, categoryLabel, distanceFromMe, errorState, loadingState, placeCard } from './shared.js';

const NEARBY_PANEL = 'discover-nearby';

export function createNearbyPanel(app) {
  const ctx = app.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  let panel = null;

  function open() {
    const p = ctx.ui.openPanel({
      id: NEARBY_PANEL,
      title: t('discover.nearby.title'),
      content: build(),
      onClose: function () {
        if (panel !== p) return;
        panel = null;
        app.setNearbyActive(false);
      },
    });
    panel = p;
    app.setNearbyActive(true);
  }

  function toggle() {
    if (ctx.ui.currentPanel() === NEARBY_PANEL) ctx.ui.closePanel(NEARBY_PANEL);
    else open();
  }

  /** Re-render if open (keeps the scroll position). */
  function refresh() {
    if (!panel) return;
    const scroll = panel.body.scrollTop;
    ctx.dom.clear(panel.body);
    panel.body.appendChild(build());
    panel.body.scrollTop = scroll;
  }

  function build() {
    const state = app.state;
    if (!state.places.length && state.status === 'loading') return loadingState(ctx);
    if (!state.places.length && state.status === 'error') return errorState(ctx, t('discover.loadFailed'), app.reload);

    const places = state.places.slice().sort(function (a, b) {
      return distanceFromMe(ctx, a) - distanceFromMe(ctx, b);
    });
    const back = { label: t('discover.nearby.fab'), fn: open };
    return h(
      'div',
      { class: 'discover-nearby' },
      h('p', { class: 'discover-nearby-sub' }, subtitle(places.length)),
      filterNote(),
      places.length
        ? h('ul', { class: 'discover-list' }, places.map(function (place) {
          return placeCard(ctx, place, { onClick: function (p) { app.showPlace(p, { back: back }); } });
        }))
        : h('div', { class: 'empty-state discover-nearby-empty' },
          h('p', { class: 'discover-empty-icon', 'aria-hidden': 'true' }, '🧭'),
          h('p', null, t('discover.status.empty', { km: RADIUS_M / 1000 })),
          // Developers can jump with the simulator; everyone else moves for real.
          h('p', { class: 'muted' }, t(isDeveloper() ? 'discover.nearby.emptyHint' : 'discover.nearby.emptyHintGps')))
    );
  }

  /** A developer account has the location simulator (ARCHITECTURE §4 "Developer accounts"). */
  function isDeveloper() {
    const me = ctx.store.get().me;
    return !!(me && me.is_developer);
  }

  function subtitle(n) {
    const c = ctx.store.get().context;
    return t('discover.nearby.subtitle', {
      area: c && c.area_label ? c.area_label : '📍',
      radius: ctx.geo.formatDistance(RADIUS_M),
      n: n,
    });
  }

  function filterNote() {
    const filter = app.getFilter();
    const labels = [];
    if (filter.category !== 'all') labels.push(categoryLabel(t, filter.category));
    if (filter.hiddenOnly) labels.push('💎 ' + t('discover.gem.toggle'));
    if (!labels.length) return null;
    return h('p', { class: 'discover-nearby-filter chip chip--accent' }, t('discover.nearby.filtered', { filter: labels.join(' + ') }));
  }

  return { open: open, toggle: toggle, refresh: refresh };
}
