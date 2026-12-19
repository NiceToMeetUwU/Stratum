// features/footprints/details.js — the "Trips ▾" dropdown under the Footprints bar.
//
// Lists the people in the current scope who have trips in the current map view, each with
// those trips. A checkbox per person and per trip decides what the map draws (hidden ids
// persist per account, filterbar.js); a person's checkbox covers all of their trips, also
// the ones out of view. 📍 flies to one trip; "Zoom to all" fits every trip that is drawn,
// wherever it is.
// The rows come from deps.loadTrips() (whole trips, not the map's bbox-clipped trails): a
// trip is in view when the box around its points (and hint cell) touches the map's bounds.
// The list follows the map (onViewChange() on moveend, no fetch); "N more elsewhere · Show
// all" lists every trip until the dropdown closes.
//
// Stale responses: `seq` is bumped on close() and invalidate() (account switch, new or
// deleted trips, a new friend), so an older answer never fills the list.

import { HIDDEN_TRIPS_KEY, HIDDEN_USERS_KEY, getHidden, personInScope, scopeOf, setHidden } from './filterbar.js';
import { formatRange } from './format.js';
import { boxInView, extentBox } from './viewport.js';

export const DETAILS_ID = 'fp-details';

/**
 * deps: { loadTrips() → Promise<Trail[]>, extentPoints(trail) → [{lat, lng}], viewBounds() → L.LatLngBounds | null,
 *         showTrip(trail), fitAll(), openImport(), anchor() → the toggle button, onOpenChange(open) }
 * → { el, isOpen(), toggle(), close(), invalidate(), render(), onViewChange() }
 */
