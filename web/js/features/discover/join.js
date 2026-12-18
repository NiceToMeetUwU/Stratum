// features/discover/join.js — shop sign-up ("🏪 For shop owners").
// Shown to everyone who is not a merchant yet. A signed-in member enters the shop code from the
// Stratum team, the shop's name, type, a short line and its spot (map.startPick, the current
// position, or by dragging the preview pin). POST /merchant/join turns the account into a shop;
// then /me is reloaded, me + context:null are set in one store.set and session:changed is
// emitted (ARCHITECTURE §5), so every feature sees the new merchant account and the merchant
// console FAB replaces this one. Demo (seed) accounts are refused by the server.

import { CATEGORIES, categoryLabel } from './shared.js';
import { PIN_ANCHOR, PIN_SIZE } from './markers.js';

export const JOIN_PANEL = 'discover-join';
const PREVIEW_LAYER = 'discover.joinPick';

/** Known refusals of POST /merchant/join → i18n key (the server's detail strings are English). */
function refusalKey(err) {
  if (!err) return null;
  const detail = String(err.detail || '');
  if (err.status === 401) return 'discover.join.signInFirst';
  if (err.status === 409) return 'discover.join.errAlready';
  if (err.status === 403 && detail.indexOf('Demo accounts') === 0) return 'discover.join.errDemo';
  if (err.status === 403 && detail.indexOf('Shop sign-up is not open') === 0) return 'discover.join.errClosed';
  if (err.status === 403 && detail.indexOf('This shop code is not valid') === 0) return 'discover.join.errCode';
  return null;
}

