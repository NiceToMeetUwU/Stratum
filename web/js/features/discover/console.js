// features/discover/console.js — merchant dashboard ("🏪 Merchant console").
// List view: profile + own places (view / edit / delete).
// Form view: create or edit a place; location from map.startPick, the current
// position, or by dragging the preview pin. After every change it emits
// data:changed {kind:'places'} so the map (and other features) reload.

import { CATEGORIES, categoryLabel, errorState, loadingState, parseTags, placeCard } from './shared.js';
import { profileCard } from './merchant.js';
import { PIN_ANCHOR, PIN_SIZE } from './markers.js';

export const CONSOLE_PANEL = 'discover-console';
const PREVIEW_LAYER = 'discover.pick';

export function createConsole(app) {
  const ctx = app.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;
  const previewLayer = ctx.map.layer(PREVIEW_LAYER);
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
        clearPreview();
        ctx.map.cancelPick();
        app.setConsoleActive(false);
      },
    });
    view = v;
    app.setConsoleActive(true);
    loadList(v);
  }

  function toggle() {
    if (ui.currentPanel() === CONSOLE_PANEL) ui.closePanel(CONSOLE_PANEL);
    else open();
  }

  /** Account switched: close for non-merchants, reload for the new merchant. */
  function onSessionChanged() {
    if (!view) return;
    if (isMerchant()) loadList(view);
    else ui.closePanel(CONSOLE_PANEL);
  }

  function setBody(v, node) {
    ctx.dom.clear(v.panel.body);
    v.panel.body.appendChild(node);
    v.panel.body.scrollTop = 0;
  }

  // ---- list view --------------------------------------------------------------
  // v.loadSeq guards against an account switch while /merchant/me is in flight:
  // onSessionChanged() calls loadList again, and the older response is dropped.
  async function loadList(v) {
    const seq = ++v.loadSeq;
    clearPreview();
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
    let loc = { lat: start.lat, lng: start.lng };

    const name = h('input', { class: 'input', id: 'discover-f-name', maxlength: 80, required: true, placeholder: t('discover.form.namePlaceholder'), value: editing ? place.name : '' });
    const category = h('select', { class: 'select', id: 'discover-f-category' }, CATEGORIES.map(function (c) {
      return h('option', { value: c.id, selected: editing ? place.category === c.id : c.id === 'food' }, c.emoji + ' ' + categoryLabel(t, c.id));
    }));
    const description = h('textarea', { class: 'textarea', id: 'discover-f-desc', rows: 5, maxlength: 2000, required: true, placeholder: t('discover.form.descriptionPlaceholder'), value: editing ? place.description : '' });
    const tags = h('input', { class: 'input', id: 'discover-f-tags', placeholder: t('discover.form.tagsPlaceholder'), value: editing ? place.tags.join(', ') : '' });
    const gem = h('input', { type: 'checkbox', class: 'switch-input', checked: editing ? place.hidden_gem : true });
    const locText = h('span', { class: 'discover-loc-coords' });
    const locArea = h('span', { class: 'discover-loc-area muted' });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, t(editing ? 'discover.form.save' : 'discover.form.create'));

    function setLocation(next) {
      loc = { lat: next.lat, lng: next.lng };
      locText.textContent = loc.lat.toFixed(5) + ', ' + loc.lng.toFixed(5);
      locArea.textContent = '';
      showPreview(loc, setLocation);
      ctx.api.get('/areas/label', { lat: loc.lat, lng: loc.lng })
        .then(function (res) { if (loc.lat === next.lat && loc.lng === next.lng) locArea.textContent = res.area_label; })
        .catch(function () { /* the label is only a hint */ });
    }

    async function pickOnMap() {
      const picked = await ctx.map.startPick(t('discover.form.pickPrompt'));
      if (picked && view === v) setLocation(picked);
    }

    async function onSubmit(e) {
      e.preventDefault();
      const payload = {
        name: name.value.trim(),
        category: category.value,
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
        ctx.events.emit('data:changed', { kind: 'places' });
        if (view === v) loadList(v);
      } catch (err) {
        submit.disabled = false;
        submit.textContent = t(editing ? 'discover.form.save' : 'discover.form.create');
        ui.toastError(err);
      }
    }

    function field(id, label, control) {
      return h('label', { class: 'field', for: id }, h('span', { class: 'field-label' }, label), control);
    }

    v.panel.setTitle(editing ? t('discover.form.editTitle', { name: place.name }) : t('discover.form.addTitle'));
    setBody(v, h(
      'form',
      { class: 'discover-place-form', 'on:submit': onSubmit },
      h('button', { type: 'button', class: 'discover-back', 'on:click': function () { ctx.map.cancelPick(); loadList(v); } }, t('discover.form.back')),
      field('discover-f-name', t('discover.form.name'), name),
      field('discover-f-category', t('discover.form.category'), category),
      field('discover-f-desc', t('discover.form.description'), description),
      field('discover-f-tags', t('discover.form.tags'), tags),
      h('label', { class: 'switch discover-gem-switch' }, gem, h('span', { class: 'switch-track', 'aria-hidden': 'true' }), h('span', { class: 'switch-label' }, t('discover.form.hiddenGem'))),
      h(
        'div',
        { class: 'field discover-loc' },
        h('span', { class: 'field-label' }, t('discover.form.location')),
        h('p', { class: 'discover-loc-value' }, '📍 ', locText, ' ', locArea),
        h(
          'div',
          { class: 'discover-loc-actions' },
          h('button', { type: 'button', class: 'btn btn--sm', 'on:click': pickOnMap }, t('discover.form.pickOnMap')),
          h('button', {
            type: 'button',
            class: 'btn btn--sm btn--ghost',
            'on:click': function () {
              const p = ctx.store.get().position;
              if (p) setLocation(p);
            },
          }, t('discover.form.useCurrent'))
        )
      ),
      h('div', { class: 'discover-form-actions' }, submit)
    ));
    setLocation(loc);
    name.focus();
  }

  // ---- preview pin (draggable) -------------------------------------------------
  function showPreview(loc, onMove) {
    clearPreview();
    const el = h('div', { class: 'discover-pin discover-pin--preview' }, h('span', { class: 'discover-pin-emoji' }, '📍'));
    const marker = L.marker([loc.lat, loc.lng], {
      icon: L.divIcon({ className: 'discover-pin-wrap', html: el, iconSize: PIN_SIZE, iconAnchor: PIN_ANCHOR }),
      draggable: true,
      zIndexOffset: 900,
    });
    marker.on('dragend', function () {
      const ll = marker.getLatLng();
      onMove({ lat: ll.lat, lng: ll.lng });
    });
    marker.addTo(previewLayer);
    if (ctx.map.leaflet && !ctx.map.leaflet.hasLayer(previewLayer)) previewLayer.addTo(ctx.map.leaflet);
    if (ctx.map.leaflet && !ctx.map.leaflet.getBounds().contains([loc.lat, loc.lng])) ctx.map.flyTo(loc.lat, loc.lng);
  }

  function clearPreview() {
    previewLayer.clearLayers();
  }

  return { open: open, toggle: toggle, onSessionChanged: onSessionChanged, isMerchant: isMerchant };
}
