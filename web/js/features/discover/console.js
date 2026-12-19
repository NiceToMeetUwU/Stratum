// features/discover/console.js — merchant dashboard ("🏪 Merchant console").
// List view: profile + own places (view / edit / delete).
// Form view: create or edit a place; location from map.startPick, the current
// position, or by dragging the preview pin. After every change it emits
// data:changed {kind:'places'} so the map (and other features) reload.

import { categorySelect, errorState, EVENT, eventDurationField, field, focusIfMouse, loadingState, parseTags, placeCard, setPanelBody } from './shared.js';
import { profileCard } from './merchant.js';
import { createLocationField, resetLocationPick } from './location.js';

const CONSOLE_PANEL = 'discover-console';

export function createConsole(app) {
  const ctx = app.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;
  let view = null; // { panel, data }

  function isMerchant() {
    const me = ctx.store.get().me;
    return !!me && me.account_type === 'merchant';
  }

  function open() {
    if (!isMerchant()) {
      ui.toast(t('discover.console.notMerchant'), { type: 'warning' });
      return;
    }
    const v = { loadSeq: 0 };
    v.panel = ui.openPanel({
      id: CONSOLE_PANEL,
      title: t('discover.console.title'),
      wide: true,
      content: loadingState(ctx),
      onClose: function () {
        if (view !== v) return;
        view = null;
        resetLocationPick(ctx);
      },
    });
    view = v;
    loadList(v);
  }

  /** Account switched: close for non-merchants, reload for the new merchant. */
  function onSessionChanged() {
    if (!view) return;
    if (isMerchant()) loadList(view);
    else ui.closePanel(CONSOLE_PANEL);
  }

  function setBody(v, node) {
    setPanelBody(ctx, v.panel, node, true);
  }

  // ---- list view --------------------------------------------------------------
  // v.loadSeq guards against an account switch while /merchant/me is in flight:
  // onSessionChanged() calls loadList again, and the older response is dropped.
  async function loadList(v) {
    const seq = ++v.loadSeq;
    resetLocationPick(ctx);
    v.panel.setTitle(t('discover.console.title'));
    setBody(v, loadingState(ctx));
    try {
      const data = await ctx.api.get('/merchant/me');
      if (view !== v || seq !== v.loadSeq) return;
      v.data = data;
      renderList(v);
    } catch (err) {
      if (view !== v || seq !== v.loadSeq) return;
      if (err.status === 403) {
        ui.closePanel(CONSOLE_PANEL);
        ui.toast(t('discover.console.notMerchant'), { type: 'warning' });
        return;
      }
      setBody(v, errorState(ctx, t('discover.console.loadFailed'), function () { loadList(v); }));
      ui.toastError(err, t('discover.console.loadFailed'));
    }
  }

  function renderList(v) {
    const places = v.data.places;
    const backToConsole = { label: t('discover.console.title'), fn: open };
    setBody(v, h(
      'div',
      { class: 'discover-console' },
      profileCard(ctx, v.data.merchant),
      h('p', { class: 'discover-console-intro muted' }, t('discover.console.intro')),
      h('button', { type: 'button', class: 'btn btn--primary btn--block', 'on:click': function () { renderForm(v, null); } }, t('discover.console.add')),
      h('h3', { class: 'discover-section-title' }, t('discover.console.myPlaces', { n: places.length })),
      places.length
        ? h('ul', { class: 'discover-list' }, places.map(function (place) {
          return placeCard(ctx, place, {
            showMerchant: false,
            showDistance: false,
            onClick: function (p) { app.showPlace(p, { back: backToConsole }); },
            actions: [
              h('button', { type: 'button', class: 'btn btn--sm btn--ghost', 'on:click': function () { renderForm(v, place); } }, t('discover.console.edit')),
              h('button', { type: 'button', class: 'btn btn--sm btn--ghost discover-danger', 'on:click': function () { removePlace(v, place); } }, t('discover.console.delete')),
            ],
          });
        }))
        : h('p', { class: 'empty-state' }, t('discover.console.empty'))
    ));
  }

  async function removePlace(v, place) {
    const ok = await ui.confirm(t('discover.console.confirmDelete', { name: place.name }), { danger: true, okLabel: t('core.delete') });
    if (!ok) return;
    try {
      await ctx.api.del('/merchant/places/' + encodeURIComponent(place.id));
      ui.toast(t('discover.console.deleted', { name: place.name }), { type: 'success' });
      ctx.events.emit('data:changed', { kind: 'places' });
      if (view === v) loadList(v);
    } catch (err) {
      ui.toastError(err);
    }
  }

  // ---- form view (create / edit) ------------------------------------------------
  function renderForm(v, place) {
    const editing = !!place;
    const start = editing ? place : ctx.store.get().position || ctx.map.leaflet.getCenter();

    const name = h('input', { class: 'input', id: 'discover-f-name', maxlength: 80, required: true, placeholder: t('discover.form.namePlaceholder'), value: editing ? place.name : '' });
    const category = categorySelect(ctx, 'discover-f-category', editing ? place.category : 'food',
      editing ? (place.category === EVENT ? 'only' : 'no') : 'yes');
    const duration = eventDurationField(ctx, category, editing ? place : null);
    const description = h('textarea', { class: 'textarea', id: 'discover-f-desc', rows: 5, maxlength: 2000, required: true, placeholder: t('discover.form.descriptionPlaceholder'), value: editing ? place.description : '' });
    const tags = h('input', { class: 'input', id: 'discover-f-tags', placeholder: t('discover.form.tagsPlaceholder'), value: editing ? place.tags.join(', ') : '' });
    const gem = h('input', { type: 'checkbox', class: 'switch-input', checked: editing ? place.hidden_gem : true });
    const location = createLocationField(ctx, {
      label: t('discover.form.location'),
      pickPrompt: t('discover.form.pickPrompt'),
      pin: '📍',
      isOpen: function () { return view === v; },
      onChange: function () {},
    });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, t(editing ? 'discover.form.save' : 'discover.form.create'));
    const back = h('button', { type: 'button', class: 'discover-back', 'on:click': function () { loadList(v); } }, t('discover.form.back'));

    async function onSubmit(e) {
      e.preventDefault();
      const loc = location.get();
      const payload = {
        name: name.value.trim(),
        category: category.disabled ? undefined : category.value,
        duration_days: duration.days() || undefined,
        description: description.value.trim(),
        tags: parseTags(tags.value),
        hidden_gem: gem.checked,
        lat: loc.lat,
        lng: loc.lng,
      };
      if (!payload.name || !payload.description) return ui.toast(t('discover.form.required'), { type: 'warning' });
      submit.disabled = true;
      submit.textContent = t('discover.form.saving');
      try {
        const res = editing
          ? await ctx.api.patch('/merchant/places/' + encodeURIComponent(place.id), payload)
          : await ctx.api.post('/merchant/places', payload);
        ui.toast(t(editing ? 'discover.console.updated' : 'discover.console.created', { name: res.place.name }), { type: 'success' });
        app.keepPlace(res.place);
        ctx.events.emit('data:changed', { kind: 'places' });
        if (view === v) loadList(v);
      } catch (err) {
        submit.disabled = false;
        submit.textContent = t(editing ? 'discover.form.save' : 'discover.form.create');
        ui.toastError(err);
      }
    }

    v.panel.setTitle(editing ? t('discover.form.editTitle', { name: place.name }) : t('discover.form.addTitle'));
    setBody(v, h(
      'form',
      { class: 'discover-place-form', 'on:submit': onSubmit },
      back,
      field(ctx, 'discover-f-name', t('discover.form.name'), name),
      field(ctx, 'discover-f-category', t('discover.form.category'), category),
      duration.el,
      field(ctx, 'discover-f-desc', t('discover.form.description'), description),
      field(ctx, 'discover-f-tags', t('discover.form.tags'), tags),
      h('label', { class: 'switch discover-gem-switch' }, gem, h('span', { class: 'switch-track', 'aria-hidden': 'true' }), h('span', { class: 'switch-label' }, t('discover.form.hiddenGem'))),
      location.el,
      h('div', { class: 'discover-form-actions' }, submit)
    ));
    location.set(start);
    focusIfMouse(name, back); // the button that opened this form is gone
  }

  return { open: open, onSessionChanged: onSessionChanged, isMerchant: isMerchant };
}
