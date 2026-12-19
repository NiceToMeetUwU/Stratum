// main.js — boot sequence (SHARED FILE: call out changes in the PR).
//
// 1. i18n core dictionary   2. restore persisted state   3. map
// 4. ui shell               5. session (login, location simulator, role badge)
// 6. feature modules (each isolated: one failing feature never breaks the app)
// 7. initial mode           8. first position:changed so features load data

import { api } from './core/api.js';
import { store } from './core/store.js';
import { events } from './core/events.js';
import { map } from './core/map.js';
import { ui } from './core/ui.js';
import { i18n, t, registerMessages, getLang } from './core/i18n.js';
import { geo } from './core/geo.js';
import { dom } from './core/dom.js';
import { live } from './core/live.js';
import { coreMessages } from './i18n/core.js';

import * as session from './features/session/index.js';
import * as discover from './features/discover/index.js';
import * as chat from './features/chat/index.js';
import * as footprints from './features/footprints/index.js';
import * as capsules from './features/capsules/index.js';
import * as stamps from './features/stamps/index.js';
import * as onboarding from './features/onboarding/index.js';

// Default position = preset "tokyo_ookayama" (ARCHITECTURE §6), where most curated places are.
const DEFAULT_POSITION = { lat: 35.6074, lng: 139.6857 };
const DEFAULT_ZOOM = 15;
const DEFAULT_MODE = 'discover';

// Order matters only for FAB / mode switch ordering. Onboarding comes last: its tip
// slot goes at the end of the mode toolbar, after every feature's own bar.
const FEATURES = [
  ['discover', discover],
  ['chat', chat],
  ['footprints', footprints],
  ['capsules', capsules],
  ['stamps', stamps],
  ['onboarding', onboarding],
];

// session.init() runs (and emits the first session:changed) BEFORE the features'
// init(): features read store.me during init (ARCHITECTURE §5, "Boot order").
const ctx = { api, store, events, map, ui, t, i18n, geo, dom, live };

function isValidPosition(p) {
  return p && typeof p.lat === 'number' && typeof p.lng === 'number' && isFinite(p.lat) && isFinite(p.lng);
}

function pickInitialMode() {
  const stored = store.get().mode;
  if (map.hasMode(stored)) return stored;
  if (map.hasMode(DEFAULT_MODE)) return DEFAULT_MODE;
  return map.listModes()[0] || null;
}

async function boot() {
  registerMessages(coreMessages);
  store.restore();
  document.documentElement.lang = getLang();
  const mapEl = document.getElementById('map');
  if (mapEl) mapEl.setAttribute('aria-label', t('core.map.label'));
  store.set({ pickingLocation: false });
  if (!isValidPosition(store.get().position)) store.set({ position: DEFAULT_POSITION });

  map.init('map', { center: store.get().position, zoom: DEFAULT_ZOOM });
  ui.initShell();

  try {
    await session.init(ctx);
  } catch (err) {
    console.error('[boot] session failed', err);
    ui.toast(t('core.boot.sessionFailed'), { type: 'error' });
  }
  live.start(); // after the first session:changed: connects once someone is signed in
  // Handy for debugging in the browser console (not part of the public API): developer
  // accounts only (ARCHITECTURE §4 "Developer accounts").
  const me = store.get().me;
  if (me && me.is_developer) window.__stratum = ctx;

  FEATURES.forEach(function (entry) {
    const name = entry[0];
    function fail(err) {
      console.error('[boot] feature "' + name + '" failed', err);
      ui.toast(t('core.boot.featureFailed', { name: name }), { type: 'error' });
    }
    try {
      const result = entry[1].init(ctx);
      // init() may be async; its later failure is reported the same way.
      if (result && typeof result.then === 'function') result.catch(fail);
    } catch (err) {
      fail(err);
    }
  });

  const mode = pickInitialMode();
  if (mode) map.setMode(mode);
  else document.body.dataset.mode = DEFAULT_MODE;

  const pos = store.get().position;
  events.emit('position:changed', { lat: pos.lat, lng: pos.lng, source: 'init' });
  document.body.classList.remove('is-booting');
}

boot().catch(function (err) {
  console.error('[boot] fatal', err);
  document.body.classList.remove('is-booting');
});
