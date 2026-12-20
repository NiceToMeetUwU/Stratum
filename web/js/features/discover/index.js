// features/discover — owned by the discover feature.
// Local recommendations (merchants' places and locals' own spots): map pins, category
// filters, place details with local-vs-traveler reviews, merchant console, shop sign-up.
//
// Files:  index.js    wiring: mode, data loading, standard events, FABs and account-panel entries
//         shared.js   constants + small view helpers (cards, states, form fields)
//         toolbar.js  category chip bar + status pill in #mode-toolbar
//         markers.js  place pins on map.layer('discover.places')
//         areas.js    area bubbles (place counts) on map.layer('discover.areas') beyond the pins
//         detail.js   place detail panel (summary, reviews, review form)
//         countdown.js an event's big countdown at the top of its detail panel
//         credits.js  the credit line under a place photo (web/assets/places/credits.json)
//         merchant.js public merchant panel (+ profileCard)
//         console.js  merchant dashboard (create / edit / delete places)
//         join.js     shop sign-up for shop owners who are not a merchant yet (POST /merchant/join)
//         spot.js     "Add local spot" form for members (POST /places)
//         photo.js    the spot form's optional photo (shrunk to a JPEG on the device)
//         location.js the forms' location field (map pick, own position, preview pin)
//         i18n.js     en / zh-TW / ja messages
//
// The modules share one `app` object (ctx, state and cross-module actions) so
// they never import each other's internals.
//
// What reloads /places: moving more than RELOAD_DISTANCE_M (or more than
// LOCKED_RELOAD_M while a locked hidden gem is within LOCKED_WATCH_M, so walking
// up to it reveals it), a session switch, the hidden-gem toggle,
// data:changed {kind:'places'} and 00:00 Japan time (the day's new hidden gems). The category filter does NOT: /places loads every
// category (state.allPlaces) and the client picks the chosen one (state.places),
// so the chips can show how many places each category has locally (within
// RADIUS_M of the position) and sort by that count (toolbar.js).
// context:changed does NOT reload either: the list does not depend on the role
// or the area label. Every trigger calls invalidate() first,
// which bumps state.loadSeq immediately (even when the mode is inactive) so a
// response for the old inputs is always dropped.
//
// What reloads /places/areas (area bubbles): a filter change and data:changed
// {kind:'places'} only; the counts do not depend on the position or the session.
// A finished pins load or a zoom only re-renders the bubbles (areas.js).
//
// Unlock on site (ARCHITECTURE §1): the server decides what is locked from the
// position we send. When a gem flips from locked to revealed for the same
// session, a "You found a hidden gem" toast is shown.

import { registerDiscoverMessages } from './i18n.js';
import { CATEGORIES, hasEnded, isLocked, isUnverified, LOCKED_RELOAD_M, LOCKED_WATCH_M, jstDay, MIDNIGHT_GRACE_MS, msUntilJstMidnight, nextEventChange, RADIUS_M, RELOAD_DISTANCE_M } from './shared.js';
import { createToolbar } from './toolbar.js';
import { createMarkers } from './markers.js';
import { createAreas } from './areas.js';
import { createPlaceDetail } from './detail.js';
import { createMerchantPanel } from './merchant.js';
import { createConsole } from './console.js';
import { createSpotForm } from './spot.js';
import { createJoin } from './join.js';

const MODE_ID = 'discover';
const KEY_CATEGORY = 'discover.category';
const KEY_GEM = 'discover.hiddenOnly';
const PANEL_PREFIX = 'discover-';
const MAX_FOUND_TOASTS = 3;

