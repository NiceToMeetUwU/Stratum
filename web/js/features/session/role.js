// features/session/role.js — keeps store.context fresh and renders the role chip.
// On position:changed / session:changed / data:changed{kind:'footprints'}
// (debounced 250 ms) → GET /me/context
// → store.context + context:changed. Toasts when local ⇄ traveler flips.
//
// Staleness: requestSeq is bumped the moment an input changes (in schedule(), not
// when the debounced request starts), so a /me/context response for a previous
// account or position is always dropped: it can never land in store.context or
// trigger a role-change toast.

const DEBOUNCE_MS = 250;
const ROLE_ICONS = { local: '🏠', traveler: '🧳', merchant: '🏪' };

export function createRoleChip(ctx) {
  const h = ctx.dom.h;
  const t = ctx.t;
  let timer = null;
  let requestSeq = 0;
  let lastRole = null; // reset on account switch so switching never toasts

  const chip = h('button', { type: 'button', class: 'role-chip is-loading', 'aria-haspopup': 'dialog', 'on:click': openExplanation });
  const slot = ctx.dom.qs('#role-slot');
  if (slot) slot.appendChild(chip);

  function render() {
    const c = ctx.store.get().context;
    ctx.dom.clear(chip);
    chip.className = 'role-chip' + (c ? ' role-chip--' + c.role : ' is-loading');
    chip.hidden = !ctx.store.get().me;
    chip.removeAttribute('aria-label');
    if (!c) {
      chip.appendChild(h('span', { class: 'role-chip-label' }, t('session.role.loading')));
      return;
    }
    const roleLabel = t('core.role.' + c.role);
    chip.setAttribute('aria-label', t('session.role.chipLabel', { role: roleLabel, area: c.area_label || '' }));
    chip.appendChild(h('span', { class: 'role-chip-icon', 'aria-hidden': 'true' }, ROLE_ICONS[c.role] || '❔'));
    chip.appendChild(h('span', { class: 'role-chip-label' }, roleLabel));
    if (c.area_label) chip.appendChild(h('span', { class: 'role-chip-area' }, c.area_label));
  }

  function schedule() {
    requestSeq++; // inputs changed: any in-flight response is stale from now on
    window.clearTimeout(timer);
    timer = window.setTimeout(refresh, DEBOUNCE_MS);
  }

  async function refresh() {
    timer = null;
    const s = ctx.store.get();
    if (!s.token || !s.me || !s.position) return;
    const seq = ++requestSeq;
    const meId = s.me.id;
    const position = s.position;
    try {
      const context = await ctx.api.get('/me/context', { lat: position.lat, lng: position.lng });
      if (seq !== requestSeq) return; // superseded by a newer input change
      const now = ctx.store.get();
      // Belt and braces: never apply a context computed for another account/position.
      if (!now.me || now.me.id !== meId || !now.position ||
          now.position.lat !== position.lat || now.position.lng !== position.lng) return;
      ctx.store.set({ context: context });
      ctx.events.emit('context:changed', { context: context });
      maybeToastRoleChange(context);
      render();
    } catch (err) {
      if (seq === requestSeq) console.warn('[session] /me/context failed', err);
    }
  }

  function maybeToastRoleChange(context) {
    const prev = lastRole;
    lastRole = context.role;
    const flips = prev && prev !== context.role && (prev === 'local' || prev === 'traveler') &&
      (context.role === 'local' || context.role === 'traveler');
    if (!flips) return;
    const key = context.role === 'local' ? 'session.role.becameLocal' : 'session.role.becameTraveler';
    ctx.ui.toast(t(key, { area: context.area_label || '' }), { icon: ROLE_ICONS[context.role] });
  }

  function openExplanation() {
    const c = ctx.store.get().context;
    if (!c) return;
    const lines = [
      h('div', { class: 'session-role-head' }, ctx.ui.roleBadge(c.role), h('strong', { class: 'session-role-reason' }, t('session.role.reason.' + c.reason))),
    ];
    if (c.area_label) lines.push(h('p', { class: 'session-role-line' }, t('session.role.area', { area: c.area_label })));
    if (c.distance_from_home_m !== null && c.distance_from_home_m !== undefined) {
      lines.push(h('p', { class: 'session-role-line' }, t('session.role.distance', {
        home: c.home_label || '',
        dist: ctx.geo.formatDistance(c.distance_from_home_m),
      })));
    }
    lines.push(h('ul', { class: 'session-role-rules' },
      h('li', null, t('session.role.ruleLocal')),
      h('li', null, t('session.role.ruleTraveler')),
      h('li', null, t('session.role.ruleMerchant'))
    ));
    lines.push(h('p', { class: 'session-role-note' }, t('session.role.rule')));
    ctx.ui.openModal({ title: t('session.role.title'), content: h('div', { class: 'session-role' }, lines) });
  }

  ctx.events.on('position:changed', schedule);
  // Importing / deleting footprints can flip the "frequent place" local rule.
  ctx.events.on('data:changed', function (payload) {
    // ...and so can a new home area (profile.js).
    if (payload && (payload.kind === 'footprints' || payload.kind === 'profile')) schedule();
  });
  ctx.events.on('session:changed', function () {
    lastRole = null;
    ctx.store.set({ context: null });
    render();
    schedule();
  });
  render();
}
