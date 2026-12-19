// features/onboarding — owned by the onboarding feature (docs/design/onboarding.md).
// A welcome sheet once per account (three cards: two modes, unlock on site, local or
// traveler) and one-time tips the first time the user meets a feature. Both can be
// replayed from the account panel ("Help").
//
// Files:  index.js    wiring: seen state, the tip queue, triggers, account entries
//         welcome.js  the welcome sheet
//         tips.js     the tip card
//         i18n.js     en / zh-TW / ja messages
//
// Seen state lives on the device only (no server work): store key `onboarding.seen`
// = {[recordId]: {v, welcome, tips: {id: true}}}. recordId is me.id for a real account
// and "demo" for every demo account, so a presenter switching demo accounts sees the
// sheet and each tip once per device. Demo accounts are told apart with
// GET /auth/demo-accounts (404 when demo login is off: every account is real).
//
// Triggers: other features never import this one. They emit `onboarding:moment {id}`
// when the user meets something (the area chat, a stamp area) and this feature decides
// whether to show a tip. The Footprints tip follows `mode:changed`.
//
// Spotlight: each card and tip rings the real UI it talks about and dims the rest a
// little (spotlight.js). Targets are found by shell ids (#mode-switch, #role-slot,
// #account-slot), core's FAB ids ([data-fab]) and data-onboarding-target attributes
// that features put on their own elements (ARCHITECTURE §5). Card 2 plays a small
// "walk in, it unlocks" simulation on the map (demo.js). The location simulator is a
// development tool, so the tutorial never mentions it.

import { registerOnboardingMessages } from './i18n.js';
import { openWelcome, WELCOME_PANEL } from './welcome.js';
import { createTipHost, TIP_IDS } from './tips.js';
import { createSpotlight } from './spotlight.js';
import { createDemoGem } from './demo.js';

const SEEN_KEY = 'onboarding.seen';
const VERSION = 1;              // raise to show the welcome sheet again after a big change
const DEMO_RECORD = 'demo';
const FIRST_DELAY_MS = 600;     // let the map draw behind the sheet
const RETRY_MS = 1000;          // another panel is open, or the app is still booting
const MAX_RETRIES = 30;

function byId(id) {
  return document.getElementById(id);
}

/** The real UI each tip is about (chat: its panel is already open, nothing to point at). */
const TIP_TARGETS = {
  footprints: function () { return [document.querySelector('[data-onboarding-target="footprintsScope"]')]; },
  stamps: function () { return [document.querySelector('[data-fab="stamps"]')]; },
};