export function createDetails(ctx, deps) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const store = ctx.store;
  const body = h('div', { class: 'fp-details-body' });
  const fitBtn = h('button', {
    type: 'button',
    class: 'btn btn--ghost btn--sm fp-details-fit',
    disabled: true,
    'on:click': function () { leaveForMap(); deps.fitAll(); },
  }, t('footprints.details.fitAll'));
  const el = h('section', {
    id: DETAILS_ID,
    class: 'card fp-details',
    role: 'region',
    'aria-label': t('footprints.details.title'),
    hidden: true,
    dataset: { modeOnly: 'footprints' },
  }, h('div', { class: 'fp-details-head' }, h('h2', { class: 'fp-details-title' }, t('footprints.details.title')), fitBtn), body);

  let open = false;
  let trips = null; // Trail[] once loaded (null = not loaded / outdated)
  let boxes = {}; // trip id -> extentBox (computed once per loaded list)
  let failed = false;
  let seq = 0;
  let showAll = false; // "Show all": list trips out of view too (until the dropdown closes)
  let viewKey = null; // ids of the trips in view at the last render (skip a re-render when unchanged)

  function isOpen() {
    return open;
  }

  /** On phones the dropdown covers much of the map: close it before the camera moves. */
  function leaveForMap() {
    const desktop = window.matchMedia && window.matchMedia('(min-width: 900px)').matches;
    if (!desktop) close();
  }

  function setOpen(value) {
    if (open === value) return;
    open = value;
    el.hidden = !value;
    if (value) {
      document.addEventListener('keydown', onKey);
      document.addEventListener('pointerdown', onPointerDown, true);
    } else {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onPointerDown, true);
    }
    deps.onOpenChange(value);
  }

  function toggle() {
    if (open) {
      close();
      return;
    }
    setOpen(true);
    if (!trips) load();
    else render();
  }

  function close() {
    seq++; // an answer for a closed dropdown is not shown; the next open loads again if needed
    showAll = false;
    setOpen(false);
  }

  /** The trips changed (import, delete, rename, friends, account): reload when next needed. */
  function invalidate() {
    seq++;
    trips = null;
    boxes = {};
    if (open) load();
  }

  function onKey(e) {
    if (e.key !== 'Escape') return;
    close();
    deps.anchor().focus();
  }

  function onPointerDown(e) {
    if (el.contains(e.target) || deps.anchor().contains(e.target)) return;
    close();
  }

  async function load() {
    const mySeq = ++seq;
    failed = false;
    trips = null;
    render();
    try {
      const list = await deps.loadTrips();
      if (mySeq !== seq) return;
      trips = list;
      boxes = {};
      list.forEach(function (trip) { boxes[trip.id] = extentBox(deps.extentPoints(trip)); });
    } catch (err) {
      if (mySeq !== seq) return;
      failed = true;
    }
    render();
  }

  /** People in the scope who have trips: me first, then friends in the order of store.friends. */
  function groups() {
    const s = store.get();
    const order = [s.me ? s.me.id : null].concat((s.friends || []).map(function (f) { return f.id; }));
    const byUser = {};
    trips.forEach(function (trip) {
      const id = trip.user.id;
      if (!personInScope(store, id)) return;
      if (!byUser[id]) byUser[id] = { user: trip.user, trips: [] };
      byUser[id].trips.push(trip);
    });
    return Object.keys(byUser).sort(function (a, b) {
      const ia = order.indexOf(a);
      const ib = order.indexOf(b);
      return (ia < 0 ? order.length : ia) - (ib < 0 ? order.length : ib);
    }).map(function (id) { return byUser[id]; });
  }

  /** trip → does it touch the current map view? (Everything counts when the map is not ready.) */
  function inViewTest() {
    const view = deps.viewBounds();
    return function (trip) { return !view || boxInView(boxes[trip.id], view); };
  }

  /** The groups narrowed to the trips in view; people with none left are dropped. */
  function inViewGroups(list, inView) {
    return list.map(function (g) {
      return { user: g.user, trips: g.trips.filter(inView) };
    }).filter(function (g) { return g.trips.length > 0; });
  }

  function idsOf(list) {
    const ids = [];
    list.forEach(function (g) { g.trips.forEach(function (trip) { ids.push(trip.id); }); });
    return ids.join(',');
  }

  /** The map moved: re-render only when the set of trips in view changed (keeps scroll and focus). */
  function onViewChange() {
    if (!open || !trips || failed || showAll) return;
    if (idsOf(inViewGroups(groups(), inViewTest())) === viewKey) return;
    const top = el.scrollTop;
    render();
    el.scrollTop = top;
  }

  /** "N more elsewhere · Show all" under the list (or the way back to the trips in view). */
  function moreLine(elsewhere) {
    if (showAll) {
      return h('p', { class: 'fp-details-note fp-details-more' },
        h('button', {
          type: 'button',
          class: 'btn btn--ghost btn--sm',
          'on:click': function () { showAll = false; render(); },
        }, t('footprints.details.onlyInView')));
    }
    return h('p', { class: 'fp-details-note fp-details-more' },
      h('span', null, t('footprints.details.elsewhere', { n: elsewhere })),
      h('button', {
        type: 'button',
        class: 'btn btn--ghost btn--sm',
        'on:click': function () { showAll = true; render(); },
      }, t('footprints.details.showAll')));
  }

  function checkbox(checked, disabled, label, onChange) {
    return h('input', {
      type: 'checkbox',
      class: 'fp-dd-check',
      checked: checked,
      disabled: disabled,
      'aria-label': label,
      'on:change': function (e) { onChange(e.target.checked); },
    });
  }

  function personView(group, hiddenUsers, hiddenTrips) {
    const me = store.get().me;
    const user = group.user;
    const isMe = !!me && me.id === user.id;
    const name = isMe ? t('footprints.toolbar.me') : user.display_name;
    const personOn = hiddenUsers.indexOf(user.id) < 0;
    return h('li', { class: 'fp-dd-person' + (personOn ? '' : ' is-off'), style: { '--fp-color': user.color || 'var(--accent)' } },
      h('label', { class: 'fp-dd-person-row' },
        checkbox(personOn, false, t('footprints.details.person', { name: user.display_name }), function (on) {
          setHidden(store, HIDDEN_USERS_KEY, user.id, !on);
        }),
        ctx.ui.avatar(user, 24),
        h('span', { class: 'fp-dd-person-name' }, name),
        h('span', { class: 'fp-dd-person-count' }, t('footprints.details.count', { n: group.trips.length }))),
      h('ul', { class: 'fp-dd-trips' }, group.trips.map(function (trip) {
        const tripOn = hiddenTrips.indexOf(trip.id) < 0;
        return h('li', { class: 'fp-dd-trip' },
          h('label', { class: 'fp-dd-trip-row' },
            checkbox(personOn && tripOn, !personOn, trip.title, function (on) {
              setHidden(store, HIDDEN_TRIPS_KEY, trip.id, !on);
            }),
            h('span', { class: 'fp-dd-trip-text' },
              h('span', { class: 'fp-dd-trip-title' }, trip.title),
              h('span', { class: 'fp-dd-trip-dates' }, formatRange(trip.started_at, trip.ended_at, trip.utc_offset_hours)))),
          h('button', {
            type: 'button',
            class: 'icon-btn fp-dd-trip-go',
            title: t('footprints.details.show', { title: trip.title }),
            'aria-label': t('footprints.details.show', { title: trip.title }),
            'on:click': function () { leaveForMap(); deps.showTrip(trip); },
          }, '📍'));
      })));
  }

  function render() {
    if (!open) return;
    ctx.dom.clear(body);
    fitBtn.disabled = true;
    if (failed) {
      body.appendChild(h('p', { class: 'fp-details-note' }, t('footprints.details.failed'),
        ' ', h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': load }, t('footprints.toolbar.retry'))));
      return;
    }
    if (!trips) {
      body.appendChild(h('p', { class: 'fp-details-note' }, h('span', { class: 'spinner fp-spinner', 'aria-hidden': 'true' }), t('core.loading')));
      return;
    }
    const list = groups();
    fitBtn.disabled = !list.length; // "Zoom to all" fits every drawn trip, in view or not
    viewKey = null;
    if (!list.length) {
      const scope = scopeOf(store);
      body.appendChild(h('p', { class: 'fp-details-note' }, t('footprints.details.empty.' + scope)));
      // Teach the two ways to fill this list: import your own trips, add friends.
      if (scope !== 'friends') {
        body.appendChild(h('p', { class: 'fp-details-note' }, h('button', {
          type: 'button',
          class: 'btn btn--primary btn--sm',
          'on:click': function () { close(); deps.openImport(); },
        }, t('footprints.mine.emptyCta'))));
      }
      if (scope !== 'me') body.appendChild(h('p', { class: 'fp-details-note muted' }, t('footprints.details.friendsHint')));
      return;
    }
    const visible = inViewGroups(list, inViewTest());
    viewKey = idsOf(visible);
    const total = list.reduce(function (n, g) { return n + g.trips.length; }, 0);
    const elsewhere = total - visible.reduce(function (n, g) { return n + g.trips.length; }, 0);
    const shown = showAll ? list : visible;
    if (!shown.length) {
      body.appendChild(h('p', { class: 'fp-details-note' }, t('footprints.details.noneInView')));
    } else {
      const hiddenUsers = getHidden(store, HIDDEN_USERS_KEY);
      const hiddenTrips = getHidden(store, HIDDEN_TRIPS_KEY);
      body.appendChild(h('ul', { class: 'fp-dd-people' }, shown.map(function (g) { return personView(g, hiddenUsers, hiddenTrips); })));
    }
    if (elsewhere > 0) body.appendChild(moreLine(elsewhere));
  }

  return {
    el: el, isOpen: isOpen, toggle: toggle, close: close, invalidate: invalidate, render: render,
    onViewChange: onViewChange,
  };
}
