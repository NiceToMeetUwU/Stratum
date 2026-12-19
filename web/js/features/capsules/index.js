// features/capsules — owned by the capsules feature.
// Time capsules: location-locked notes for yourself / friends, with comments and reactions.
// The layer lives inside the footprints mode (we do NOT register a mode of our own).
//
// Files:  index.js   state, data loading, event wiring (this file)
//         markers.js pins + unlock-radius circles
//         detail.js  capsule panel (locked / unlocked views, reactions, comments, delete)
//         list.js    "💌 n" toolbar chip + list panel
//         form.js    create form with live radius preview + map pick
//         util.js    shared helpers / constants
//         i18n.js    en, zh-TW and ja strings ("capsules." keys)
//
// Async rules: every list load carries a sequence number (state.seq). Anything that
// changes the inputs (position, account, mode) bumps it IMMEDIATELY, so a response for
// an old position / account / mode is dropped even while the debounced reload waits.
// When a loaded capsule is on site but still time-locked (lock_reason 'not_yet'), a
// timer reloads the list right after its open_at, so it unlocks in front of the user.
//
// Unlock on site (ARCHITECTURE §1): someone else's capsule comes with an approximate circle
// (approx_radius_m) until the user is on site (inside that circle or its unlock radius) or
// has opened it before. Every position change reloads the list (debounced), so it opens as
// soon as the user walks into the circle. Do not add a minimum-move threshold: unlock radii
// can be as small as 50 m.

import { registerCapsuleMessages } from './i18n.js';
import { createMarkers } from './markers.js';
import { createDetail } from './detail.js';
import { createList } from './list.js';
import { createForm } from './form.js';
import { PANEL_IDS, SCOPE_KEY, inScope, isApprox, scopeOf } from './util.js';

const MODE = 'footprints';
const POSITION_DEBOUNCE_MS = 400;
const MAX_UNLOCK_TOASTS = 3;
const SPOT_ZOOM = 16;               // "show on map": exact spot
const APPROX_ZOOM = 15;             // "show on map": the whole approximate circle
const MAX_TIMEOUT_MS = 2147483647;  // setTimeout's limit (2^31 - 1); longer delays fire at once
const OPEN_GRACE_MS = 1500;         // reload a moment after open_at so the server agrees it is open
const OPEN_RETRY_MS = 10000;        // open_at passed but the server still said not_yet (clock skew)
const OPEN_RETRY_FAILED_MS = 60000; // ...or the last load failed

