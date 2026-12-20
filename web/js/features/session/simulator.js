// features/session/simulator.js — the location simulator dock, for every account
// (ARCHITECTURE §5 "Session (position)"): teleport spots from /presets, live real GPS,
// "tap map to move", and a 4-direction walking pad (arrow keys work too while the dock
// is open and nothing else has focus).
//
// Live location: "Use real location" starts navigator.geolocation.watchPosition and
// the dot follows the device until the user stops it or moves another way (teleport,
// step, tap). Fixes closer than LIVE_MIN_MOVE_M to the last applied one are skipped,
// so GPS jitter does not refetch the map every second. Normal accounts start with live
// location on (options.liveAtBoot); developer accounts start where they left off.

import { setPosition } from './position.js';

const NUDGE_M = 60;
const LIVE_MIN_MOVE_M = 10;
const KEY_OPEN = 'session.simOpen';
const KEY_TAP = 'session.tapToMove';

const DIRECTIONS = {
  north: { key: 'ArrowUp', icon: '↑', dn: 1, de: 0 },
  west: { key: 'ArrowLeft', icon: '←', dn: 0, de: -1 },
  east: { key: 'ArrowRight', icon: '→', dn: 0, de: 1 },
  south: { key: 'ArrowDown', icon: '↓', dn: -1, de: 0 },
};

