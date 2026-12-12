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
//         i18n.js    zh-TW + en strings ("capsules." keys)

import { registerCapsuleMessages } from './i18n.js';
import { createMarkers } from './markers.js';
import { createDetail } from './detail.js';
import { createList } from './list.js';
import { createForm } from './form.js';
import { PANEL_IDS } from './util.js';

const MODE = 'footprints';
const POSITION_DEBOUNCE_MS = 400;
const MAX_UNLOCK_TOASTS = 3;

export function init(ctx) {
  registerCapsuleMessages();

  const state = {
    active: false,     // footprints mode is on
    capsules: [],      // last CapsuleSummary[] (nearest first)
    loadedFor: null,   // user id the list belongs to (null = nothing loaded yet)
    seq: 0,            // newest request id; older responses are dropped
    failed: false,     // last load failed (avoid repeating the same error toast)
    timer: null,
  };

  // Small facade the sub-modules use to talk back to the controller.
  const feature = {
    ctx: ctx,
    position: function () { return ctx.store.get().position; },
    openCapsule: function (id) { return detail.open(id); },
    openCreate: function () { form.open(); },
    showOnMap: function (c) { ctx.map.flyTo(c.lat, c.lng, Math.max(16, ctx.map.leaflet.getZoom())); },
    notifyChanged: function () { ctx.events.emit('data:changed', { kind: 'capsules' }); },
    patchSummary: patchSummary,
  };

  const markers = createMarkers(feature);
  const detail = createDetail(feature);
  const list = createList(feature);
  const form = createForm(feature);

  ctx.ui.addFab({
    id: 'capsule-create',
    icon: '✉️',
    label: ctx.t('capsules.fab'),
    modes: [MODE],
    onClick: function () { form.open(); },
  });

  // ---- data ----------------------------------------------------------------

  async function refresh() {
    const s = ctx.store.get();
    if (!state.active || !s.token || !s.me || !s.position) return;
    const seq = ++state.seq;
    const userId = s.me.id;
    try {
      const res = await ctx.api.get('/capsules', { lat: s.position.lat, lng: s.position.lng });
      if (seq !== state.seq || !state.active) return;
      // Only compare against a list of the same user: no toasts on the first load.
      const prev = state.loadedFor === userId ? state.capsules : null;
      state.capsules = res.capsules || [];
      state.loadedFor = userId;
      state.failed = false;
      render();
      if (prev) toastNewUnlocks(prev, state.capsules);
      detail.syncWith(state.capsules);
    } catch (err) {
      if (seq !== state.seq) return;
      if (!state.failed) ctx.ui.toastError(err, ctx.t('capsules.loadFailed'));
      state.failed = true;
    }
  }

  function scheduleRefresh() {
    window.clearTimeout(state.timer);
    state.timer = window.setTimeout(refresh, POSITION_DEBOUNCE_MS);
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
    const wasLocked = {};
    prev.forEach(function (c) { if (!c.is_unlocked) wasLocked[c.id] = true; });
    next
      .filter(function (c) { return c.is_unlocked && wasLocked[c.id]; })
      .slice(0, MAX_UNLOCK_TOASTS)
      .forEach(toastUnlock);
  }

  function toastUnlock(c) {
    const msg = c.is_mine
      ? ctx.t('capsules.unlockedMine', { title: c.title })
      : ctx.t('capsules.unlocked', { name: c.user.display_name, title: c.title });
    const el = ctx.ui.toast(msg, { type: 'success', icon: '💌', duration: 6000 });
    el.classList.add('capsule-unlock-toast');
    el.addEventListener('click', function () { detail.open(c.id); }); // tap the toast to read it
  }

  function resetData() {
    state.seq++; // drop in-flight responses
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
    window.clearTimeout(state.timer);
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
    if (state.active) scheduleRefresh();
  });
  ctx.events.on('session:changed', function () {
    detail.close();
    form.close();
    resetData();
    refresh();
  });
  ctx.events.on('data:changed', function (e) {
    if (e && e.kind === 'capsules') refresh();
  });

  // In case the footprints mode was already active before we initialised.
  if (ctx.map.getMode() === MODE) activate();
}
