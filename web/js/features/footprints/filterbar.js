// features/footprints/filterbar.js — the Footprints bar in #mode-toolbar (footprints mode only)
// and the rules for which trails the map draws.
//
//   [All | Friends | Me]  whose trails and capsules show: the shared store key 'peopleScope'
//                         (ARCHITECTURE §5; default 'all', which adds strangers' public
//                         capsules nearby; the capsules feature reads it too)
//   [👣 Trails]           trails on/off ('footprints.showTrails'): off leaves only the capsules
//   [Trips ▾]             opens the trips dropdown (details.js): single people and trips
//   status slot           loading spinner, or "Retry" after a failed load
//
// A trail is drawn when trailFilter(store)(trail) is true: trails on, its owner in the
// scope, and neither the owner nor the trip hidden in the dropdown. Hidden owners and
// trips persist per signed-in account ({[meId]: ids}): switching account never inherits them.

export const SCOPE_KEY = 'peopleScope';
export const TRAILS_KEY = 'footprints.showTrails';
export const HIDDEN_USERS_KEY = 'footprints.hiddenUserIds';
export const HIDDEN_TRIPS_KEY = 'footprints.hiddenTripIds';
/** The feature's own keys that persist on this device (the shared scope key persists in core). */
export const PERSISTED_KEYS = [TRAILS_KEY, HIDDEN_USERS_KEY, HIDDEN_TRIPS_KEY];

const SCOPES = ['all', 'friends', 'me'];

/** 'all' | 'friends' | 'me' ('all' for a missing or unknown value). */
export function scopeOf(store) {
  const v = store.get()[SCOPE_KEY];
  return SCOPES.indexOf(v) > 0 ? v : 'all';
}

export function trailsOn(store) {
  return store.get()[TRAILS_KEY] !== false;
}

/** Does the scope include `userId`'s trails? (Trails only ever belong to me or a friend.) */
export function personInScope(store, userId) {
  const scope = scopeOf(store);
  if (scope === 'all') return true;
  const me = store.get().me;
  return (scope === 'me') === (!!me && me.id === userId);
}

/** The persisted {meId: ids[]} map of `key` (older array-shaped values are ignored). */
function byAccount(store, key) {
  const v = store.get()[key];
  return v && typeof v === 'object' && !Array.isArray(v) ? v : {};
}

function accountKey(store) {
  const me = store.get().me;
  return me ? me.id : '';
}

/** Ids hidden by the current account under `key` (HIDDEN_USERS_KEY or HIDDEN_TRIPS_KEY). */
export function getHidden(store, key) {
  const ids = byAccount(store, key)[accountKey(store)];
  return Array.isArray(ids) ? ids : [];
}

/** The store.set() patch that makes `ids` the current account's hidden list under `key`. */
function hiddenPatch(store, key, ids) {
  const all = Object.assign({}, byAccount(store, key));
  all[accountKey(store)] = ids.slice();
  const patch = {};
  patch[key] = all;
  return patch;
}

/** Hide or show one id under `key`. */
export function setHidden(store, key, id, hidden) {
  const ids = getHidden(store, key).filter(function (x) { return x !== id; });
  store.set(hiddenPatch(store, key, hidden ? ids.concat([id]) : ids));
}

/** trail → is it drawn? Snapshot of the current settings, cheap to call per trail. */
export function trailFilter(store) {
  const on = trailsOn(store);
  const hiddenUsers = getHidden(store, HIDDEN_USERS_KEY);
  const hiddenTrips = getHidden(store, HIDDEN_TRIPS_KEY);
  return function (trail) {
    const userId = trail.user && trail.user.id;
    return on && personInScope(store, userId) &&
      hiddenUsers.indexOf(userId) < 0 && hiddenTrips.indexOf(trail.id) < 0;
  };
}