export function init(ctx) {
  registerCapsuleMessages();

  const state = {
    active: false,     // footprints mode is on
    capsules: [],      // last CapsuleSummary[] (nearest first)
    loadedFor: null,   // user id the list belongs to (null = nothing loaded yet)
    seq: 0,            // newest request id; older responses are dropped
    failed: false,     // last load failed (avoid repeating the same error toast)
    timer: null,       // debounced reload after a position change
    openTimer: null,   // reload when the earliest time-locked capsule opens
    announceStrangers: false, // toast how many strangers' capsules the next load found
  };

  // Small facade the sub-modules use to talk back to the controller.
  const feature = {
    ctx: ctx,
    position: function () { return ctx.store.get().position; },
    openCapsule: function (id) { return detail.open(id); },
    openCreate: function () { form.open(); },
    showOnMap: function (c) {
      const zoom = isApprox(c) ? APPROX_ZOOM : Math.max(SPOT_ZOOM, ctx.map.leaflet.getZoom());
      ctx.map.flyTo(c.lat, c.lng, zoom);
    },
    notifyChanged: function () { ctx.events.emit('data:changed', { kind: 'capsules' }); },
    patchSummary: patchSummary,
  };

  const markers = createMarkers(feature);
  const detail = createDetail(feature);
  const list = createList(feature);
  const form = createForm(feature);

  ctx.ui.addFab({
    id: 'capsule-create',
    icon: '✍️',
    label: ctx.t('capsules.fab'),
    modes: [MODE],
    onClick: function () { form.open(); },
  });

  // ---- data ----------------------------------------------------------------

  /** Drop any in-flight list response: its inputs (position / account / mode) are outdated. */
  function invalidate() {
    state.seq++;
  }

  async function refresh() {
    const s = ctx.store.get();
    if (!state.active || !s.me || !s.position) return;
    window.clearTimeout(state.timer); // this load supersedes a pending debounced one
    const seq = ++state.seq;
    const userId = s.me.id;
    const scope = scopeOf(s); // a scope change bumps state.seq, so this answer matches it
    try {
      const params = { lat: s.position.lat, lng: s.position.lng };
      if (scope === 'all') params.include_public = 'true';
      const res = await ctx.api.get('/capsules', params);
      if (seq !== state.seq || !state.active) return;
      // Only compare against a list of the same user: no toasts on the first load.
      const prev = state.loadedFor === userId ? state.capsules : null;
      // Narrowed once, here: pins, list, count, unlock toasts and the open timer all agree.
      state.capsules = (res.capsules || []).filter(function (c) { return inScope(c, scope); });
      state.loadedFor = userId;
      state.failed = false;
      render();
      if (prev) toastNewUnlocks(prev, state.capsules);
      if (state.announceStrangers) toastStrangers();
      detail.syncWith(state.capsules);
      armOpenTimer();
    } catch (err) {
      if (seq !== state.seq) return;
      if (!state.failed) ctx.ui.toastError(err, ctx.t('capsules.loadFailed'));
      state.failed = true;
      armOpenTimer();
    }
  }

  /** After the Footprints bar switched to "All": say how many strangers' capsules it added. */
  function toastStrangers() {
    state.announceStrangers = false;
    const n = state.capsules.filter(function (c) { return c.relation === 'stranger'; }).length;
    ctx.ui.toast(n ? ctx.t('capsules.strangers.found', { n: n }) : ctx.t('capsules.strangers.none'),
      { icon: '🌐', duration: 4000 });
  }

  function scheduleRefresh() {
    invalidate(); // the position changed: a response for the old one must not land
    window.clearTimeout(state.timer);
    state.timer = window.setTimeout(refresh, POSITION_DEBOUNCE_MS);
  }

  // ---- open-time timer -------------------------------------------------------

  /** Earliest open_at (ms) among loaded capsules that are on site but still time-locked. */
  function nextOpenTime() {
    let next = null;
    state.capsules.forEach(function (c) {
      if (c.lock_reason !== 'not_yet' || !c.open_at) return;
      const at = new Date(c.open_at).getTime();
      if (!isNaN(at) && (next === null || at < next)) next = at;
    });
    return next;
  }

  /** (Re-)arm the reload for the next capsule to open. Called after every load. */
  function armOpenTimer() {
    clearOpenTimer();
    if (!state.active) return;
    const openAt = nextOpenTime();
    if (openAt === null) return;
    let delay = openAt - Date.now() + OPEN_GRACE_MS;
    if (delay <= OPEN_GRACE_MS) {
      // Already past open_at on our clock, yet the server still said not_yet (or the load failed):
      // retry calmly instead of spinning.
      delay = state.failed ? OPEN_RETRY_FAILED_MS : OPEN_RETRY_MS;
    }
    // Delays beyond the limit fire early: refresh() then simply re-arms for the remainder.
    state.openTimer = window.setTimeout(function () {
      state.openTimer = null;
      refresh();
    }, Math.min(delay, MAX_TIMEOUT_MS));
  }

  function clearOpenTimer() {
    if (state.openTimer !== null) window.clearTimeout(state.openTimer);
    state.openTimer = null;
  }

  function render() {
    markers.render(state.capsules);
    list.update(state.capsules);
  }

  /** Local update after a reaction / comment, so the list stays consistent without a refetch. */
  function patchSummary(id, partial) {
    state.capsules.forEach(function (c) {
      if (c.id === id) Object.assign(c, partial);
    });
    list.update(state.capsules);
  }

  function toastNewUnlocks(prev, next) {
    const previous = {};
    prev.forEach(function (c) { previous[c.id] = c; });
    const unlocked = next.filter(function (c) {
      return c.is_unlocked && previous[c.id] && !previous[c.id].is_unlocked;
    });
    unlocked
      .slice(0, MAX_UNLOCK_TOASTS)
      .forEach(function (c) { toastUnlock(c, previous[c.id].lock_reason === 'not_yet'); });
    // On site (exact spot revealed) but not opened yet, i.e. still time-locked: a softer nudge.
    next
      .filter(function (c) { return !c.is_unlocked && previous[c.id] && isApprox(previous[c.id]) && !isApprox(c); })
      .slice(0, Math.max(0, MAX_UNLOCK_TOASTS - unlocked.length))
      .forEach(toastRevealed);
  }

  function toastRevealed(c) {
    const el = ctx.ui.toast(ctx.t('capsules.approx.revealed', { title: c.title }), { icon: '🧭', duration: 5000 });
    el.classList.add('capsule-unlock-toast');
    el.addEventListener('click', function () {
      feature.showOnMap(c);
      detail.open(c.id);
    });
  }

  /** `byTime`: the user was already here and the capsule just reached its open_at. */
  function toastUnlock(c, byTime) {
    let msg;
    if (byTime) {
      msg = c.is_mine
        ? ctx.t('capsules.openedMine', { title: c.title })
        : ctx.t('capsules.opened', { name: c.user.display_name, title: c.title });
    } else {
      msg = c.is_mine
        ? ctx.t('capsules.unlockedMine', { title: c.title })
        : ctx.t('capsules.unlocked', { name: c.user.display_name, title: c.title });
    }
    const el = ctx.ui.toast(msg, { type: 'success', icon: '💌', duration: 6000 });
    el.classList.add('capsule-unlock-toast');
    el.addEventListener('click', function () { detail.open(c.id); }); // tap the toast to read it
  }

  /** Drop in-flight responses and stop the pending reload and open-time timers. */
  function stopPending() {
    invalidate();
    window.clearTimeout(state.timer);
    clearOpenTimer();
  }

  function resetData() {
    stopPending();
    state.capsules = [];
    state.loadedFor = null;
    state.failed = false;
    render();
  }

  // ---- mode ----------------------------------------------------------------

  function activate() {
    if (state.active) return;
    state.active = true;
    markers.show();
    list.mount();
    refresh();
  }

  function deactivate() {
    if (!state.active) return;
    state.active = false;
    stopPending(); // a response landing after we left the mode must not render
    markers.hide();
    list.unmount();
    ctx.ui.closePanel(PANEL_IDS.detail);
    ctx.ui.closePanel(PANEL_IDS.create);
  }

  // ---- events --------------------------------------------------------------

  ctx.events.on('mode:changed', function (e) {
    if (e && e.mode === MODE) activate();
    else deactivate();
  });
  ctx.events.on('position:changed', function (e) {
    form.onPositionChanged(e);
    detail.onPositionChanged();
    if (state.active) scheduleRefresh();
    else invalidate();
  });
  ctx.events.on('session:changed', function () {
    detail.close();
    form.close();
    resetData();
    refresh();
  });
  ctx.events.on('data:changed', function (e) {
    if (e && e.kind === 'capsules') refresh();
    else if (e && e.kind === 'friends') { invalidate(); refresh(); } // friends' capsules came or went
  });
  ctx.store.subscribe(function (s, changed) {
    if (changed.indexOf(SCOPE_KEY) < 0) return;
    state.announceStrangers = scopeOf(s) === 'all' && state.active;
    invalidate(); // a list loaded with the old scope must not land
    state.loadedFor = null; // a different list, not new unlocks: no "unlocked" toasts
    refresh();
  });

  // In case the footprints mode was already active before we initialised.
  if (ctx.map.getMode() === MODE) activate();
}
