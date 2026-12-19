// features/footprints — owned by the footprints feature.
// The private map mode: my + friends' trails (imported Google timelines), the
// All / Friends / Me bar, nearby memories, import and "my footprints" management.
//
// Files:  index.js     mode registration + data loading + event wiring
//         trails.js    Leaflet drawing (dotted lines, visit dots, popups, highlight, fit)
//         filterbar.js the bar in #mode-toolbar (scope, trails on/off, "Trips ▾") and
//                      trailFilter(): which trails are drawn
//         details.js   "Trips ▾" dropdown: pick people and single trips, fit them all
//         memories.js  "Jay was near here 3 years ago" card + list panel
//         importer.js  "⬆ Import footprints" modal: pick the trips found in a whole
//                      timeline, or import a date range as one trip
//         trip-worker.js + timeline-parse.js + trip-finder.js
//                      read the file and find its trips on the device (Web Worker)
//         viewport.js  which map area trails are loaded for (bbox + reload rule)
//         mine.js      "🗂 My footprints" panel (rename / visibility / delete)
//         format.js    place-local date helpers
//         i18n.js      en, zh-TW and ja strings
//
// Events: listens to session:changed, position:changed, data:changed {kind:'footprints'|'friends'};
//         emits data:changed {kind:'footprints'} after imports / edits.
//
// Unlock on site (ARCHITECTURE §1): every GET /footprints sends the current
// position; the server returns friends' points within 5 km of it and only a
// coarse `hint` for the rest, so trails are refetched when the position moves
// more than POSITION_RELOAD_M.
//
// Stale responses: state.seq guards trail loads and is bumped as soon as the
// inputs change (account switch, mode exit, the view leaving the loaded area,
// a move of more than POSITION_RELOAD_M); state.epoch guards one-off camera
// fetches and the whole-trip list (account switch, mode exit).
//
// With the trails switched off nothing is fetched: the map only shows capsules
// (features/capsules), and switching them on loads the view again.

import { registerFootprintsMessages } from './i18n.js';
import { createTrailLayer, visitPopupContent } from './trails.js';
import {
  createFilterBar, revealTrip, scopeOf, trailFilter, trailsOn,
  HIDDEN_TRIPS_KEY, HIDDEN_USERS_KEY, PERSISTED_KEYS, SCOPE_KEY, TRAILS_KEY,
} from './filterbar.js';
import { createDetails, DETAILS_ID } from './details.js';
import { createMemories } from './memories.js';
import { openImportModal } from './importer.js';
import { createMinePanel } from './mine.js';
import { loadArea, needsReload } from './viewport.js';

const MODE = 'footprints';
const MAX_POINTS = 1500; // per-trail sampling budget inside the loaded area (server keeps every visit)
const OVERVIEW_POINTS = 10; // whole-trail fetches only need extents (API minimum)
const RELOAD_DEBOUNCE_MS = 300;
const POPUP_DELAY_MS = 1300; // fallback if the map never fires moveend after flyTo
const POSITION_RELOAD_M = 1000; // friends' points near you depend on the position (unlock on site)
const HINT_HALF_CELL_DEG = 0.05; // hints are rounded to 0.1° cells: fit the whole cell, not one dot