export function createJoin(app) {
  const ctx = app.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;
  const previewLayer = ctx.map.layer(PREVIEW_LAYER);
  let view = null; // { panel, seq }

  function open() {
    const v = { seq: 0 };
    v.panel = ui.openPanel({
      id: JOIN_PANEL,
      title: t('discover.join.title'),
      content: h('div'),
      onClose: function () {
        if (view !== v) return;
        view = null;
        v.seq++; // a sign-up still in flight must not touch a closed panel
        clearPreview();
        ctx.map.cancelPick();
        app.setJoinActive(false);
      },
    });
    view = v;
    app.setJoinActive(true);
    render(v);
  }

  function toggle() {
    if (ui.currentPanel() === JOIN_PANEL) ui.closePanel(JOIN_PANEL);
    else open();
  }

  /** Account switched: redraw for the new account (signed out, member, or now a shop). */
  function onSessionChanged() {
    if (!view) return;
    view.seq++;
    const me = ctx.store.get().me;
    if (me && me.account_type === 'merchant') ui.closePanel(JOIN_PANEL);
    else render(view);
  }

  function setBody(v, node) {
    ctx.dom.clear(v.panel.body);
    v.panel.body.appendChild(node);
    v.panel.body.scrollTop = 0;
  }

  function introBlock() {
    return h(
      'div',
      { class: 'discover-join-intro' },
      h('p', null, t('discover.join.intro')),
      h(
        'ol',
        { class: 'discover-join-steps' },
        h('li', null, t('discover.join.step1')),
        h('li', null, t('discover.join.step2')),
        h('li', null, t('discover.join.step3'))
      )
    );
  }

  function render(v) {
    clearPreview();
    ctx.map.cancelPick();
    const me = ctx.store.get().me;
    if (!me) {
      setBody(v, h('div', null, introBlock(), h('p', { class: 'discover-join-note' }, t('discover.join.signInFirst'))));
      return;
    }
    renderForm(v);
  }

  // ---- sign-up form -------------------------------------------------------------
  function renderForm(v) {
    const start = ctx.store.get().position || ctx.map.leaflet.getCenter();
    let loc = { lat: start.lat, lng: start.lng };

    const code = h('input', {
      class: 'input', id: 'discover-j-code', maxlength: 64, required: true, autocomplete: 'off',
      autocapitalize: 'characters', spellcheck: 'false', placeholder: t('discover.join.codePlaceholder'),
    });
    const name = h('input', { class: 'input', id: 'discover-j-name', maxlength: 80, required: true, placeholder: t('discover.join.namePlaceholder') });
    const category = h('select', { class: 'select', id: 'discover-j-category' }, CATEGORIES.map(function (c) {
      return h('option', { value: c.id, selected: c.id === 'cafe' }, c.emoji + ' ' + categoryLabel(t, c.id));
    }));
    const description = h('textarea', { class: 'textarea', id: 'discover-j-desc', rows: 3, maxlength: 500, placeholder: t('discover.join.descriptionPlaceholder') });
    const locText = h('span', { class: 'discover-loc-coords' });
    const locArea = h('span', { class: 'discover-loc-area muted' });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, t('discover.join.submit'));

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
      const picked = await ctx.map.startPick(t('discover.join.pickPrompt'));
      if (picked && view === v) setLocation(picked);
    }

    function resetSubmit() {
      submit.disabled = false;
      submit.textContent = t('discover.join.submit');
    }

    async function onSubmit(e) {
      e.preventDefault();
      const payload = {
        code: code.value.trim(),
        name: name.value.trim(),
        category: category.value,
        description: description.value.trim(),
        lat: loc.lat,
        lng: loc.lng,
      };
      if (!payload.code || !payload.name) return ui.toast(t('discover.join.required'), { type: 'warning' });
      const ok = await ui.confirm(t('discover.join.confirm', { name: payload.name }), { okLabel: t('discover.join.submit') });
      if (!ok || view !== v) return;
      const seq = ++v.seq;
      // The session lives in an HttpOnly cookie (ARCHITECTURE "Authentication"), so the account is identified by me.id.
      const meId = (ctx.store.get().me || {}).id;
      submit.disabled = true;
      submit.textContent = t('discover.join.sending');
      try {
        const res = await ctx.api.post('/merchant/join', payload);
        const me = await ctx.api.get('/me');
        // Another account may have signed in meanwhile: its session events are already handled.
        if ((ctx.store.get().me || {}).id !== meId || !me || me.id !== meId) return;
        ctx.store.set({ me: me, context: null });
        ctx.events.emit('session:changed', { me: me });
        ctx.events.emit('data:changed', { kind: 'places' });
        ui.toast(t('discover.join.done', { name: res.merchant.name }), { type: 'success', duration: 5000 });
        app.openConsole();
      } catch (err) {
        if (seq !== v.seq || view !== v) return;
        resetSubmit();
        const key = refusalKey(err);
        if (key) ui.toast(t(key), { type: 'error', duration: 6000 });
        else ui.toastError(err);
      }
    }

    function field(id, label, control, hint) {
      return h('label', { class: 'field', for: id },
        h('span', { class: 'field-label' }, label),
        control,
        hint ? h('span', { class: 'field-hint muted' }, hint) : null);
    }

    setBody(v, h(
      'form',
      { class: 'discover-place-form discover-join-form', 'on:submit': onSubmit },
      introBlock(),
      h('p', { class: 'discover-join-note' }, t('discover.join.ownAccount')),
      field('discover-j-code', t('discover.join.code'), code, t('discover.join.codeHint')),
      field('discover-j-name', t('discover.join.name'), name),
      field('discover-j-category', t('discover.join.category'), category),
      field('discover-j-desc', t('discover.join.description'), description),
      h(
        'div',
        { class: 'field discover-loc' },
        h('span', { class: 'field-label' }, t('discover.join.location')),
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
      h('p', { class: 'discover-join-note' }, t('discover.join.reviewNote')),
      h('div', { class: 'discover-form-actions' }, submit)
    ));
    setLocation(loc);
    code.focus();
  }

  // ---- preview pin (draggable) -------------------------------------------------
  function showPreview(loc, onMove) {
    clearPreview();
    const el = h('div', { class: 'discover-pin discover-pin--preview' }, h('span', { class: 'discover-pin-emoji' }, '🏪'));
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

  return { open: open, toggle: toggle, onSessionChanged: onSessionChanged };
}
