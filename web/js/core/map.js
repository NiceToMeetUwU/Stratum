// core/map.js — the full-screen Leaflet map, map modes and location picking.
//
//   map.leaflet                          L.Map instance (after init)
//   map.registerMode({id, label, icon, accent, onEnter(), onExit()})
//   map.setMode(id)                      onExit(prev) → onEnter(next), emits mode:changed
//   map.layer(name)                      named L.layerGroup (NOT auto-added; features add/remove it)
//   map.flyTo(lat, lng, zoom?)
//   map.startPick(promptText)            Promise<{lat,lng}|null>, also emits map:pick
//
// Plain map clicks never move the user. Features listening to the Leaflet
// 'click' event should ignore events where `e.handledByPick` is true.

import { store } from './store.js';
import { events } from './events.js';
import { h, clear, qs } from './dom.js';
import { t } from './i18n.js';

// Basemap: Esri "Light Gray Canvas" — a deliberately quiet map (muted colours, few
// labels, English/romanized names, no POI icons) so our own pins stand out. Base and
// labels are separate tile sets: labels sit in their own pane above route lines and
// below markers. No API key needed for prototype use; before production get an ArcGIS
// key (or move to MapTiler / self-hosted vector tiles) — see docs/ROADMAP.md.
const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/';
const BASEMAP = {
  base: ESRI + 'World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}',
  labels: ESRI + 'World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}',
  maxNativeZoom: 16, // Esri canvas tiles stop at z16; Leaflet upscales beyond that
  maxZoom: 19,
  attribution: 'Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors',
};

/** Touch-first devices pinch to zoom, so the +/- buttons are only clutter there. */
function isCoarsePointer() {
  return window.matchMedia && window.matchMedia('(pointer: coarse)').matches;
}

const modes = new Map(); // id -> mode definition (insertion order = switch order)
const layers = new Map(); // name -> L.LayerGroup
let currentMode = null;
let pickState = null; // {resolve, banner} while startPick() is pending

