// features/discover — owned by the discover feature.
// Local recommendations (merchants' places and locals' own spots): map pins, category
// filters, place details with local-vs-traveler reviews, nearby list, merchant console,
// shop sign-up.
//
// Files:  index.js    wiring: mode, data loading, standard events, FABs
//         shared.js   constants + small view helpers (cards, states, form fields)
//         toolbar.js  category chip bar + status pill in #mode-toolbar
//         markers.js  place pins on map.layer('discover.places')
//         detail.js   place detail panel (summary, reviews, review form)
//         merchant.js public merchant panel (+ profileCard)
//         nearby.js   "Nearby picks" list panel
//         console.js  merchant dashboard (create / edit / delete places)
//         join.js     shop sign-up for everyone who is not a merchant (POST /merchant/join)
//         spot.js     "Add local spot" form for members (POST /places)
//         location.js the forms' location field (map pick, own position, preview pin)
//         i18n.js     en / zh-TW / ja messages
//
// The modules share one `app` object (ctx, state and cross-module actions) so
// they never import each other's internals.
//
// What reloads /places: moving more than RELOAD_DISTANCE_M (or more than
// LOCKED_RELOAD_M while a locked hidden gem is within LOCKED_WATCH_M, so walking
// up to it reveals it), a session switch, a filter change and
// data:changed {kind:'places'}. context:changed does NOT: the list does not
// depend on the role or the area label. Every trigger calls invalidate() first,
// which bumps state.loadSeq immediately (even when the mode is inactive) so a
// response for the old inputs is always dropped.
//
// Unlock on site (ARCHITECTURE §1): the server decides what is locked from the
// position we send. When a gem flips from locked to revealed for the same
// session, a "You found a hidden gem" toast is shown.

import { registerDiscoverMessages } from './i18n.js';
import { CATEGORIES, LOCKED_RELOAD_M, LOCKED_WATCH_M, RADIUS_M, RELOAD_DISTANCE_M, isLocked } from './shared.js';
import { createToolbar } from './toolbar.js';
import { createMarkers } from './markers.js';
import { createPlaceDetail } from './detail.js';
import { createMerchantPanel } from './merchant.js';
import { createNearbyPanel } from './nearby.js';
import { createConsole } from './console.js';
import { createSpotForm } from './spot.js';
import { createJoin } from './join.js';

const MODE_ID = 'discover';
const KEY_CATEGORY = 'discover.category';
const KEY_GEM = 'discover.hiddenOnly';
const PANEL_PREFIX = 'discover-';
const MAX_FOUND_TOASTS = 3;