export function init(ctx) {
  registerFootprintsMessages();
  PERSISTED_KEYS.forEach(function (k) { ctx.store.persistKeys.add(k); });
  ctx.store.restore(PERSISTED_KEYS);

  const t = ctx.t;
  const state = {
    active: false, // footprints mode is on
    loaded: false, // trails fetched for the current account
    stale: true, // needs a refetch next time we are active
    trails: [], // trails around the loaded area (bbox-clipped)
    seq: 0, // bumped whenever an in-flight trail load becomes stale
    loading: false, // a trail load is in flight
    epoch: 0, // bumped on account switch / mode exit (camera fetches check it)
    loadedArea: null, // viewport.loadArea() of the last load
    loadedPos: null, // {lat, lng} sent with the last load (null = none sent)
    reloadTimer: null,
    pendingSelectId: null, // highlight this import once it is drawn (after import / "show on map")
    emptyHinted: false,
    whole: null, // {epoch, promise}: every trip, without bbox (dropdown, fit, fly to a trip)
  };

  const trails = createTrailLayer(ctx);
  const bar = createFilterBar(ctx, {
    detailsId: DETAILS_ID,
    onRetry: loadTrails,
    onToggleDetails: function () { details.toggle(); },
  });
  const details = createDetails(ctx, {
    loadTrips: loadWholeTrips,
    showTrip: function (trip) { showTrail(trip.user.id, trip.id); },
    fitAll: fitAll,
    openImport: function () { openImport(); },
    anchor: function () { return bar.detailsBtn; },
    onOpenChange: renderBar,
  });
  // The friends' memory card belongs to the trails: hidden under "Me" and with the trails off.
  const memories = createMemories(ctx, { isActive: memoriesActive, openMemory: openMemory });
  const mine = createMinePanel(ctx, { showTrail: function (importId) { showMine(importId); }, openImport: openImport });

  const toolbar = ctx.dom.qs('#mode-toolbar');
  if (toolbar) {
    toolbar.appendChild(bar.el);
    toolbar.appendChild(details.el);
    toolbar.appendChild(memories.el);
  }

  function isActive() {
    return state.active;
  }

  function memoriesActive() {
    return state.active && trailsOn(ctx.store) && scopeOf(ctx.store) !== 'me';
  }

  function renderBar() {
    bar.render(details.isOpen());
  }

  // ---- data ----------------------------------------------------------------
  /** The current position, or null. */
  function currentPos() {
    const pos = ctx.store.get().position;
    return pos && isFinite(pos.lat) && isFinite(pos.lng) ? { lat: pos.lat, lng: pos.lng } : null;
  }

  /** lat/lng query params for GET /footprints (empty without a position: friends' points stay hidden). */
  function posParams(pos) {
    return pos ? { lat: pos.lat, lng: pos.lng } : {};
  }

  /** True if trails loaded at state.loadedPos no longer match the current position. */
  function positionMoved() {
    const pos = currentPos();
    const loaded = state.loadedPos;
    if (!pos || !loaded) return !pos !== !loaded;
    return ctx.geo.distanceM(loaded, pos) > POSITION_RELOAD_M;
  }

  /** Load the trails around the current view (see viewport.js). */
  async function loadTrails() {
    const s = ctx.store.get();
    if (!s.me || !ctx.map.leaflet) return;
    if (!trailsOn(ctx.store)) {
      // Nothing drawn, nothing fetched; switching the trails on calls invalidate().
      state.seq++;
      state.loading = false;
      state.stale = true;
      bar.setStatus('ready');
      return;
    }
    const mySeq = ++state.seq;
    const area = loadArea(ctx.map.leaflet);
    const pos = currentPos();
    state.loadedArea = area; // also on failure: no retry storm on every pan (the bar has a retry button)
    state.loadedPos = pos;
    state.stale = false;
    state.loading = true;
    bar.setStatus('loading');
    try {
      const res = await ctx.api.get('/footprints', Object.assign({ max_points: MAX_POINTS, bbox: area.bbox }, posParams(pos)));
      if (mySeq !== state.seq) return; // a newer load, a pan, a mode exit or an account switch won
      state.loading = false;
      state.trails = res.trails || [];
      state.loaded = true;
      trails.setTrails(state.trails, trailFilter(ctx.store));
      renderBar();
      bar.setStatus(state.trails.length ? 'ready' : 'empty');
      selectPending();
      hintIfNoFootprints();
    } catch (err) {
      if (mySeq !== state.seq) return;
      state.loading = false;
      state.stale = true;
      bar.setStatus('error');
      ctx.ui.toastError(err, t('footprints.loadFailed'));
    }
  }

  /** Mark trails outdated; refetch now if the mode is visible, else on next enter. */
  function invalidate() {
    state.stale = true;
    if (isActive()) loadTrails();
  }

  /**
   * Every trip I may see (no bbox, tiny path budget): titles and dates for the dropdown,
   * extents for fitting. Shared until the trips change, the account switches or the mode
   * exits (state.epoch); a failed fetch is not kept, so the next call tries again.
   */
  function loadWholeTrips() {
    const epoch = state.epoch;
    if (!state.whole || state.whole.epoch !== epoch) {
      const entry = { epoch: epoch, promise: null };
      entry.promise = ctx.api.get('/footprints', Object.assign({ max_points: OVERVIEW_POINTS }, posParams(currentPos())))
        .then(function (res) { return res.trails || []; })
        .catch(function (err) {
          if (state.whole === entry) state.whole = null;
          throw err;
        });
      state.whole = entry;
    }
    return state.whole.promise;
  }

  /** The trips changed (import, edit, delete, friends): drop the list everywhere it is kept. */
  function tripsChanged() {
    state.whole = null;
    details.invalidate();
  }

  /** Points to fit for one trail: its returned points plus the cell of its hint (withheld points). */
  function extentPoints(trail) {
    const points = trail.points.slice();
    const hint = trail.hint;
    if (hint) {
      points.push({ lat: Math.max(-90, hint.lat - HINT_HALF_CELL_DEG), lng: hint.lng - HINT_HALF_CELL_DEG });
      points.push({ lat: Math.min(90, hint.lat + HINT_HALF_CELL_DEG), lng: hint.lng + HINT_HALF_CELL_DEG });
    }
    return points;
  }

  /** Nothing in view: once per account, suggest importing if I have no footprints at all. */
  function hintIfNoFootprints() {
    const me = ctx.store.get().me;
    if (state.trails.length || state.emptyHinted || !isActive() || !me) return;
    state.emptyHinted = true;
    ctx.api.get('/footprints/imports').then(function (res) {
      const still = ctx.store.get().me;
      if (isActive() && still && still.id === me.id && !(res.imports || []).length) {
        ctx.ui.toast(t('footprints.emptyHint'), { icon: '👣', duration: 5000 });
      }
    }).catch(function () { /* only a hint */ });
  }

  // ---- camera helpers ---------------------------------------------------------
  /** "Zoom to all" (Trips dropdown): fit to every trip that is drawn (wherever it is). */
  async function fitAll() {
    const epoch = state.epoch;
    try {
      const whole = await loadWholeTrips();
      if (epoch !== state.epoch) return; // account switch or mode exit meanwhile
      const shown = trailFilter(ctx.store);
      const points = [];
      whole.forEach(function (tr) {
        if (shown(tr)) Array.prototype.push.apply(points, extentPoints(tr));
      });
      if (!trails.fitPoints(points)) ctx.ui.toast(t('footprints.toolbar.nothingToFit'));
    } catch (err) {
      if (epoch === state.epoch) ctx.ui.toastError(err, t('footprints.loadFailed'));
    }
  }

  /** Highlight the trail waiting for selection once it is drawn. */
  function selectPending() {
    const id = state.pendingSelectId;
    if (id && isActive() && trails.selectTrail(id)) state.pendingSelectId = null;
  }

  /** Fly to a trip and highlight it (after the view's reload draws it). */
  async function focusTrail(importId) {
    if (!ctx.store.get().me) return;
    const epoch = state.epoch;
    try {
      const trail = (await loadWholeTrips()).find(function (tr) { return tr.id === importId; });
      if (epoch !== state.epoch || !isActive()) return; // account switch or mode exit meanwhile
      if (!trail) return ctx.ui.toast(t('footprints.mine.notOnMap'), { type: 'warning' });
      state.pendingSelectId = importId;
      trails.fitPoints(extentPoints(trail)); // -> moveend -> reload if needed -> selectPending()
      selectPending(); // already drawn and the camera did not need to move
    } catch (err) {
      if (epoch === state.epoch) ctx.ui.toastError(err, t('footprints.loadFailed'));
    }
  }

  /** Show one trip (drawn even if it was hidden or out of scope), then fly to it. */
  function showTrail(userId, importId) {
    revealTrip(ctx.store, userId, importId);
    focusTrail(importId);
  }

  /** "Show on map" from the my-footprints panel. Problems are reported by a toast. */
  function showMine(importId) {
    const me = ctx.store.get().me;
    if (me) showTrail(me.id, importId);
  }

  function onMoveEnd() {
    if (!isActive()) return;
    selectPending();
    if (state.loading && needsReload(state.loadedArea, ctx.map.leaflet)) {
      // The view already left the area being loaded: drop that answer now.
      state.seq++;
      state.loading = false;
      state.loadedArea = null; // -> the debounced check below reloads
    }
    scheduleReload();
  }

  /** In RELOAD_DEBOUNCE_MS, reload the trails if the view still needs it (replaces a pending check). */
  function scheduleReload() {
    window.clearTimeout(state.reloadTimer);
    state.reloadTimer = window.setTimeout(function () {
      if (isActive() && needsReload(state.loadedArea, ctx.map.leaflet)) loadTrails();
    }, RELOAD_DEBOUNCE_MS);
  }

  /** Fly to a memory and open its visit popup (or a stand-alone one if its trail is not drawn). */
  function openMemory(m) {
    const leaflet = ctx.map.leaflet;
    if (!leaflet || !m) return;
    let opened = false;
    function open() {
      if (opened) return;
      opened = true;
      if (trails.openVisit(m.import_id, m.recorded_at, m.lat, m.lng)) return;
      L.popup({ className: 'fp-popup-wrap', maxWidth: 280 })
        .setLatLng([m.lat, m.lng])
        .setContent(visitPopupContent(ctx, m.user, m.import_title, { place_name: m.place_name, t: m.recorded_at, lng: m.lng }))
        .openOn(leaflet);
    }
    leaflet.once('moveend', open);
    window.setTimeout(open, POPUP_DELAY_MS);
    ctx.map.flyTo(m.lat, m.lng, Math.max(leaflet.getZoom(), 16));
  }

  function openImport() {
    openImportModal(ctx, {
      onImported: function (imp) {
        ctx.events.emit('data:changed', { kind: 'footprints' }); // drops the old trip list first
        showMine(imp.id); // draw it (whatever the bar was set to) and fly to it, wherever it is
      },
    });
  }

  // ---- mode ----------------------------------------------------------------
  function onEnter() {
    state.active = true;
    trails.attach();
    renderBar();
    // The map (or the user) may have moved while another mode was shown.
    if (state.stale || !state.loaded || positionMoved() || needsReload(state.loadedArea, ctx.map.leaflet)) loadTrails();
    memories.refresh();
  }

  function onExit() {
    state.active = false;
    state.epoch++;
    window.clearTimeout(state.reloadTimer);
    if (state.loading) {
      // Drop the in-flight load; reload on the next enter.
      state.seq++;
      state.loading = false;
      state.stale = true;
    }
    memories.cancel();
    details.close();
    trails.detach();
    if (ctx.map.leaflet) ctx.map.leaflet.closePopup();
    mine.close();
    ctx.ui.closePanel(memories.panelId);
  }

  ctx.map.registerMode({
    id: MODE,
    label: t('footprints.mode.label'),
    icon: '👣',
    accent: 'var(--accent-footprints)',
    onEnter: onEnter,
    onExit: onExit,
  });
  // "My footprints" and "Import" live in the account panel (ui.addAccountItem). Both
  // switch to Footprints first, so the trip they show or import lands on its map.
  const accountGroup = t('footprints.mode.label');
  ctx.ui.addAccountItem({
    id: 'footprints-mine', group: accountGroup, icon: '🗂', label: t('footprints.mine.entry'), order: 10,
    onClick: function () { ctx.map.setMode(MODE); mine.open(); },
  });
  ctx.ui.addAccountItem({
    id: 'footprints-import', group: accountGroup, icon: '⬆', label: t('footprints.import.entry'), order: 10,
    onClick: function () { ctx.map.setMode(MODE); openImport(); },
  });

  // ---- events ----------------------------------------------------------------
  ctx.events.on('session:changed', function () {
    state.seq++; // drop in-flight responses of the previous account
    state.epoch++;
    state.loading = false;
    state.loaded = false;
    state.trails = [];
    state.loadedArea = null;
    state.loadedPos = null;
    state.pendingSelectId = null;
    state.emptyHinted = false;
    state.whole = null;
    trails.setTrails([], trailFilter(ctx.store));
    details.invalidate();
    details.close();
    mine.close();
    memories.reset();
    renderBar();
    invalidate();
    if (isActive()) memories.refresh();
  });

  ctx.events.on('position:changed', function () {
    if (isActive()) memories.schedule();
    if (!state.loaded && !state.loading) return; // nothing loaded yet: the next load uses the new position
    if (!positionMoved()) return;
    // Friends' points near you changed: drop any in-flight answer now, reload after the debounce.
    // loadedArea = null also makes a moveend in between (follow mode re-centres) reload.
    state.seq++;
    state.loading = false;
    state.stale = true;
    state.loadedArea = null;
    window.clearTimeout(state.reloadTimer);
    if (!isActive()) return; // onEnter reloads (stale)
    scheduleReload();
  });

  ctx.events.on('data:changed', function (payload) {
    // A new or removed friend changes whose trails we may see.
    if (!payload || (payload.kind !== 'footprints' && payload.kind !== 'friends')) return;
    tripsChanged();
    invalidate();
  });

  ctx.store.subscribe(function (s, changed) {
    function has(key) { return changed.indexOf(key) >= 0; }
    const filterChanged = has(SCOPE_KEY) || has(TRAILS_KEY) || has(HIDDEN_USERS_KEY) || has(HIDDEN_TRIPS_KEY);
    if (filterChanged) trails.applyVisibility(trailFilter(ctx.store));
    if (filterChanged || has('friends') || has('me')) {
      renderBar();
      details.render();
    }
    if (has(TRAILS_KEY) && trailsOn(ctx.store)) invalidate(); // nothing was fetched while they were off
    if (has(SCOPE_KEY) || has(TRAILS_KEY)) {
      if (memoriesActive()) memories.refresh();
      else {
        memories.cancel();
        memories.hide();
        ctx.ui.closePanel(memories.panelId);
      }
    }
  });

  if (ctx.map.leaflet) {
    ctx.map.leaflet.on('moveend', onMoveEnd);
    ctx.map.leaflet.on('click', function (e) {
      if (e.handledByPick || !isActive()) return;
      trails.clearSelection(); // clicking empty map un-dims the other trails
    });
  }

  renderBar();
  bar.setStatus('ready');
}