/** Make `userId`'s trip `tripId` drawable again (after an import or "Show on map"), in one store.set. */
export function revealTrip(store, userId, tripId) {
  const patch = {};
  if (!personInScope(store, userId)) patch[SCOPE_KEY] = 'all';
  if (!trailsOn(store)) patch[TRAILS_KEY] = true;
  [[HIDDEN_USERS_KEY, userId], [HIDDEN_TRIPS_KEY, tripId]].forEach(function (pair) {
    const ids = getHidden(store, pair[0]);
    if (ids.indexOf(pair[1]) >= 0) {
      Object.assign(patch, hiddenPatch(store, pair[0], ids.filter(function (x) { return x !== pair[1]; })));
    }
  });
  store.set(patch);
}

/**
 * deps: { onRetry(), onToggleDetails(), detailsId }
 * → { el, detailsBtn, render(detailsOpen), setStatus('loading'|'ready'|'empty'|'error') }
 */
export function createFilterBar(ctx, deps) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const store = ctx.store;

  const scopeButtons = SCOPES.map(function (scope) {
    return h('button', {
      type: 'button',
      class: 'chipbar-chip fp-scope-btn',
      title: t('footprints.scope.' + scope + 'Title'),
      'on:click': function () {
        const patch = {};
        patch[SCOPE_KEY] = scope;
        store.set(patch);
      },
    }, t('footprints.scope.' + scope));
  });
  // data-onboarding-target: the Footprints tip rings this group (features/onboarding)
  const scopeGroup = h('div', { class: 'fp-scope', role: 'group', 'aria-label': t('footprints.scope.label'), 'data-onboarding-target': 'footprintsScope' }, scopeButtons);

  const trailsBtn = h('button', {
    type: 'button',
    class: 'chipbar-chip fp-trails-btn',
    title: t('footprints.trails.title'),
    'aria-label': t('footprints.trails.title'),
    'on:click': function () {
      const patch = {};
      patch[TRAILS_KEY] = !trailsOn(store);
      store.set(patch);
    },
  }, h('span', { class: 'fp-trails-icon', 'aria-hidden': 'true' }, '👣'),
  h('span', { class: 'fp-trails-name' }, t('footprints.trails.label')));

  const detailsBtn = h('button', {
    type: 'button',
    class: 'chipbar-chip fp-details-btn',
    'aria-controls': deps.detailsId,
    'aria-expanded': 'false',
    'on:click': function () { deps.onToggleDetails(); },
  }, t('footprints.details.button'), h('span', { class: 'fp-caret', 'aria-hidden': 'true' }, '▾'));

  const status = h('span', { class: 'fp-filter-status', 'aria-live': 'polite' });
  const el = h('div', {
    class: 'chipbar fp-filter',
    role: 'toolbar',
    'aria-label': t('footprints.toolbar.label'),
    dataset: { modeOnly: 'footprints' },
  }, scopeGroup, trailsBtn, detailsBtn, status);

  function render(detailsOpen) {
    const scope = scopeOf(store);
    scopeButtons.forEach(function (btn, i) {
      const on = SCOPES[i] === scope;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    const on = trailsOn(store);
    trailsBtn.classList.toggle('is-off', !on);
    trailsBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    detailsBtn.disabled = !on; // with the trails off there is nothing to pick
    detailsBtn.classList.toggle('is-active', !!detailsOpen);
    detailsBtn.setAttribute('aria-expanded', detailsOpen ? 'true' : 'false');
    el.hidden = !store.get().me;
  }

  function setStatus(kind) {
    ctx.dom.clear(status);
    status.className = 'fp-filter-status is-' + kind;
    if (kind === 'loading') {
      status.appendChild(h('span', { class: 'spinner fp-spinner', 'aria-hidden': 'true' }));
      status.appendChild(h('span', { class: 'sr-only' }, t('footprints.toolbar.loading')));
    } else if (kind === 'error') {
      status.appendChild(h('button', { type: 'button', class: 'chipbar-chip fp-filter-retry', 'on:click': function () { deps.onRetry(); } }, t('footprints.toolbar.retry')));
    }
  }

  return { el: el, detailsBtn: detailsBtn, render: render, setStatus: setStatus };
}