export function createSimulator(ctx, options) {
  const liveAtBoot = !!(options && options.liveAtBoot);
  const store = ctx.store;
  const h = ctx.dom.h;
  const t = ctx.t;
  const leaflet = ctx.map.leaflet;
  const mapEl = leaflet.getContainer();

  // Remember dock state between visits.
  store.persistKeys.add(KEY_OPEN);
  store.persistKeys.add(KEY_TAP);
  store.restore([KEY_OPEN, KEY_TAP]);
  if (store.get()[KEY_OPEN] === undefined) {
    // First visit: open on desktop (discoverable), collapsed on phones (space).
    const partial = {};
    partial[KEY_OPEN] = !!(window.matchMedia && window.matchMedia('(min-width: 900px)').matches);
    store.set(partial);
  }

  // ---- controls ----
  const presetSelect = h(
    'select',
    { class: 'select select--sm', id: 'sim-preset', 'on:change': onPresetChange },
    h('option', { value: '' }, t('session.sim.presetPlaceholder'))
  );
  const gpsBtn = h('button', { type: 'button', class: 'btn btn--sm btn--ghost sim-gps', 'aria-pressed': 'false', 'on:click': toggleLive }, t('session.sim.gps'));
  const tapToggle = h('input', {
    type: 'checkbox',
    class: 'switch-input',
    checked: !!store.get()[KEY_TAP],
    'on:change': function () { setTapToMove(tapToggle.checked); },
  });
  const coordsEl = h('p', { class: 'sim-coords' });

  const body = h(
    'div',
    { class: 'sim-dock-body', id: 'sim-dock-body' },
    h('label', { class: 'field field--compact', for: 'sim-preset' }, h('span', { class: 'field-label' }, t('session.sim.preset')), presetSelect),
    h('div', { class: 'sim-row' },
      gpsBtn,
      h('label', { class: 'switch' }, tapToggle, h('span', { class: 'switch-track', 'aria-hidden': 'true' }), h('span', { class: 'switch-label' }, t('session.sim.tapToMove')))
    ),
    h('div', { class: 'sim-row sim-row--nudge' }, buildNudgePad(), h('div', { class: 'sim-meta' }, coordsEl, h('p', { class: 'sim-hint' }, t('session.sim.keysHint'))))
  );
  const toggleBtn = h(
    'button',
    { type: 'button', class: 'sim-dock-toggle', 'aria-controls': 'sim-dock-body', 'on:click': function () { setOpen(!isOpen()); } },
    h('span', { class: 'sim-dock-title' }, t('session.sim.title')),
    h('span', { class: 'sim-dock-chevron', 'aria-hidden': 'true' }, '▴')
  );
  const dock = h('section', { class: 'sim-dock', 'aria-label': t('session.sim.title') }, toggleBtn, body);
  const hostEl = ctx.dom.qs('#sim-dock') || document.body;
  hostEl.appendChild(dock);

  function buildNudgePad() {
    const pad = h('div', { class: 'sim-nudge', role: 'group', 'aria-label': t('session.sim.nudge'), title: t('session.sim.nudge') });
    Object.keys(DIRECTIONS).forEach(function (name) {
      const d = DIRECTIONS[name];
      pad.appendChild(h('button', {
        type: 'button',
        class: 'sim-nudge-btn sim-nudge-btn--' + name,
        'aria-label': t('session.sim.' + name),
        'on:click': function () { nudge(d); },
      }, d.icon));
    });
    pad.appendChild(h('span', { class: 'sim-nudge-center', 'aria-hidden': 'true' }));
    return pad;
  }

  // ---- state ----
  function isOpen() {
    return !!store.get()[KEY_OPEN];
  }

  function setOpen(open) {
    const partial = {};
    partial[KEY_OPEN] = open;
    store.set(partial);
    renderOpen();
  }

  function renderOpen() {
    const open = isOpen();
    dock.classList.toggle('is-open', open);
    // session.css moves Leaflet's zoom control out from under the open dock.
    document.body.classList.toggle('has-sim-dock-open', open);
    body.hidden = !open;
    toggleBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  function setTapToMove(on) {
    const partial = {};
    partial[KEY_TAP] = on;
    store.set(partial);
    mapEl.classList.toggle('is-tap-move', on);
  }

  function renderCoords() {
    const s = store.get();
    const p = s.position;
    if (!p) return;
    const area = s.context && s.context.area_label ? ' · ' + s.context.area_label : '';
    coordsEl.textContent = p.lat.toFixed(5) + ', ' + p.lng.toFixed(5) + area;
  }

  // ---- actions ----
  function nudge(d) {
    const next = ctx.geo.offsetM(store.get().position, d.dn * NUDGE_M, d.de * NUDGE_M);
    setPosition(ctx, next.lat, next.lng, 'nudge');
  }

  let presets = [];
  function loadPresets() {
    ctx.api.get('/presets').then(function (res) {
      presets = res.presets || [];
      presets.forEach(function (p) {
        presetSelect.appendChild(h('option', { value: p.id }, p.label));
      });
    }).catch(function (err) {
      ctx.ui.toastError(err, t('session.sim.presetsFailed'));
    });
  }

  function onPresetChange() {
    const preset = presets.filter(function (p) { return p.id === presetSelect.value; })[0];
    if (!preset) return;
    setPosition(ctx, preset.lat, preset.lng, 'preset', { fly: true, zoom: 15 });
    ctx.ui.toast(t('session.sim.movedTo', { label: preset.label }), { icon: '📍' });
    presetSelect.value = ''; // the select is an action, not a state
  }

  // ---- live location ------------------------------------------------------------
  // watchId is set while live; lastFix is the last position applied from GPS.
  // atBoot: live location started by itself at boot (normal accounts), so its failures
  // read as "where you are" messages rather than as answers to a button press.
  let watchId = null;
  let lastFix = null;
  let atBoot = false;
  let warned = false; // one "no signal yet" toast per boot start

  function toggleLive() {
    if (watchId !== null) stopLive();
    else startLive(false);
  }

  function startLive(fromBoot) {
    atBoot = fromBoot;
    if (!navigator.geolocation) {
      ctx.ui.toast(t(fromBoot ? 'session.device.unsupported' : 'session.sim.gpsUnsupported'), { type: 'warning' });
      return;
    }
    lastFix = null;
    renderGpsBtn('locating');
    watchId = navigator.geolocation.watchPosition(onFix, onGpsError,
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 5000 });
  }

  function stopLive() {
    if (watchId !== null) navigator.geolocation.clearWatch(watchId);
    watchId = null;
    lastFix = null;
    renderGpsBtn('off');
  }

  function onFix(pos) {
    if (watchId === null) return; // a fix that raced stopLive()
    const here = { lat: pos.coords.latitude, lng: pos.coords.longitude };
    const first = !lastFix;
    if (!first && ctx.geo.distanceM(lastFix, here) < LIVE_MIN_MOVE_M) return;
    lastFix = here;
    atBoot = false;
    renderGpsBtn('live');
    // The first fix flies there; later ones just move the dot (the camera follows
    // when follow mode is on, see position.js).
    setPosition(ctx, here.lat, here.lng, 'gps', first ? { fly: true, zoom: 16 } : null);
  }

  function onGpsError(err) {
    if (watchId === null) return;
    // Denied or unavailable: stop. A timeout just means no new fix yet: keep watching.
    if (err.code === err.TIMEOUT && lastFix) return;
    if (atBoot) {
      // Started by itself: a denied permission stops with one gentle toast; anything else
      // keeps watching (it may recover), said once.
      if (err.code === err.PERMISSION_DENIED) {
        stopLive();
        ctx.ui.toast(t('session.device.denied'), { type: 'warning' });
      } else if (!warned && err.code !== err.TIMEOUT) {
        warned = true;
        ctx.ui.toast(t('session.device.unavailable'), { type: 'warning' });
      }
      return;
    }
    stopLive();
    ctx.ui.toast(t('session.sim.gpsFailed', { msg: err.message }), { type: 'error' });
  }

  /** state: 'off' | 'locating' | 'live' */
  function renderGpsBtn(state) {
    gpsBtn.textContent = state === 'off' ? t('session.sim.gps')
      : state === 'locating' ? t('session.sim.gpsLocating') : t('session.sim.gpsLive');
    gpsBtn.classList.toggle('is-live', state !== 'off');
    gpsBtn.setAttribute('aria-pressed', state === 'off' ? 'false' : 'true');
    gpsBtn.title = state === 'off' ? '' : t('session.sim.gpsStop');
  }

  // Moving another way (preset, nudge, tap) ends live mode: the user took over. 'init'
  // is main.js announcing the starting position once every feature is up, not a move.
  ctx.events.on('position:changed', function (payload) {
    if (payload && (payload.source === 'gps' || payload.source === 'init')) return;
    if (watchId !== null) stopLive();
  });

  // Map tap → move (only when toggled on, and never while picking a location).
  leaflet.on('click', function (e) {
    if (!store.get()[KEY_TAP] || e.handledByPick || store.get().pickingLocation) return;
    setPosition(ctx, e.latlng.lat, e.latlng.lng, 'tap');
  });

  // Arrow keys: capture phase so Leaflet's own keyboard panning doesn't also fire.
  function arrowKeysAllowed(el) {
    if (!el || el === document.body || el === document.documentElement) return true;
    if (el.closest('input, textarea, select, [contenteditable], .panel, .modal, [role="radiogroup"]')) return false;
    return mapEl.contains(el) || dock.contains(el);
  }
  document.addEventListener('keydown', function (e) {
    if (!isOpen() || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (!arrowKeysAllowed(document.activeElement)) return;
    const name = Object.keys(DIRECTIONS).filter(function (k) { return DIRECTIONS[k].key === e.key; })[0];
    if (!name) return;
    e.preventDefault();
    e.stopPropagation();
    nudge(DIRECTIONS[name]);
  }, true);

  store.subscribe(function (state, changed) {
    if (changed.indexOf('position') >= 0 || changed.indexOf('context') >= 0) renderCoords();
  });

  renderOpen();
  setTapToMove(!!store.get()[KEY_TAP]);
  renderCoords();
  loadPresets();
  if (liveAtBoot) startLive(true);
}
