// features/footprints/mine.js — "🗂 My footprints" panel: list my imports with
// show-on-map, rename, visibility toggle and delete.
// Every change emits data:changed {kind:'footprints'} so the map reloads; this
// panel also listens to it and quietly refreshes itself while open.

import { formatRange } from './format.js';

const PANEL_ID = 'footprints-mine';

/**
 * deps: { showTrail(importId) → bool, openImport() }
 * → { open(), toggle(), close() }
 */
export function createMinePanel(ctx, deps) {
  const h = ctx.dom.h;
  const t = ctx.t;
  let body = null; // panel body element while open
  let imports = [];
  let seq = 0;

  function isOpen() {
    return ctx.ui.currentPanel() === PANEL_ID && body;
  }

  function changed() {
    ctx.events.emit('data:changed', { kind: 'footprints' });
  }

  function fail(err) {
    ctx.ui.toastError(err, t('footprints.mine.actionFailed', { msg: (err && err.detail) || '' }));
  }

  async function withBusy(buttons, fn) {
    buttons.forEach(function (b) { b.disabled = true; });
    try {
      await fn();
    } catch (err) {
      fail(err);
    } finally {
      buttons.forEach(function (b) { b.disabled = false; });
    }
  }

  // ---- item actions ----------------------------------------------------------
  function startRename(imp, head, buttons) {
    const input = h('input', { type: 'text', class: 'input fp-mine-rename-input', value: imp.title, maxlength: 80, 'aria-label': t('footprints.mine.renameLabel') });
    const save = h('button', { type: 'submit', class: 'btn btn--primary btn--sm' }, t('core.save'));
    const cancel = h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': function () { render(); } }, t('core.cancel'));
    const form = h('form', { class: 'fp-mine-rename' }, input, save, cancel);
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      const title = input.value.trim();
      if (!title || title === imp.title) return render();
      withBusy([save, cancel].concat(buttons), async function () {
        await ctx.api.patch('/footprints/imports/' + encodeURIComponent(imp.id), { title: title });
        ctx.ui.toast(t('footprints.mine.renamed'), { type: 'success' });
        changed();
      });
    });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        e.preventDefault(); // keep the panel open (ui.js skips handled Escapes)
        render();
      }
    });
    ctx.dom.clear(head);
    head.appendChild(form);
    input.focus();
    input.select();
  }

  function toggleVisibility(imp, buttons) {
    const next = imp.visibility === 'friends' ? 'private' : 'friends';
    withBusy(buttons, async function () {
      await ctx.api.patch('/footprints/imports/' + encodeURIComponent(imp.id), { visibility: next });
      ctx.ui.toast(t('footprints.mine.visibilityChanged', { v: t('footprints.visibility.' + next) }), { type: 'success' });
      changed();
    });
  }

  async function remove(imp, buttons) {
    const ok = await ctx.ui.confirm(t('footprints.mine.deleteConfirm', { title: imp.title, n: imp.point_count }), {
      danger: true, okLabel: t('core.delete'),
    });
    if (!ok) return;
    withBusy(buttons, async function () {
      await ctx.api.del('/footprints/imports/' + encodeURIComponent(imp.id));
      ctx.ui.toast(t('footprints.mine.deleted', { title: imp.title }), { type: 'success' });
      changed();
    });
  }

  function show(imp) {
    const desktop = window.matchMedia && window.matchMedia('(min-width: 900px)').matches;
    if (!desktop) ctx.ui.closePanel(PANEL_ID); // the bottom sheet would cover the trail
    if (!deps.showTrail(imp.id)) ctx.ui.toast(t('footprints.mine.notOnMap'), { type: 'warning' });
  }

  // ---- rendering ---------------------------------------------------------------
  function visibilityChip(v) {
    return h('span', { class: 'chip fp-vis fp-vis--' + v }, (v === 'private' ? '🔒 ' : '👥 ') + t('footprints.visibility.' + v));
  }

  function item(imp) {
    const head = h('div', { class: 'fp-mine-head' }, h('strong', { class: 'fp-mine-title' }, imp.title), visibilityChip(imp.visibility));
    const meta = [
      formatRange(imp.started_at, imp.ended_at, imp.utc_offset_hours), // the trip's local dates
      t('footprints.mine.points', { n: imp.point_count }),
      t('footprints.mine.visits', { n: imp.visit_count }),
      t('footprints.source.' + imp.source),
    ].filter(Boolean).join(' · ');
    const buttons = [];
    function btn(label, cls, fn) {
      const b = h('button', { type: 'button', class: 'btn btn--sm ' + cls, 'on:click': function () { fn(); } }, label);
      buttons.push(b);
      return b;
    }
    const actions = h(
      'div',
      { class: 'fp-mine-actions' },
      btn(t('footprints.mine.show'), 'btn--primary', function () { show(imp); }),
      btn(t('footprints.mine.rename'), 'btn--ghost', function () { startRename(imp, head, buttons); }),
      btn(t(imp.visibility === 'friends' ? 'footprints.mine.makePrivate' : 'footprints.mine.makeFriends'), 'btn--ghost',
        function () { toggleVisibility(imp, buttons); }),
      btn(t('footprints.mine.delete'), 'btn--ghost fp-mine-delete', function () { remove(imp, buttons); })
    );
    return h('li', { class: 'fp-mine-item', dataset: { importId: imp.id } }, head, h('div', { class: 'fp-mine-meta' }, meta), actions);
  }

  function render() {
    if (!isOpen()) return;
    ctx.dom.clear(body);
    if (!imports.length) {
      body.appendChild(h(
        'div',
        { class: 'empty-state fp-mine-empty' },
        h('p', null, t('footprints.mine.empty')),
        h('button', { type: 'button', class: 'btn btn--primary', 'on:click': function () { deps.openImport(); } }, t('footprints.mine.emptyCta'))
      ));
      return;
    }
    body.appendChild(h('ul', { class: 'fp-mine-list' }, imports.map(item)));
  }

  function renderStatus(kind) {
    ctx.dom.clear(body);
    if (kind === 'loading') {
      body.appendChild(h('div', { class: 'empty-state' }, h('span', { class: 'spinner', 'aria-hidden': 'true' }), h('p', null, t('core.loading'))));
    } else {
      body.appendChild(h(
        'div',
        { class: 'empty-state' },
        h('p', null, t('footprints.mine.loadFailed')),
        h('button', { type: 'button', class: 'btn', 'on:click': function () { load(false); } }, t('core.retry'))
      ));
    }
  }

  /** Fetch my imports. quiet=true keeps the current list on screen while reloading. */
  async function load(quiet) {
    if (!isOpen()) return;
    const mySeq = ++seq;
    if (!quiet) renderStatus('loading');
    try {
      const res = await ctx.api.get('/footprints/imports');
      if (mySeq !== seq) return;
      imports = res.imports || [];
      render();
    } catch (err) {
      if (mySeq !== seq) return;
      ctx.ui.toastError(err, t('footprints.mine.loadFailed'));
      renderStatus('error');
    }
  }

  function open() {
    const panel = ctx.ui.openPanel({
      id: PANEL_ID,
      title: t('footprints.mine.title'),
      content: h('div', { class: 'fp-mine' }),
      onClose: function () { body = null; seq++; },
    });
    body = panel.body.firstChild;
    load(false);
  }

  function close() {
    ctx.ui.closePanel(PANEL_ID);
  }

  function toggle() {
    if (isOpen()) close();
    else open();
  }

  ctx.events.on('data:changed', function (payload) {
    if (payload && payload.kind === 'footprints' && isOpen()) load(true);
  });

  return { open: open, toggle: toggle, close: close };
}