function validCategory(id) {
  const known = CATEGORIES.some(function (c) { return c.id === id; });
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
    loadSeq: 0, // bumped whenever the inputs of /places change; stale responses are dropped
    // true once state.places reflects the current session: only then is a
    // locked -> revealed change a "found it" moment (not a login or first load).
    lockBaseline: false,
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
  const spotForm = createSpotForm(app);
  app.editSpot = function (place) { spotForm.open({ place: place }); };
  const shopJoin = createJoin(app);

  app.reload = loadPlaces;
  /** The cached copy of a loaded place, or null. */
  app.findPlace = function (placeId) {
    for (let i = 0; i < state.places.length; i++) {
      if (state.places[i].id === placeId) return state.places[i];
    }
    return null;
  };
  /** Fresh copy of a place (e.g. from the detail panel after a review): update the cached list. */
  app.updatePlace = function (place) {
    for (let i = 0; i < state.places.length; i++) {
      if (state.places[i].id === place.id) {
        const old = state.places[i];
        state.places[i] = place;
        if (isLocked(old) !== isLocked(place)) {
          markers.render(state.places); // swap the mystery circle for the real pin (or back)
          if (state.lockBaseline) announceFound([old], [place]);
        }
        nearby.refresh();
        return;
      }
    }
  };
  app.selectMarker = markers.select;
  app.openPlace = detail.open;
  app.openMerchant = merchantPanel.open;
  app.focusPlace = function (place) {
    // A locked gem's circle (400 m) fits on screen at zoom 15.
    const min = isLocked(place) ? 15 : 16;
    const zoom = ctx.map.leaflet ? Math.max(ctx.map.leaflet.getZoom(), min) : min;
    ctx.map.flyTo(place.lat, place.lng, zoom);
  };
  app.showPlace = function (place, opts) {
    app.focusPlace(place);
    detail.open(place.id, opts);
  };

  /** Toast "You found a hidden gem: <name>" for each place locked in `before` and revealed in `after`. */
  function announceFound(before, after) {
    const wasLocked = {};
    before.forEach(function (p) { if (isLocked(p)) wasLocked[p.id] = true; });
    const found = after.filter(function (p) { return wasLocked[p.id] && !isLocked(p); });
    found.slice(0, MAX_FOUND_TOASTS).forEach(function (p) {
      ctx.ui.toast(t('discover.locked.found', { name: p.name }), { type: 'success', icon: '✨', duration: 4500 });
    });
    return found;
  }

  // ---- FABs ---------------------------------------------------------------------
  const nearbyFab = ctx.ui.addFab({ id: 'discover-nearby', icon: '📋', label: t('discover.nearby.fab'), modes: [MODE_ID], onClick: nearby.toggle });
  app.setNearbyActive = nearbyFab.setActive;

  let consoleFab = null;
  app.setConsoleActive = function (active) { if (consoleFab) consoleFab.setActive(active); };
  let joinFab = null;
  app.setJoinActive = function (active) { if (joinFab) joinFab.setActive(active); };
  app.openConsole = function () { merchantConsole.open(); };

  /** Add or remove a discover FAB so that it exists exactly when `wanted`; returns it (or null). */
  function syncFab(fab, wanted, def) {
    if (wanted && !fab) return ctx.ui.addFab(Object.assign({ modes: [MODE_ID] }, def));
    if (!wanted && fab) fab.remove();
    return wanted ? fab : null;
  }

  /** Merchant accounts get the console FAB; everyone else (signed out too) gets "For shop owners" (shop sign-up). */
  function syncConsoleFab() {
    const merchant = merchantConsole.isMerchant();
    consoleFab = syncFab(consoleFab, merchant, { id: 'discover-console', icon: '🏪', label: t('discover.console.fab'), onClick: merchantConsole.toggle });
    joinFab = syncFab(joinFab, !merchant, { id: 'discover-join', icon: '🏪', label: t('discover.join.fab'), onClick: shopJoin.toggle });
  }

  let spotFab = null;
  app.setSpotActive = function (active) { if (spotFab) spotFab.setActive(active); };

  /** "Add local spot" for signed-in members (merchants use their console). */
  function syncSpotFab() {
    const me = store.get().me;
    const member = !!me && me.account_type !== 'merchant';
    const hadFab = !!spotFab;
    spotFab = syncFab(spotFab, member, { id: 'discover-spot', icon: '➕', label: t('discover.spot.fab'), onClick: spotForm.toggle });
    if (hadFab && !spotFab) spotForm.close();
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
      const before = state.places;
      state.places = res.places || [];
      state.status = 'ready';
      markers.render(state.places);
      toolbar.setStatus(state.places.length ? 'ready' : 'empty', state.places.length);
      if (state.lockBaseline) {
        const found = announceFound(before, state.places);
        const openId = detail.currentId();
        if (openId && found.some(function (p) { return p.id === openId; })) detail.refresh();
      }
      state.lockBaseline = true;
    } catch (err) {
      if (seq !== state.loadSeq) return;
      state.status = 'error';
      state.lastLoadPos = null; // retry on the next move
      toolbar.setStatus('error');
      ctx.ui.toastError(err, t('discover.loadFailed'));
    }
    nearby.refresh();
  }

  /**
   * The inputs of /places changed: drop any in-flight response right away
   * (bumping loadSeq even while the mode is inactive) and remember to reload.
   */
  function invalidate() {
    state.loadSeq += 1;
    state.dirty = true;
  }

  /** Invalidate, then load now if the mode is visible, otherwise on the next onEnter. */
  function requestLoad() {
    invalidate();
    if (state.active) loadPlaces();
  }

  /**
   * Whether the position moved enough since the last load to need fresh places:
   * RELOAD_DISTANCE_M normally, LOCKED_RELOAD_M while a locked gem is close
   * enough that a few hundred metres could reveal it, and at once when the
   * position has just entered a locked gem's circle (the server reveals a gem
   * anywhere inside the circle it is drawn with, ARCHITECTURE §1).
   */
  function movedFar() {
    const pos = store.get().position;
    if (!pos || !state.lastLoadPos) return true;
    const last = state.lastLoadPos;
    const moved = ctx.geo.distanceM(pos, last);
    if (moved > RELOAD_DISTANCE_M) return true;
    return state.places.some(function (p) {
      if (!isLocked(p)) return false;
      const near = ctx.geo.distanceM(pos, p);
      if (p.approx_radius_m && near <= p.approx_radius_m && ctx.geo.distanceM(last, p) > p.approx_radius_m) {
        return true; // just walked into the circle
      }
      return moved > LOCKED_RELOAD_M && near <= LOCKED_WATCH_M;
    });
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
      // An in-flight load would land while hidden: drop it and reload on the next enter.
      if (state.status === 'loading') invalidate();
      markers.hide();
      const open = ctx.ui.currentPanel();
      if (open && open.indexOf(PANEL_PREFIX) === 0) ctx.ui.closePanel(open);
      markers.select(null); // a pin left highlighted by "Show on map" on a phone (detail.js)
    },
  });

  // ---- standard events --------------------------------------------------------------
  ctx.events.on('position:changed', function () {
    if (movedFar()) requestLoad(); // bumps loadSeq now, even when not in discover mode
    else nearby.refresh(); // distances changed a little
  });

  // The places list does not depend on the role / area label: only refresh the
  // nearby subtitle (area label). No /places request here.
  ctx.events.on('context:changed', function () {
    nearby.refresh();
  });

  ctx.events.on('session:changed', function () {
    requestLoad(); // bump loadSeq before anything else so a stale response is dropped
    state.lockBaseline = false; // a merchant seeing their own gems has not "found" them
    syncConsoleFab();
    syncSpotFab();
    spotForm.close(); // the role check was for the previous account
    merchantConsole.onSessionChanged();
    shopJoin.onSessionChanged();
    detail.refresh(); // the review form and viewer_role depend on the account
  });

  ctx.events.on('data:changed', function (payload) {
    const kind = payload && payload.kind;
    if (kind === 'places') {
      state.lastLoadPos = null;
      requestLoad();
      detail.refresh();
    } else if (kind === 'footprints') {
      // The 'frequent place' rule reads the user's footprints: viewer_role may change.
      detail.refresh();
    }
    // kind 'reviews': the detail panel reloads itself and hands the fresh place
    // (with its new review_summary) to app.updatePlace, so no list reload.
  });

  // session:changed already fired before features were initialised.
  syncConsoleFab();
  syncSpotFab();
}
