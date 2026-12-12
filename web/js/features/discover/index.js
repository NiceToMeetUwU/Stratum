// features/discover — owned by the discover feature.
// Local recommendations from partner merchants: map pins, category filters,
// place details with local-vs-traveler reviews, nearby list, merchant console.
//
// Files:  index.js    wiring: mode, data loading, standard events, FABs
//         shared.js   constants + small view helpers (cards, states)
//         toolbar.js  category chip bar + status pill in #mode-toolbar
//         markers.js  place pins on map.layer('discover.places')
//         detail.js   place detail panel (summary, reviews, review form)
//         merchant.js public merchant panel (+ profileCard)
//         nearby.js   "附近推薦" list panel
//         console.js  merchant dashboard (create / edit / delete places)
//
// The modules share one `app` object (ctx, state and cross-module actions) so
// they never import each other's internals.

import { registerDiscoverMessages } from './i18n.js';
import { CHIP_CATEGORIES, RADIUS_M, RELOAD_DISTANCE_M } from './shared.js';
import { createToolbar } from './toolbar.js';
import { createMarkers } from './markers.js';
import { createPlaceDetail } from './detail.js';
import { createMerchantPanel } from './merchant.js';
import { createNearbyPanel } from './nearby.js';
import { createConsole } from './console.js';

const MODE_ID = 'discover';
const KEY_CATEGORY = 'discover.category';
const KEY_GEM = 'discover.hiddenOnly';
const PANEL_PREFIX = 'discover-';

function validCategory(id) {
  const known = CHIP_CATEGORIES.some(function (c) { return c.id === id; });
  return known ? id : 'all';
}

