// features/footprints/filterbar.js — friend filter chips in #mode-toolbar (footprints mode only).
//
// One avatar chip per person (me + store.friends) toggles their trails on/off.
// Hidden owners persist in store key 'footprints.hiddenUserIds', per signed-in
// account: { [meId]: [hidden userIds] } (switching account never inherits them).
// A status slot shows loading / retry; "All trips" fits the map to visible trails.
// The "Strangers" chip sets the shared store key 'showStrangerCapsules' (ARCHITECTURE §5):
// off by default, persisted on this device; the capsules feature reads it.

export const HIDDEN_KEY = 'footprints.hiddenUserIds';
export const STRANGERS_KEY = 'showStrangerCapsules';

/** The persisted {meId: ids[]} map (older array-shaped values are ignored). */
function hiddenByAccount(store) {
  const v = store.get()[HIDDEN_KEY];
  return v && typeof v === 'object' && !Array.isArray(v) ? v : {};
}

function accountKey(store) {
  const me = store.get().me;
  return me ? me.id : '';
}

/** Owners hidden by the current account. */
export function getHidden(store) {
  const ids = hiddenByAccount(store)[accountKey(store)];
  return Array.isArray(ids) ? ids : [];
}

export function setHidden(store, ids) {
  const all = Object.assign({}, hiddenByAccount(store));
  all[accountKey(store)] = ids.slice();
  store.set({ [HIDDEN_KEY]: all });
}

/**
 * deps: { onFitAll(), onRetry(), trailOwners() → Set<userId> of owners with trails in the loaded map area }
 * → { el, render(), setStatus('loading'|'ready'|'empty'|'error') }
 */
export function createFilterBar(ctx, deps) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const chips = h('div', { class: 'fp-filter-chips', role: 'group', 'aria-label': t('footprints.toolbar.label') });
  const status = h('span', { class: 'fp-filter-status', 'aria-live': 'polite' });
  const allBtn = h(
    'button',
    { type: 'button', class: 'chipbar-chip fp-filter-all', title: t('footprints.toolbar.allLabel'), 'on:click': function () { deps.onFitAll(); } },
    t('footprints.toolbar.all')
  );
  const strangersBtn = h('button', {
    type: 'button',
    class: 'chipbar-chip fp-chip fp-strangers',
    title: t('footprints.toolbar.strangersLabel'),
    'aria-label': t('footprints.toolbar.strangersLabel'),
    'on:click': function () {
      ctx.store.set({ [STRANGERS_KEY]: !ctx.store.get()[STRANGERS_KEY] });
    },
  }, h('span', { class: 'fp-strangers-icon', 'aria-hidden': 'true' }, '🌐'),
  h('span', { class: 'fp-chip-name' }, t('footprints.toolbar.strangers')));
  const el = h('div', { class: 'chipbar fp-filter', dataset: { modeOnly: 'footprints' } }, chips, strangersBtn, status, allBtn);

  function renderStrangers() {
    const on = !!ctx.store.get()[STRANGERS_KEY];
    strangersBtn.classList.toggle('is-on', on);
    strangersBtn.classList.toggle('is-off', !on);
    strangersBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
  }

  function people() {
    const s = ctx.store.get();
    const list = s.me ? [s.me] : [];
    return list.concat(s.friends || []);
  }

  function toggle(userId) {
    const hidden = getHidden(ctx.store);
    const i = hidden.indexOf(userId);
    setHidden(ctx.store, i >= 0 ? hidden.filter(function (id) { return id !== userId; }) : hidden.concat([userId]));
  }

  function chip(user, isMe, owners, hidden) {
    const on = hidden.indexOf(user.id) < 0;
    const hasTrail = owners.has(user.id);
    const name = isMe ? t('footprints.toolbar.me') : user.display_name;
    return h(
      'button',
      {
        type: 'button',
        class: ['chipbar-chip', 'fp-chip', on ? 'is-on' : 'is-off', hasTrail ? '' : 'is-empty'],
        style: { '--fp-color': user.color || 'var(--accent)' },
        'aria-pressed': on ? 'true' : 'false',
        'aria-label': t('footprints.toolbar.toggle', { name: user.display_name }),
        title: hasTrail ? user.display_name : t('footprints.toolbar.noTrail', { name: user.display_name }),
        'on:click': function () { toggle(user.id); },
      },
      ctx.ui.avatar(user, 22),
      h('span', { class: 'fp-chip-name' }, name)
    );
  }

  function render() {
    const me = ctx.store.get().me;
    const owners = deps.trailOwners();
    const hidden = getHidden(ctx.store);
    ctx.dom.clear(chips);
    people().forEach(function (user) {
      chips.appendChild(chip(user, !!me && user.id === me.id, owners, hidden));
    });
    renderStrangers();
    el.hidden = !me;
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

  return { el: el, render: render, setStatus: setStatus };
}
