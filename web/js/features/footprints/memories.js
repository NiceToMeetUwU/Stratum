// features/footprints/memories.js — "a friend was here N years ago" (the emotional hook).
//
// In footprints mode, on enter and on every position change (debounced), asks
// GET /footprints/nearby-memories. If friends left visits nearby, shows a
// dismissible card under the Footprints bar; "+N" opens a panel with all of them.
// The card is the only announcement: a toast repeating it just cluttered small screens.
// Dates are the visit's local date at the place (format.js).
//
// Stale responses: `seq` is bumped as soon as the inputs change (position change
// via schedule(), mode exit via cancel(), account switch via reset()), not only
// when the debounced request starts, so an older answer is always dropped.

import { formatPlaceDay } from './format.js';

const RADIUS_M = 1500;
const DEBOUNCE_MS = 400;
const PANEL_ID = 'footprints-memories';

/** "Jay Tanaka" → "Jay": the short form reads better inside a sentence. */
function shortName(user) {
  const name = (user && user.display_name) || '';
  return name.split(/\s+/)[0] || name;
}

function signature(list) {
  return list.map(function (m) { return m.import_id + '@' + m.recorded_at; }).join(',');
}

/**
 * deps: { isActive() → bool (the card is wanted now), openMemory(memory) }
 * → { el, schedule(), refresh(), cancel(), hide(), reset(), panelId }
 */
export function createMemories(ctx, deps) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const el = h('section', { class: 'fp-memory', role: 'status', 'aria-live': 'polite', hidden: true, dataset: { modeOnly: 'footprints' } });
  let memories = [];
  let timer = null;
  let seq = 0;
  let dismissedSig = null;
  let failed = false; // toast only the first failure of a streak

  function placeLine(m) {
    return t('footprints.memories.place', {
      place: m.place_name || t('footprints.visit.unnamed'),
      date: formatPlaceDay(m.recorded_at, m.lng),
    });
  }

  function headline(m) {
    return t('footprints.memories.headline', { name: shortName(m.user), ago: ctx.ui.timeAgo(m.recorded_at) });
  }

  function renderCard() {
    const first = memories[0];
    ctx.dom.clear(el);
    const main = h(
      'button',
      { type: 'button', class: 'fp-memory-main', title: t('footprints.memories.open'), 'on:click': function () { deps.openMemory(first); } },
      h('span', { class: 'fp-memory-icon', 'aria-hidden': 'true' }, '👣'),
      ctx.ui.avatar(first.user, 34),
      h(
        'span',
        { class: 'fp-memory-text' },
        h('strong', { class: 'fp-memory-headline' }, headline(first)),
        h('span', { class: 'fp-memory-place' }, '— ' + placeLine(first))
      )
    );
    const more = memories.length > 1
      ? h('button', { type: 'button', class: 'fp-memory-more', 'on:click': openList }, t('footprints.memories.more', { n: memories.length - 1 }))
      : null;
    const close = h('button', { type: 'button', class: 'icon-btn fp-memory-close', 'aria-label': t('footprints.memories.dismiss'), title: t('footprints.memories.dismiss'), 'on:click': dismiss }, '✕');
    el.appendChild(main);
    el.appendChild(h('div', { class: 'fp-memory-side' }, more, close));
    el.hidden = false;
  }

  function hide() {
    el.hidden = true;
  }

  function dismiss() {
    dismissedSig = signature(memories);
    hide();
  }

  function show(list) {
    memories = list;
    if (!list.length) {
      hide();
      return;
    }
    if (signature(list) !== dismissedSig) renderCard();
  }

  async function refresh() {
    window.clearTimeout(timer);
    const s = ctx.store.get();
    if (!deps.isActive() || !s.me || !s.position) return;
    const pos = s.position;
    const mySeq = ++seq;
    try {
      const res = await ctx.api.get('/footprints/nearby-memories', { lat: pos.lat, lng: pos.lng, radius_m: RADIUS_M });
      if (mySeq !== seq || !deps.isActive()) return; // superseded, or the user left the mode
      failed = false;
      show(res.memories || []);
    } catch (err) {
      if (mySeq !== seq) return;
      if (!failed) ctx.ui.toastError(err, t('footprints.memories.failed'));
      failed = true;
    }
  }

  /** The position changed: drop any in-flight answer now, ask again after the debounce. */
  function schedule() {
    window.clearTimeout(timer);
    seq++;
    timer = window.setTimeout(refresh, DEBOUNCE_MS);
  }

  /** Leaving the mode: stop the pending request and drop any in-flight answer. */
  function cancel() {
    window.clearTimeout(timer);
    seq++;
  }

  function listItem(m) {
    return h(
      'li',
      null,
      h(
        'button',
        {
          type: 'button',
          class: 'fp-memlist-item',
          'on:click': function () {
            const desktop = window.matchMedia && window.matchMedia('(min-width: 900px)').matches;
            if (!desktop) ctx.ui.closePanel(PANEL_ID); // the bottom sheet would hide the map
            deps.openMemory(m);
          },
        },
        ctx.ui.avatar(m.user, 36),
        h(
          'span',
          { class: 'fp-memlist-text' },
          h('strong', { class: 'fp-memlist-place' }, m.place_name || t('footprints.visit.unnamed')),
          h('span', { class: 'fp-memlist-meta' }, t('footprints.visit.meta', {
            name: m.user.display_name, date: formatPlaceDay(m.recorded_at, m.lng), ago: ctx.ui.timeAgo(m.recorded_at),
          })),
          h('span', { class: 'fp-memlist-trip' }, t('footprints.visit.trip', { title: m.import_title }))
        ),
        h('span', { class: 'fp-memlist-dist' }, ctx.geo.formatDistance(m.distance_m))
      )
    );
  }

  function openList() {
    ctx.ui.openPanel({
      id: PANEL_ID,
      title: t('footprints.memories.title'),
      content: h(
        'div',
        { class: 'fp-memlist' },
        h('p', { class: 'muted fp-memlist-intro' }, t('footprints.memories.intro', { radius: ctx.geo.formatDistance(RADIUS_M) })),
        h('ul', { class: 'fp-memlist-list' }, memories.map(listItem))
      ),
    });
  }

  /** Forget everything (account switch). */
  function reset() {
    window.clearTimeout(timer);
    seq++;
    memories = [];
    dismissedSig = null;
    failed = false;
    hide();
    ctx.ui.closePanel(PANEL_ID);
  }

  return { el: el, schedule: schedule, refresh: refresh, cancel: cancel, hide: hide, reset: reset, panelId: PANEL_ID };
}
