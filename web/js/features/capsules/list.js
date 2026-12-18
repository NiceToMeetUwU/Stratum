// features/capsules/list.js — "💌 n" chip in #mode-toolbar (footprints mode) and the
// capsule list panel (all visible capsules, nearest first).
// The toolbar is shared with the footprints feature: we only add/remove OUR element.

import { GLYPHS, PANEL_IDS, capsuleStatus, formatAway, isApprox } from './util.js';

const CHIP_CLASS = 'capsule-toolbar-chip';

export function createList(feature) {
  const ctx = feature.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;

  const countEl = h('span', { class: 'capsule-toolbar-count' }, t('capsules.chip', { n: 0 }));
  const chip = h('button', {
    type: 'button',
    class: CHIP_CLASS,
    dataset: { modeOnly: 'footprints' }, // shell CSS hides it in other modes, just in case
    'aria-haspopup': 'dialog',
    'on:click': togglePanel,
  }, countEl);

  let panelBody = null; // set while the list panel is open
  let latest = [];

  // ---- toolbar chip --------------------------------------------------------

  function mount() {
    const toolbar = ctx.dom.qs('#mode-toolbar');
    if (toolbar && !chip.isConnected) toolbar.appendChild(chip);
  }

  function unmount() {
    chip.remove();
    ui.closePanel(PANEL_IDS.list);
  }

  function renderChip() {
    countEl.textContent = t('capsules.chip', { n: latest.length });
    chip.setAttribute('aria-label', t(withStrangers() ? 'capsules.chipLabelPublic' : 'capsules.chipLabel', { n: latest.length }));
    const unlocked = latest.some(function (c) { return c.is_unlocked; });
    chip.classList.toggle('has-unlocked', unlocked);
  }

  // ---- panel ---------------------------------------------------------------

  function togglePanel() {
    if (ui.currentPanel() === PANEL_IDS.list) ui.closePanel(PANEL_IDS.list);
    else openPanel();
  }

  function openPanel() {
    const panel = ui.openPanel({
      id: PANEL_IDS.list,
      title: t('capsules.list.title'),
      content: h('div', { class: 'capsule-list' }),
      onClose: function () { panelBody = null; },
    });
    panelBody = panel.body.firstChild;
    renderPanel();
  }

  function renderPanel() {
    if (!panelBody) return;
    ctx.dom.clear(panelBody);
    panelBody.appendChild(h('p', { class: 'capsule-list-intro' },
      t(withStrangers() ? 'capsules.list.introPublic' : 'capsules.list.intro')));
    if (!latest.length) {
      panelBody.appendChild(h('div', { class: 'empty-state capsule-list-empty' },
        h('div', { class: 'capsule-list-empty-icon', 'aria-hidden': 'true' }, '✉️'),
        h('p', null, t('capsules.list.empty'))));
    } else {
      panelBody.appendChild(h('ul', { class: 'capsule-list-items' }, latest.map(itemView)));
    }
    panelBody.appendChild(h('button', {
      type: 'button',
      class: 'btn btn--primary btn--block capsule-list-create',
      'on:click': function () { feature.openCreate(); },
    }, t('capsules.list.create')));
  }

  /** The list holds strangers' public capsules too (shared key, set by Footprints). */
  function withStrangers() {
    return !!ctx.store.get().showStrangerCapsules;
  }

  function itemView(c) {
    const status = capsuleStatus(c);
    const approx = isApprox(c);
    // An approximate distance says nothing about the unlock radius: never "You're here".
    const near = !approx && c.distance_m <= c.unlock_radius_m;
    return h('li', null, h('button', {
      type: 'button',
      class: 'capsule-list-item capsule-list-item--' + status + (approx ? ' capsule-list-item--approx' : ''),
      'on:click': function () {
        feature.showOnMap(c);
        feature.openCapsule(c.id);
      },
    },
    h('span', { class: 'capsule-list-glyph', 'aria-hidden': 'true' }, GLYPHS[approx ? 'approx' : status]),
    h('span', { class: 'capsule-list-main' },
      h('span', { class: 'capsule-list-title' }, c.title),
      h('span', { class: 'capsule-list-sub' },
        ui.avatar(c.user, 18),
        c.visibility === 'public'
          ? h('span', { class: 'capsule-list-public', title: t('capsules.visibility.public') }, '🌐')
          : null,
        c.has_photo
          ? h('span', { class: 'capsule-list-photo', title: t('capsules.list.hasPhoto'), 'aria-label': t('capsules.list.hasPhoto') }, '📷')
          : null,
        h('span', null, c.user.display_name + (c.place_label ? ' · ' + c.place_label : '')))),
    h('span', { class: 'capsule-list-dist' },
      near ? t('capsules.list.here') : formatAway(ctx, c))));
  }

  /** New data from the feature controller. */
  function update(list) {
    latest = list || [];
    renderChip();
    renderPanel();
  }

  renderChip();
  return { mount: mount, unmount: unmount, update: update, openPanel: openPanel };
}