function prefersReducedMotion() {
  return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function safeCall(fn, label) {
  if (typeof fn !== 'function') return;
  try {
    fn();
  } catch (err) {
    console.error('[map] ' + label + ' failed', err);
  }
}

/** Create the Leaflet map inside #<elementId>. Call once from main.js. */
function init(elementId, opts) {
  const options = opts || {};
  const center = options.center || { lat: 35.6618, lng: 139.6675 };
  const leaflet = L.map(elementId, {
    zoomControl: false,
    center: [center.lat, center.lng],
    zoom: options.zoom || 15,
    worldCopyJump: true,
  });
  if (!isCoarsePointer()) L.control.zoom({ position: 'bottomleft' }).addTo(leaflet);
  leaflet.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
  // className lets CSS filter only the base tiles (footprints mode), not overlays.
  L.tileLayer(BASEMAP.base, {
    attribution: BASEMAP.attribution,
    maxNativeZoom: BASEMAP.maxNativeZoom,
    maxZoom: BASEMAP.maxZoom,
    className: 'stratum-tiles',
  }).addTo(leaflet);
  leaflet.createPane('basemap-labels');
  leaflet.getPane('basemap-labels').style.zIndex = 450; // above overlays (400), below markers (600)
  leaflet.getPane('basemap-labels').style.pointerEvents = 'none';
  L.tileLayer(BASEMAP.labels, {
    pane: 'basemap-labels',
    maxNativeZoom: BASEMAP.maxNativeZoom,
    maxZoom: BASEMAP.maxZoom,
    className: 'stratum-tiles stratum-tiles--labels',
  }).addTo(leaflet);

  leaflet.on('click', onMapClick);
  document.addEventListener('keydown', onKeyDown);
  map.leaflet = leaflet;
  renderSwitch();
  return leaflet;
}

// ---- modes ---------------------------------------------------------------

function registerMode(def) {
  if (!def || !def.id) throw new Error('registerMode: id is required');
  if (modes.has(def.id)) console.warn('[map] mode "' + def.id + '" re-registered');
  modes.set(def.id, def);
  renderSwitch();
}

function hasMode(id) {
  return modes.has(id);
}

function getMode() {
  return currentMode;
}

/** Ids of registered modes, in switch order. */
function listModes() {
  return Array.from(modes.keys());
}

function setMode(id) {
  if (!modes.has(id)) {
    console.warn('[map] unknown mode "' + id + '"');
    return false;
  }
  if (id === currentMode) return true;
  const prev = currentMode;
  cancelPick();
  if (prev && modes.has(prev)) safeCall(modes.get(prev).onExit, 'onExit(' + prev + ')');

  const def = modes.get(id);
  currentMode = id;
  document.body.dataset.mode = id;
  // Optional per-mode accent override; otherwise CSS picks it via body[data-mode].
  if (def.accent) document.body.style.setProperty('--accent', def.accent);
  else document.body.style.removeProperty('--accent');
  store.set({ mode: id });

  safeCall(def.onEnter, 'onEnter(' + id + ')');
  events.emit('mode:changed', { mode: id, prev: prev });
  renderSwitch();
  return true;
}

/** Segmented control in the top bar. Hidden when fewer than 2 modes exist. */
function renderSwitch() {
  const el = qs('#mode-switch');
  if (!el) return;
  const list = Array.from(modes.values());
  clear(el);
  el.hidden = list.length < 2;
  el.setAttribute('aria-label', t('core.mode.switchLabel'));
  list.forEach(function (def) {
    const active = def.id === currentMode;
    el.appendChild(
      h(
        'button',
        {
          type: 'button',
          class: 'mode-switch-btn' + (active ? ' is-active' : ''),
          'aria-pressed': active ? 'true' : 'false',
          'aria-label': def.label || def.id,
          dataset: { mode: def.id },
          style: def.accent ? { '--mode-accent': def.accent } : null,
          'on:click': function () { setMode(def.id); },
        },
        h('span', { class: 'mode-switch-icon', 'aria-hidden': 'true' }, def.icon || ''),
        h('span', { class: 'mode-switch-label' }, def.label || def.id)
      )
    );
  });
}

// ---- layers & camera -----------------------------------------------------

function layer(name) {
  if (!layers.has(name)) layers.set(name, L.layerGroup());
  return layers.get(name);
}

function flyTo(lat, lng, zoom) {
  if (!map.leaflet) return;
  const z = zoom || map.leaflet.getZoom();
  if (prefersReducedMotion()) map.leaflet.setView([lat, lng], z, { animate: false });
  else map.leaflet.flyTo([lat, lng], z, { duration: 1.0 });
}

// ---- location picking ----------------------------------------------------

function startPick(promptText) {
  cancelPick(); // only one pick at a time; the older one resolves null
  return new Promise(function (resolve) {
    const banner = h(
      'div',
      { class: 'pick-banner', role: 'status' },
      h('span', { class: 'pick-banner-icon', 'aria-hidden': 'true' }, '📍'),
      h('span', { class: 'pick-banner-text' }, promptText || t('core.pick.default')),
      h(
        'button',
        { type: 'button', class: 'btn btn--sm pick-banner-cancel', 'on:click': function () { finishPick(null); } },
        t('core.cancel')
      )
    );
    const host = qs('#pick-host') || document.body;
    host.appendChild(banner);
    if (map.leaflet) map.leaflet.getContainer().classList.add('is-picking');
    document.body.classList.add('is-picking');
    pickState = { resolve: resolve, banner: banner };
    store.set({ pickingLocation: true });
  });
}

function finishPick(result) {
  if (!pickState) return;
  const state = pickState;
  pickState = null;
  state.banner.remove();
  if (map.leaflet) map.leaflet.getContainer().classList.remove('is-picking');
  document.body.classList.remove('is-picking');
  store.set({ pickingLocation: false });
  if (result) events.emit('map:pick', result);
  state.resolve(result);
}

function cancelPick() {
  finishPick(null);
}

function onMapClick(e) {
  if (!pickState) return;
  e.handledByPick = true; // same event object is passed to later listeners
  finishPick({ lat: e.latlng.lat, lng: e.latlng.lng });
}

function onKeyDown(e) {
  if (e.key === 'Escape' && pickState) {
    e.preventDefault(); // ui.js skips Escape events that were already handled
    finishPick(null);
  }
}

export const map = {
  leaflet: null,
  init,
  registerMode,
  setMode,
  getMode,
  hasMode,
  listModes,
  layer,
  flyTo,
  startPick,
  cancelPick,
};
export default map;