export function init(ctx) {
  registerDiscoverMessages();
  const store = ctx.store;
  const t = ctx.t;

  // Remember the filter between visits.
  store.persistKeys.add(KEY_CATEGORY);
  store.persistKeys.add(KEY_GEM);
  store.restore([KEY_CATEGORY, KEY_GEM]);

  const state = {
    places: [],
    status: 'idle', // idle | loading | ready | error
    active: false, // discover mode is on
    dirty: true, // something changed while inactive → reload on enter
    lastLoadPos: null, // position of the last (or in-flight) load
    loadSeq: 0,
    contextKey: null, // role|area of the last context, to detect real changes
  };

  const app = { ctx: ctx, state: state };
  app.getFilter = function () {
    const s = store.get();
    return { category: validCategory(s[KEY_CATEGORY]), hiddenOnly: !!s[KEY_GEM] };
  };

  // ---- modules ----------------------------------------------------------------
  const markers = createMarkers(ctx, function (place) { app.openPlace(place.id); });
  const toolbar = createToolbar(ctx, { getFilter: app.getFilter, onChange: setFilter, onRetry: loadPlaces });
  const detail = createPlaceDetail(app);
  const merchantPanel = createMerchantPanel(app);
  const nearby = createNearbyPanel(app);
  const merchantConsole = createConsole(app);

  app.reload = loadPlaces;
  app.selectMarker = markers.select;
  app.openPlace = detail.open;
  app.openMerchant = merchantPanel.open;
  app.focusPlace = function (place) {
    const zoom = ctx.map.leaflet ? Math.max(ctx.map.leaflet.getZoom(), 16) : 16;
    ctx.map.flyTo(place.lat, place.lng, zoom);
  };
  app.showPlace = function (place, opts) {
    app.focusPlace(place);
    detail.open(place.id, opts);
  };

  // ---- FABs ---------------------------------------------------------------------
  const nearbyFab = ctx.ui.addFab({ id: 'discover-nearby', icon: '📋', label: t('discover.nearby.fab'), modes: [MODE_ID], onClick: nearby.toggle });
  app.setNearbyActive = nearbyFab.setActive;

  let consoleFab = null;
  app.setConsoleActive = function (active) { if (consoleFab) consoleFab.setActive(active); };

  /** The console FAB exists only for merchant accounts. */
  function syncConsoleFab() {
    const merchant = merchantConsole.isMerchant();
    if (merchant && !consoleFab) {
      consoleFab = ctx.ui.addFab({ id: 'discover-console', icon: '🏪', label: t('discover.console.fab'), modes: [MODE_ID], onClick: merchantConsole.toggle });
    } else if (!merchant && consoleFab) {
      consoleFab.remove();
      consoleFab = null;
    }
  }

  // ---- data loading -------------------------------------------------------------
  async function loadPlaces() {
    const pos = store.get().position;
    if (!pos) return;
    const seq = ++state.loadSeq;
    const filter = app.getFilter();
    state.dirty = false;
    state.lastLoadPos = { lat: pos.lat, lng: pos.lng };
    state.status = 'loading';
    toolbar.setStatus('loading');
    nearby.refresh();
    try {
      const res = await ctx.api.get('/places', {
        lat: pos.lat,
        lng: pos.lng,
        radius_m: RADIUS_M,
        category: filter.category === 'all' ? null : filter.category,
        hidden_gem: filter.hiddenOnly ? true : null,
      });
      if (seq !== state.loadSeq) return; // a newer load superseded this one
      state.places = res.places || [];
      state.status = 'ready';
      markers.render(state.places);
      toolbar.setStatus(state.places.length ? 'ready' : 'empty', state.places.length);
    } catch (err) {
      if (seq !== state.loadSeq) return;
      state.status = 'error';
      state.lastLoadPos = null; // retry on the next move
      toolbar.setStatus('error');
      ctx.ui.toastError(err, t('discover.loadFailed'));
    }
    nearby.refresh();
  }

  /** Load now if the mode is visible, otherwise on the next onEnter. */
  function requestLoad() {
    if (state.active) loadPlaces();
    else state.dirty = true;
  }

  function movedFar() {
    const pos = store.get().position;
    if (!pos || !state.lastLoadPos) return true;
    return ctx.geo.distanceM(pos, state.lastLoadPos) > RELOAD_DISTANCE_M;
  }

  function setFilter(partial) {
    const next = {};
    if (partial.category !== undefined) next[KEY_CATEGORY] = validCategory(partial.category);
    if (partial.hiddenOnly !== undefined) next[KEY_GEM] = !!partial.hiddenOnly;
    store.set(next);
    toolbar.render();
    requestLoad();
  }

  // ---- map mode -------------------------------------------------------------------
  ctx.map.registerMode({
    id: MODE_ID,
    label: t('discover.mode'),
    icon: '🧭',
    accent: 'var(--accent-discover)',
    onEnter: function () {
      state.active = true;
      markers.show();
      toolbar.render();
      if (state.dirty || movedFar()) loadPlaces();
    },
    onExit: function () {
      state.active = false;
      markers.hide();
      const open = ctx.ui.currentPanel();
      if (open && open.indexOf(PANEL_PREFIX) === 0) ctx.ui.closePanel(open);
    },
  });

  // ---- standard events --------------------------------------------------------------
  ctx.events.on('position:changed', function () {
    if (movedFar()) requestLoad();
    else nearby.refresh(); // distances changed a little
  });

  ctx.events.on('context:changed', function (payload) {
    const c = payload && payload.context;
    const key = c ? c.role + '|' + c.area_label : null;
    if (state.contextKey !== null && key !== state.contextKey) requestLoad();
    state.contextKey = key;
    detail.onContextChanged();
    nearby.refresh();
  });

  ctx.events.on('session:changed', function () {
    state.contextKey = null;
    syncConsoleFab();
    merchantConsole.onSessionChanged();
    detail.refresh(); // the review form depends on the account type
    requestLoad();
  });

  ctx.events.on('data:changed', function (payload) {
    const kind = payload && payload.kind;
    if (kind !== 'places' && kind !== 'reviews') return;
    state.lastLoadPos = null;
    requestLoad();
    if (kind === 'places') detail.refresh();
  });

  // session:changed already fired before features were initialised.
  syncConsoleFab();
}
