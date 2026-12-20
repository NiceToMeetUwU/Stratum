// features/stamps — owned by the stamps feature.
// Stamp collection (docs/API.md "stamps"): every stamp area hides up to six stamps at
// its best-loved places; walking within 150 m of one collects it, and collecting all
// of an area earns its gold badge.
//
// Files:  index.js  wiring: the stamp button, position checks, panels, account entry
//         view.js   DOM builders: area card, overview, progress bar, badge, collect animation
//         art.js    the stamp artwork (SVG): station-style stamps in each area's ink, the gold seal
//         i18n.js   en / zh-TW / ja messages
//
// The stamp button is a FAB (ui.addFab, every mode) kept at the bottom of the FAB
// column (bottom right) by CSS order, so it moves with the column when a panel opens
// and never covers the location simulator. It only shows while the position is in a
// stamp area: `area` of the last POST /stamps/check.
//
// Checks: the server decides what is collected from the position we send. A check
// runs CHECK_DELAY_MS after the position settles, when it moved MIN_MOVE_M or more
// since the last check (or at once after a session switch / data change). One check
// runs at a time; a move during a check queues one more. A check is a write, so its
// collected stamps are always announced; only its `area` is dropped when the position
// changed meanwhile (posSeq), and everything is dropped after a session switch (epoch).

import { registerStampMessages } from './i18n.js';
import { areaCard, areaName, celebrate, overviewList, percentOf } from './view.js';

const FAB_ID = 'stamps';
const CARD_PANEL = 'stamps-area';
const OVERVIEW_PANEL = 'stamps-all';
const MIN_MOVE_M = 20;      // well below the 150 m collecting radius
const CHECK_DELAY_MS = 400; // let simulator nudges and map taps settle
const BUMP_MS = 700;
// The day's stamps are re-picked at 00:00 Japan time (UTC+9, no daylight saving):
// re-check a few seconds after it, so the badge and an open card show the new set.
const DAY_MS = 24 * 60 * 60 * 1000;
const JST_OFFSET_MS = 9 * 60 * 60 * 1000;
const MIDNIGHT_GRACE_MS = 5000;