export function init(ctx) {
  registerOnboardingMessages();
  const store = ctx.store;
  const t = ctx.t;
  store.persistKeys.add(SEEN_KEY);
  store.restore([SEEN_KEY]);

  const spotlight = createSpotlight(ctx);
  const demoGem = createDemoGem(ctx);
  const tips = createTipHost(ctx, function (id, el) {
    if (!id) { spotlight.clear(); return; }
    const targets = TIP_TARGETS[id];
    if (!targets) { spotlight.clear(); return; }
    spotlight.set({ targets: targets, exempt: function () { return [el]; } });
  });
  const state = {
    seq: 0,            // bumped on every account switch: stale demo lookups are dropped
    recordId: null,    // whose seen state applies (null until known)
    queue: [],         // tip ids waiting for the welcome sheet or another tip
    welcomeOpen: false,
    welcomePending: false,
    timer: null,
  };
  let demoIds = null; // Promise<string[] | null>, cached while it succeeds

  // ---- seen state -------------------------------------------------------------
  function record() {
    const all = store.get()[SEEN_KEY] || {};
    return (state.recordId && all[state.recordId]) || {};
  }

  function updateRecord(fn) {
    if (!state.recordId) return;
    const all = Object.assign({}, store.get()[SEEN_KEY] || {});
    const rec = Object.assign({ tips: {} }, all[state.recordId] || {});
    rec.tips = Object.assign({}, rec.tips || {});
    fn(rec);
    all[state.recordId] = rec;
    const partial = {};
    partial[SEEN_KEY] = all;
    store.set(partial);
  }

  function welcomeSeen() {
    const rec = record();
    return !!rec.welcome && rec.v === VERSION;
  }

  function tipSeen(id) {
    const rec = record();
    return !!(rec.tips && rec.tips[id]);
  }

  // ---- who is signed in -------------------------------------------------------
  function loadDemoIds() {
    if (!demoIds) {
      demoIds = ctx.api.get('/auth/demo-accounts').then(function (res) {
        return (res.accounts || []).map(function (u) { return u.id; });
      }).catch(function (err) {
        if (err && err.status === 404) return []; // demo login is off
        demoIds = null; // try again next time; meanwhile use the account's own record
        return null;
      });
    }
    return demoIds;
  }

  function identify() {
    const seq = ++state.seq;
    const me = store.get().me;
    state.recordId = null;
    state.queue = [];
    tips.hide();
    window.clearTimeout(state.timer);
    state.welcomePending = false;
    if (state.welcomeOpen) ctx.ui.closePanel(WELCOME_PANEL); // recordId is null: not marked as seen
    if (!me) return;
    loadDemoIds().then(function (ids) {
      const now = store.get().me;
      if (seq !== state.seq || !now || now.id !== me.id) return;
      state.recordId = ids && ids.indexOf(me.id) >= 0 ? DEMO_RECORD : me.id;
      if (!welcomeSeen()) scheduleWelcome();
      else flushQueue();
    });
  }

  // ---- welcome sheet ----------------------------------------------------------
  function scheduleWelcome() {
    const seq = state.seq;
    let tries = 0;
    state.welcomePending = true;
    function attempt() {
      if (seq !== state.seq) return;
      const busy = document.body.classList.contains('is-booting') || ctx.ui.currentPanel() || store.get().pickingLocation;
      if (busy && tries++ < MAX_RETRIES) {
        state.timer = window.setTimeout(attempt, RETRY_MS);
        return;
      }
      if (busy) { // the user is busy: try again on the next visit
        state.welcomePending = false;
        flushQueue();
        return;
      }
      showWelcome();
    }
    state.timer = window.setTimeout(attempt, FIRST_DELAY_MS);
  }

  function showWelcome() {
    window.clearTimeout(state.timer);
    state.welcomePending = false;
    tips.hide();
    const openedFor = state.recordId;
    state.welcomeOpen = true;
    openWelcome(ctx, onCard, function () {
      state.welcomeOpen = false;
      spotlight.clear();
      demoGem.hide();
      if (openedFor && openedFor === state.recordId) {
        updateRecord(function (rec) { rec.welcome = true; rec.v = VERSION; });
      }
      flushQueue();
    });
  }

  /** Point at what card `index` talks about: the modes, unlocking on site, your role. */
  function onCard(index, sheetEl) {
    demoGem.hide();
    if (index === 0) {
      spotlight.set({ targets: function () { return [byId('mode-switch')]; } });
    } else if (index === 1) {
      const stage = demoGem.show(sheetEl);
      spotlight.set({ targets: function () { return [stage]; } });
    } else {
      spotlight.set({ targets: function () { return [byId('role-slot'), byId('account-slot')]; } });
    }
  }

  // ---- tips -------------------------------------------------------------------
  function busyForTips() {
    return !state.recordId || state.welcomeOpen || state.welcomePending || !!tips.current();
  }

  function requestTip(id) {
    if (TIP_IDS.indexOf(id) < 0 || !store.get().me) return;
    if (state.recordId && tipSeen(id)) return;
    if (tips.current() === id) return;
    if (busyForTips()) {
      if (state.queue.indexOf(id) < 0) state.queue.push(id);
      return;
    }
    showTip(id);
  }

  function showTip(id) {
    updateRecord(function (rec) { rec.tips[id] = true; }); // shown once, even if never dismissed
    tips.show(id, flushQueue);
  }

  function flushQueue() {
    while (state.queue.length && !busyForTips()) {
      const id = state.queue.shift();
      if (!tipSeen(id)) showTip(id);
    }
  }

  // ---- triggers ---------------------------------------------------------------
  ctx.events.on('onboarding:moment', function (payload) {
    if (payload && payload.id) requestTip(payload.id);
  });
  ctx.events.on('mode:changed', function (payload) {
    tips.hide();
    if (payload && payload.mode === 'footprints') requestTip('footprints');
    flushQueue();
  });
  ctx.events.on('session:changed', identify);

  // ---- account panel: Help ----------------------------------------------------
  const group = t('onboarding.help.group');
  ctx.ui.addAccountItem({
    id: 'onboarding-replay', group: group, icon: '❓', label: t('onboarding.help.replay'), order: 90,
    onClick: showWelcome,
  });
  ctx.ui.addAccountItem({
    id: 'onboarding-tips', group: group, icon: '💡', label: t('onboarding.help.resetTips'), order: 91,
    onClick: function () {
      updateRecord(function (rec) { rec.tips = {}; });
      ctx.ui.toast(t('onboarding.help.tipsReset'), { type: 'success' });
    },
  });

  identify();
}
