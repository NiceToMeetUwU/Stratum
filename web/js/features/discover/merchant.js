// features/discover/merchant.js — public merchant panel: partner profile and
// the other places this merchant recommends. The current position is sent so
// hidden gems near the viewer are revealed (the rest come back locked).

import { backLink, categoryIcon, categoryLabel, errorState, loadingState, placeCard } from './shared.js';

export const MERCHANT_PANEL = 'discover-merchant';

export function createMerchantPanel(app) {
  const ctx = app.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  let current = null;

  /** opts: { back?: {label, fn} } */
  function open(merchantId, opts) {
    const v = { merchantId: merchantId, back: (opts && opts.back) || null, loadSeq: 0 };
    v.panel = ctx.ui.openPanel({
      id: MERCHANT_PANEL,
      title: t('core.loading'),
      content: loadingState(ctx),
      onClose: function () { if (current === v) current = null; },
    });
    current = v;
    load(v);
  }

  async function load(v) {
    const seq = ++v.loadSeq; // a retry supersedes an earlier request
    const pos = ctx.store.get().position;
    const params = pos ? { lat: pos.lat, lng: pos.lng } : null;
    try {
      const data = await ctx.api.get('/merchants/' + encodeURIComponent(v.merchantId), params);
      if (current !== v || seq !== v.loadSeq) return;
      render(v, data);
    } catch (err) {
      if (current !== v || seq !== v.loadSeq) return;
      v.panel.setTitle(t('discover.merchant.loadFailed'));
      setBody(v, h('div', null, backLink(ctx, v.back), errorState(ctx, t('discover.merchant.loadFailed'), function () {
        setBody(v, loadingState(ctx));
        load(v);
      })));
      ctx.ui.toastError(err, t('discover.merchant.loadFailed'));
    }
  }

  function setBody(v, node) {
    ctx.dom.clear(v.panel.body);
    v.panel.body.appendChild(node);
  }

  function render(v, data) {
    const merchant = data.merchant;
    const backHere = { label: merchant.name, fn: function () { open(merchant.id, { back: v.back }); } };
    v.panel.setTitle(merchant.name);
    setBody(v, h(
      'div',
      { class: 'discover-merchant' },
      backLink(ctx, v.back),
      profileCard(ctx, merchant),
      h('h3', { class: 'discover-section-title' }, t('discover.merchant.places') + ' · ' + t('discover.merchant.count', { n: data.places.length })),
      h('ul', { class: 'discover-list' }, data.places.map(function (place) {
        return placeCard(ctx, place, {
          showMerchant: false,
          onClick: function (p) { app.showPlace(p, { back: backHere }); },
        });
      }))
    ));
  }

  // Lock states and the viewer's unlocks depend on the account: reload for the new one.
  // load() bumps the sequence, so a response still on its way for the old one is dropped.
  ctx.events.on('session:changed', function () {
    if (current) load(current);
  });

  return { open: open };
}

/** Merchant profile header (also used by the merchant console). */
export function profileCard(ctx, merchant) {
  const h = ctx.dom.h;
  const t = ctx.t;
  return h(
    'section',
    { class: 'discover-profile' },
    h(
      'div',
      { class: 'discover-profile-head' },
      categoryIcon(ctx, merchant.category, 'lg'),
      h(
        'div',
        { class: 'discover-profile-meta' },
        h('p', { class: 'discover-profile-partner' }, t('discover.merchant.partner')),
        h('h3', { class: 'discover-profile-name' }, merchant.name),
        h('p', { class: 'discover-profile-sub' }, [categoryLabel(t, merchant.category), merchant.area_label].filter(Boolean).join(' · '))
      )
    ),
    merchant.description ? h('p', { class: 'discover-profile-desc' }, merchant.description) : null,
    merchant.address ? h('p', { class: 'discover-profile-address' }, '📍 ' + merchant.address) : null
  );
}
