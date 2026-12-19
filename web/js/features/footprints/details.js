// features/footprints/details.js — the "Trips ▾" dropdown under the Footprints bar.
//
// Lists the people in the current scope who have trips, each with their trips. A checkbox
// per person and per trip decides what the map draws (hidden ids persist per account,
// filterbar.js); 📍 flies to one trip; "Zoom to all" fits every trip that is drawn.
// The rows come from deps.loadTrips() (whole trips, not the map's bbox-clipped trails),
// so the list does not change while the map pans.
//
// Stale responses: `seq` is bumped on close() and invalidate() (account switch, new or
// deleted trips, a new friend), so an older answer never fills the list.

import { HIDDEN_TRIPS_KEY, HIDDEN_USERS_KEY, getHidden, personInScope, scopeOf, setHidden } from './filterbar.js';
import { formatRange } from './format.js';

export const DETAILS_ID = 'fp-details';

/**
 * deps: { loadTrips() → Promise<Trail[]>, showTrip(trail), fitAll(), openImport(), anchor() → the toggle button,
 *         onOpenChange(open) }
 * → { el, isOpen(), toggle(), close(), invalidate(), render() }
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
  let failed = false;
  let seq = 0;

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
    setOpen(false);
  }

  /** The trips changed (import, delete, rename, friends, account): reload when next needed. */
  function invalidate() {
    seq++;
    trips = null;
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
    fitBtn.disabled = !list.length;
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
    const hiddenUsers = getHidden(store, HIDDEN_USERS_KEY);
    const hiddenTrips = getHidden(store, HIDDEN_TRIPS_KEY);
    body.appendChild(h('ul', { class: 'fp-dd-people' }, list.map(function (g) { return personView(g, hiddenUsers, hiddenTrips); })));
  }

  return { el: el, isOpen: isOpen, toggle: toggle, close: close, invalidate: invalidate, render: render };
}