// Live "places changed" events within this window trigger one reload.
const LIVE_DEBOUNCE_MS = 400;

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
    allPlaces: [], // every category from the last /places load (hidden-gem filter applied)
    places: [], // allPlaces in the chosen category: what the pins and the list show
    status: 'idle', // idle | loading | ready | error
    active: false, // discover mode is on
    dirty: true, // something changed while inactive → reload on enter
    lastLoadPos: null, // position of the last (or in-flight) load
    loadedAt: null, // position of the last successful load: its pins are on the map
    loadSeq: 0, // bumped whenever the inputs of /places change; stale responses are dropped
    // true once state.places reflects the current session: only then is a
    // locked -> revealed change a "found it" moment (not a login or first load).
    lockBaseline: false,
    // A place the user just saved (app.keepPlace): the next load shows its pin even if
    // it lies beyond RADIUS_M of the position, then it behaves like any other place.
    keep: null,
  };

  const app = { ctx: ctx, state: state };
  app.getFilter = function () {
    const s = store.get();
    return { category: validCategory(s[KEY_CATEGORY]), hiddenOnly: !!s[KEY_GEM] };
  };

  // ---- modules ----------------------------------------------------------------
  const markers = createMarkers(ctx, function (place) { app.openPlace(place.id); });
  const toolbar = createToolbar(ctx, { getFilter: app.getFilter, onChange: setFilter, onRetry: loadPlaces, onNearest: showNearest });
  const areas = createAreas(ctx, {
    getFilter: app.getFilter,
    loadedAt: function () { return state.loadedAt; },
    onChange: function () { if (state.status === 'ready' && !state.places.length) showStatus(); },
  });
  const detail = createPlaceDetail(app);
  const merchantPanel = createMerchantPanel(app);
  const merchantConsole = createConsole(app);
  const spotForm = createSpotForm(app);
  app.editSpot = function (place) { spotForm.open({ place: place }); };
  const shopJoin = createJoin(app);

  /** The cached copy of a loaded place, or null. */
  app.findPlace = function (placeId) {
    for (let i = 0; i < state.places.length; i++) {
      if (state.places[i].id === placeId) return state.places[i];
    }
    return null;
  };
  /** Fresh copy of a place (e.g. from the detail panel after a review): update the cached list. */
  app.updatePlace = function (place) {
    for (let j = 0; j < state.allPlaces.length; j++) {
      if (state.allPlaces[j].id === place.id) state.allPlaces[j] = place;
    }
    for (let i = 0; i < state.places.length; i++) {
      if (state.places[i].id === place.id) {
        const old = state.places[i];
        state.places[i] = place;
        if (isLocked(old) !== isLocked(place)) {
          markers.render(state.places); // swap the mystery circle for the real pin (or back)
          if (state.lockBaseline) announceFound([old], [place]);
        } else if (isUnverified(old) !== isUnverified(place)) {
          markers.render(state.places); // a local's review verified the spot: full-size pin (or back)
          if (state.status === 'ready') showStatus();
        }
        return;
      }
    }
  };
  /**
   * A place the user just created or moved: make sure its pin shows up. Clears a
   * category / hidden-gem filter that would hide it, and the next load adds it even
   * beyond the search radius. Call before emitting data:changed {kind:'places'}.
   */
  app.keepPlace = function (place) {
    state.keep = place;
    const f = app.getFilter();
    const next = {};
    if (f.category !== 'all' && f.category !== place.category) next[KEY_CATEGORY] = 'all';
    if (f.hiddenOnly && !place.hidden_gem) next[KEY_GEM] = false;
    if (Object.keys(next).length) {
      store.set(next);
      applyCategory();
      toolbar.render();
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

  /**
   * Pins status; with no pins nearby it names the nearest area that has places. The count
   * is of local picks only: unverified spots (traveler tips) are on the map but not counted.
   */
  function showStatus() {
    const pos = store.get().position;
    const any = state.places.length > 0;
    const picks = state.places.filter(function (p) { return !isUnverified(p); }).length;
    toolbar.setStatus(any ? 'ready' : 'empty', picks, !any && pos ? areas.nearest(pos) : null);
  }
  /** "Nearest: …" in the empty status: zoom out until that area's bubble is on screen too. */
  function showNearest(found) {
    const pos = store.get().position;
    if (!pos || !ctx.map.leaflet) return;
    const bounds = L.latLngBounds([[pos.lat, pos.lng], [found.area.lat, found.area.lng]]);
    ctx.map.leaflet.flyToBounds(bounds, { padding: [80, 80], maxZoom: 13 });
  }
  /** The filter or the places changed: new counts for the bubbles. */
  function reloadAreas() {
    areas.invalidate();
    if (state.active) areas.load();
  }

  // ---- FABs ---------------------------------------------------------------------
  app.openConsole = function () { merchantConsole.open(); };

  // Shop pages live in the account panel (ui.addAccountItem): merchants open their
  // console; members who said "I'm a shop owner" (me.is_shop_owner, at sign-up or in the
  // account panel) find shop sign-up, everyone else sees neither. Both switch to Discover
  // first, where the console and the sign-up form show their places on the map.
  const shopGroup = t('discover.account.group');
  ctx.ui.addAccountItem({
    id: 'discover-console', group: shopGroup, icon: '🏪', label: t('discover.console.entry'), order: 20,
    visible: function () { return merchantConsole.isMerchant(); },
    onClick: function () { ctx.map.setMode(MODE_ID); merchantConsole.open(); },
  });
  ctx.ui.addAccountItem({
    id: 'discover-join', group: shopGroup, icon: '🏪', label: t('discover.join.entry'), order: 20,
    visible: function (s) { return !!s.me && !!s.me.is_shop_owner && !merchantConsole.isMerchant(); },
    onClick: function () { ctx.map.setMode(MODE_ID); shopJoin.open(); },
  });

  let spotFab = null;
  app.setSpotActive = function (active) { if (spotFab) spotFab.setActive(active); };

  /** "Add local spot" for signed-in members (merchants use their console). */
  function syncSpotFab() {
    const me = store.get().me;
    const member = !!me && me.account_type !== 'merchant';
    const hadFab = !!spotFab;
    if (member && !spotFab) {
      spotFab = ctx.ui.addFab({ id: 'discover-spot', icon: '➕', label: t('discover.spot.fab'), modes: [MODE_ID], onClick: spotForm.toggle });
    } else if (!member && spotFab) {
      spotFab.remove();
      spotFab = null;
    }
    if (hadFab && !spotFab) spotForm.close();
  }

  // ---- data loading -------------------------------------------------------------
  async function loadPlaces() {
    const pos = store.get().position;
    if (!pos) return;
    const seq = ++state.loadSeq;
    const filter = app.getFilter();
    const at = { lat: pos.lat, lng: pos.lng };
    state.dirty = false;
    state.lastLoadPos = { lat: pos.lat, lng: pos.lng };
    state.status = 'loading';
    toolbar.setStatus('loading');
    try {
      const res = await ctx.api.get('/places', {
        lat: pos.lat,
        lng: pos.lng,
        radius_m: RADIUS_M, // every category: the chips count them (applyCategory filters)
        hidden_gem: filter.hiddenOnly ? true : null,
      });
      if (seq !== state.loadSeq) return; // a newer load superseded this one
      const before = state.allPlaces;
      state.allPlaces = withKept(res.places || []);
      state.places = inCategory(state.allPlaces);
      state.status = 'ready';
      state.loadedAt = at;
      markers.render(state.places);
      areas.render(); // the bubbles step aside where these pins now are
      toolbar.setCounts(countByCategory(state.allPlaces)); // re-sorts the chips: only here, on new data
      showStatus();
      scheduleEventTick();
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
      state.loadedAt = null; // no pins: every area gets its bubble
      areas.render();
      toolbar.setStatus('error');
      ctx.ui.toastError(err, t('discover.loadFailed'));
    }
  }

  /**
   * Events change look when their last day starts and disappear when they end, also
   * while nothing reloads: one timer for the next such moment among the loaded places.
   */
  let eventTimer = null;
  function scheduleEventTick() {
    if (eventTimer) clearTimeout(eventTimer);
    eventTimer = null;
    const next = nextEventChange(state.allPlaces, Date.now());
    if (next === null) return;
    const delay = Math.min(Math.max(next - Date.now() + 500, 1000), 2147483647);
    eventTimer = setTimeout(function () {
      eventTimer = null;
      const now = Date.now();
      state.allPlaces = state.allPlaces.filter(function (p) { return !hasEnded(p, now); });
      state.places = inCategory(state.allPlaces);
      toolbar.setCounts(countByCategory(state.allPlaces));
      markers.render(state.places);
      areas.render();
      showStatus();
      scheduleEventTick();
    }, delay);
  }

  /** The places of the chosen category ('all': every place). */
  function inCategory(places) {
    const category = app.getFilter().category;
    if (category === 'all') return places;
    return places.filter(function (p) { return p.category === category; });
  }

  /** {category id: number of places} over every loaded place; 'all' = the total. */
  function countByCategory(places) {
    const counts = { all: places.length };
    places.forEach(function (p) { counts[p.category] = (counts[p.category] || 0) + 1; });
    return counts;
  }

  /** The category filter changed: pick from the loaded places, no request. */
  function applyCategory() {
    state.places = inCategory(state.allPlaces);
    if (state.status !== 'ready') return; // loading / error: the load in flight (or a retry) applies it
    markers.render(state.places);
    areas.render();
    showStatus();
  }

  /** Add the place from app.keepPlace if the server's list lacks it (beyond the radius); once. */
  function withKept(places) {
    const keep = state.keep;
    state.keep = null;
    if (!keep || places.some(function (p) { return p.id === keep.id; })) return places;
    return places.concat([keep]);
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
    // Only the hidden-gem toggle changes what /places returns; a category is picked client-side.
    if (partial.hiddenOnly !== undefined) requestLoad();
    else applyCategory();
    reloadAreas();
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
      areas.show();
      toolbar.render();
      if (state.dirty || movedFar()) loadPlaces();
    },
    onExit: function () {
      state.active = false;
      // An in-flight load would land while hidden: drop it and reload on the next enter.
      if (state.status === 'loading') invalidate();
      markers.hide();
      areas.hide();
      const open = ctx.ui.currentPanel();
      if (open && open.indexOf(PANEL_PREFIX) === 0) ctx.ui.closePanel(open);
      markers.select(null); // a pin left highlighted by "Show on map" on a phone (detail.js)
    },
  });

  // ---- standard events --------------------------------------------------------------
  ctx.events.on('position:changed', function () {
    if (movedFar()) requestLoad(); // bumps loadSeq now, even when not in discover mode
  });

  ctx.events.on('session:changed', function () {
    requestLoad(); // bump loadSeq before anything else so a stale response is dropped
    state.lockBaseline = false; // a merchant seeing their own gems has not "found" them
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
      reloadAreas();
      detail.refresh();
    } else if (kind === 'footprints') {
      // The 'frequent place' rule reads the user's footprints: viewer_role may change.
      detail.refresh();
    }
    // kind 'reviews': the detail panel reloads itself and hands the fresh place
    // (with its new review_summary) to app.updatePlace, so no list reload.
  });

  // ---- live updates (docs/API.md "Live updates") ------------------------------------
  // A place or event was added, edited or removed near us (or the socket came back
  // after a drop): reload the pins. Bursts collapse into one reload.
  let liveTimer = null;
  ctx.live.onNearby(function (event) {
    if (event.kind !== 'places_changed' && event.kind !== 'resync') return;
    clearTimeout(liveTimer);
    liveTimer = setTimeout(function () {
      state.lastLoadPos = null;
      requestLoad(); // only fetches while Discover is shown; otherwise on the next onEnter
      reloadAreas();
    }, LIVE_DEBOUNCE_MS);
  });

  // ---- the daily ranking (ARCHITECTURE §1 "Hidden gems & stamps") ---------------------
  // The hidden gems are re-picked once a day at 00:00 Japan time. A map left open over
  // midnight reloads then, MIDNIGHT_GRACE_MS late so the server's timer has ranked the
  // new day (if it has not, this request ranks it: every Discover request checks first).
  // A sleeping device runs no timers, so coming back into view checks the day as well.
  let shownDay = jstDay(Date.now());
  function onNewDay() {
    const today = jstDay(Date.now());
    if (today === shownDay) return;
    shownDay = today;
    if (!store.get().me) return; // signed out: the next sign-in loads afresh anyway
    // Yesterday's locked gems may simply not be gems today: no "you found it" toasts.
    state.lockBaseline = false;
    state.lastLoadPos = null;
    requestLoad(); // only fetches while Discover is shown; otherwise on the next onEnter
    reloadAreas();
    detail.refresh(); // an open place may have become, or stopped being, a hidden gem
  }
  let midnightTimer = null;
  function scheduleMidnightReload() {
    clearTimeout(midnightTimer);
    midnightTimer = setTimeout(function () {
      onNewDay();
      scheduleMidnightReload();
    }, msUntilJstMidnight(Date.now()) + MIDNIGHT_GRACE_MS);
  }
  scheduleMidnightReload();
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible') onNewDay();
  });

  // session:changed already fired before features were initialised.
  syncSpotFab();
}