export function init(ctx) {
  registerStampMessages();
  const t = ctx.t;
  const store = ctx.store;
  const h = ctx.dom.h;

  const state = {
    epoch: 0,          // bumped on session:changed: every response of the old account is dropped
    posSeq: 0,         // bumped on every position change: a stale check's `area` is dropped
    running: 0,        // id of the check in flight (0 = none)
    pending: false,    // something changed during the running check: run once more
    force: false,      // check even if the position barely moved
    timer: null,
    lastChecked: null, // position of the last finished check (this account)
    area: null,        // StampArea the position is in, or null
    card: null,        // {areaId, panel}: the card opened from the stamp button, while open
    listSeq: 0,        // GET /stamps for the overview panel
  };
  let nextCheckId = 1;

  // ---- the stamp button ------------------------------------------------------------
  const fab = ctx.ui.addFab({
    id: FAB_ID,
    icon: '★',
    label: t('stamps.fab.label'),
    onClick: function () { if (state.area) openCard(state.area, true); },
  });
  fab.el.classList.add('stamps-fab', 'stamps-fab--away');
  const fabLabel = ctx.dom.qs('.fab-label', fab.el);
  const fabBar = h('span', { class: 'stamps-fab-bar', 'aria-hidden': 'true' }, h('span', { class: 'stamps-fab-bar-fill' }));
  fab.el.appendChild(fabBar);

  function renderFab() {
    const area = state.area;
    fab.el.classList.toggle('stamps-fab--away', !area);
    if (!area) {
      fab.setBadge(null);
      return;
    }
    ctx.events.emit('onboarding:moment', { id: 'stamps' }); // first-time tip (features/onboarding)
    const name = areaName(t, area);
    const text = area.complete
      ? t('stamps.fab.complete', { area: name })
      : t('stamps.fab.progress', { area: name, n: area.collected_count, total: area.total, percent: percentOf(area) });
    fab.el.classList.toggle('stamps-fab--complete', area.complete);
    fab.el.setAttribute('aria-label', text);
    if (fabLabel) fabLabel.textContent = text;
    fabBar.firstChild.style.width = percentOf(area) + '%';
    fab.setBadge(area.complete ? null : area.collected_count + '/' + area.total);
  }

  function bump() {
    fab.el.classList.remove('stamps-fab--bump');
    void fab.el.offsetWidth; // restart the animation
    fab.el.classList.add('stamps-fab--bump');
    window.setTimeout(function () { fab.el.classList.remove('stamps-fab--bump'); }, BUMP_MS);
  }

  // ---- panels ------------------------------------------------------------------------
  /** The enlarged card of one area. fromFab: it follows the area the position is in. */
  function openCard(area, fromFab) {
    const panel = ctx.ui.openPanel({
      id: CARD_PANEL,
      title: t('stamps.card.title', { area: areaName(t, area) }),
      content: areaCard(ctx, area, overviewFromCard(area, fromFab)),
      onClose: function () { state.card = null; },
    });
    // After openPanel: it closes the previous card first, whose onClose clears state.card.
    state.card = fromFab ? { areaId: area.id, panel: panel } : null;
  }

  /**
   * Keep a card opened from the stamp button on the area the position is in: a new
   * stamp re-renders it, and moving into another area switches it to that one (title
   * and slots). Outside every area it keeps the last one. Cards opened from the
   * overview (state.card null) never move.
   */
  function followCard(area) {
    if (!area || !state.card) return;
    if (state.card.areaId !== area.id) {
      state.card.areaId = area.id;
      state.card.panel.setTitle(t('stamps.card.title', { area: areaName(t, area) }));
    }
    ctx.dom.clear(state.card.panel.body);
    state.card.panel.body.appendChild(areaCard(ctx, area, overviewFromCard(area, true)));
  }

  /** "All my stamps" from a card: the overview gets "← <card title>" back to that card. */
  function overviewFromCard(area, fromFab) {
    return function () {
      const back = {
        label: t('stamps.card.title', { area: areaName(t, area) }),
        // state.area is refreshed by every check: use it when it is still this area (new stamps).
        fn: function () { openCard(state.area && state.area.id === area.id ? state.area : area, fromFab); },
      };
      ctx.ui.openFrom(back, openOverview);
    };
  }

  function openOverview() {
    const panel = ctx.ui.openPanel({
      id: OVERVIEW_PANEL,
      title: t('stamps.overview.title'),
      content: h('p', { class: 'stamps-overview-status' }, t('stamps.overview.loading')),
      onClose: function () { state.listSeq++; },
    });
    const seq = ++state.listSeq; // after openPanel, which runs the previous overview's onClose
    ctx.api.get('/stamps').then(function (res) {
      if (seq !== state.listSeq) return;
      ctx.dom.clear(panel.body);
      panel.body.appendChild(overviewList(ctx, res.areas || [], function (area) {
        // The card gets "← <overview title>" back to this list.
        ctx.ui.openFrom({ label: t('stamps.overview.title'), fn: openOverview }, function () { openCard(area, false); });
      }));
    }).catch(function (err) {
      if (seq !== state.listSeq) return;
      console.error('[stamps] overview failed', err);
      ctx.dom.clear(panel.body);
      panel.body.appendChild(h('div', { class: 'stamps-overview-status' },
        h('p', null, t('stamps.overview.failed')),
        h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': openOverview }, t('stamps.overview.retry'))));
    });
  }

  ctx.ui.addAccountItem({
    id: 'stamps-mine', group: t('stamps.account.group'), icon: '★', label: t('stamps.account.entry'), order: 15,
    onClick: openOverview,
  });

  // ---- checks --------------------------------------------------------------------------
  function schedule(force) {
    state.posSeq++;
    if (force) state.force = true;
    if (state.timer) window.clearTimeout(state.timer);
    state.timer = window.setTimeout(runCheck, CHECK_DELAY_MS);
  }

  function runCheck() {
    state.timer = null;
    const pos = store.get().position;
    if (!store.get().me || !pos) return;
    if (state.running) {
      state.pending = true;
      return;
    }
    if (!state.force && state.lastChecked && ctx.geo.distanceM(state.lastChecked, pos) < MIN_MOVE_M) return;
    state.force = false;
    const id = nextCheckId++;
    const epoch = state.epoch;
    const seq = state.posSeq;
    const at = { lat: pos.lat, lng: pos.lng };
    state.running = id;
    ctx.api.post('/stamps/check', at).then(function (res) {
      if (epoch !== state.epoch) return;
      state.lastChecked = at;
      if (seq === state.posSeq) {
        state.area = res.area || null;
        renderFab();
        followCard(state.area);
      } else {
        // The position moved meanwhile: check again there, even if it moved only a little.
        state.pending = true;
        state.force = true;
      }
      announce(res.collected || [], res.area);
    }).catch(function (err) {
      if (epoch !== state.epoch) return;
      console.warn('[stamps] check failed; retrying on the next move', err);
    }).then(function () {
      if (state.running !== id) return;
      state.running = 0;
      if (state.pending) {
        state.pending = false;
        runCheck();
      }
    });
  }

  /** Newly collected stamps: animation, toast, and the badge when the area is complete. */
  function announce(collected, area) {
    if (!collected.length) return;
    collected.forEach(function (stamp, i) {
      window.setTimeout(function () { celebrate(ctx, stamp, area); }, i * 600);
      ctx.ui.toast(t('stamps.toast.collected', { name: stamp.name }), { type: 'success', icon: '★' });
    });
    if (area && area.complete) {
      ctx.ui.toast(t('stamps.toast.badge', { area: areaName(t, area) }), { type: 'success', icon: '🏅', duration: 5000 });
    }
    bump();
    if (area && state.card && state.card.areaId === area.id) followCard(area); // also from an older position
    ctx.events.emit('data:changed', { kind: 'stamps' });
  }

  // ---- events --------------------------------------------------------------------------
  ctx.events.on('position:changed', function () { schedule(false); });

  ctx.events.on('session:changed', function () {
    state.epoch++;
    state.listSeq++;
    state.running = 0;
    state.pending = false;
    state.lastChecked = null;
    state.area = null;
    renderFab();
    ctx.ui.closePanel(CARD_PANEL);
    ctx.ui.closePanel(OVERVIEW_PANEL);
    schedule(true);
  });

  ctx.events.on('data:changed', function (payload) {
    // New places or reviews can change which places are stamps.
    const kind = payload && payload.kind;
    if (kind === 'places' || kind === 'reviews') schedule(true);
  });

  // A new day's stamps (see DAY_MS above): one timer, re-armed after each midnight, and a
  // check when the page comes back into view (a sleeping device runs no timers).
  function jstDay(now) { return Math.floor((now + JST_OFFSET_MS) / DAY_MS); }
  let shownDay = jstDay(Date.now());
  function onNewDay() {
    const today = jstDay(Date.now());
    if (today === shownDay) return;
    shownDay = today;
    schedule(true); // runCheck does nothing while signed out
  }
  let midnightTimer = null;
  function scheduleMidnightCheck() {
    clearTimeout(midnightTimer);
    const now = Date.now();
    midnightTimer = window.setTimeout(function () {
      onNewDay();
      scheduleMidnightCheck();
    }, DAY_MS - ((now + JST_OFFSET_MS) % DAY_MS) + MIDNIGHT_GRACE_MS);
  }
  scheduleMidnightCheck();
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible') onNewDay();
  });

  // The first check comes with main.js's position:changed {source:'init'}.
  renderFab();
}
