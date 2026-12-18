// features/discover/spot.js — "Add local spot" (POST /places): a local adds a place
// together with their first recommendation (ARCHITECTURE §1 "Local spots").
//
// The location starts at the user's position; "Pick on the map" moves it. For each
// location the form asks /me/context whether the user is a local there and only
// enables "Add spot" if so (the server checks the same rule).
// Edit mode (open({place})): the adder changes name, category, description or
// location of their own spot (PATCH /places/{id}); no rating / review fields.
// Emits data:changed {kind:'places'} after saving, then opens the place.

import { CATEGORIES, categoryLabel } from './shared.js';

export const SPOT_PANEL = 'discover-spot';

export function createSpotForm(app) {
  const ctx = app.ctx;
  const ui = ctx.ui;
  const h = ctx.dom.h;
  const t = ctx.t;
  let view = null; // {panel, loc, roleSeq, isLocal}

  function toggle() {
    if (ui.currentPanel() === SPOT_PANEL) close();
    else open();
  }

  function close() {
    if (ui.currentPanel() === SPOT_PANEL) ui.closePanel(SPOT_PANEL);
  }

  function open(opts) {
    const editing = opts && opts.place ? opts.place : null;
    const v = { roleSeq: 0, isLocal: false, loc: null, editing: editing };
    view = v;
    v.panel = ui.openPanel({
      id: SPOT_PANEL,
      title: editing ? t('discover.spot.editTitle', { name: editing.name }) : t('discover.spot.title'),
      content: h('div'),
      onClose: function () {
        ctx.map.cancelPick();
        if (app.setSpotActive) app.setSpotActive(false);
        if (view === v) view = null;
      },
    });
    if (app.setSpotActive && !editing) app.setSpotActive(true);
    render(v);
  }

  function render(v) {
    const editing = v.editing;
    const name = h('input', { class: 'input', id: 'discover-s-name', maxlength: 80, required: true, placeholder: t('discover.spot.namePlaceholder'), value: editing ? editing.name : '' });
    const category = h('select', { class: 'select', id: 'discover-s-category' }, CATEGORIES.map(function (c) {
      return h('option', { value: c.id, selected: editing ? editing.category === c.id : c.id === 'food' }, c.emoji + ' ' + categoryLabel(t, c.id));
    }));
    const description = h('textarea', { class: 'textarea', id: 'discover-s-desc', rows: 3, maxlength: 2000, required: true, placeholder: t('discover.spot.descriptionPlaceholder'), value: editing ? editing.description : '' });
    const stars = ui.starInput(0);
    const review = h('textarea', { class: 'textarea', id: 'discover-s-review', rows: 3, maxlength: 1000, required: true, placeholder: t('discover.spot.reviewPlaceholder') });
    const locText = h('span', { class: 'discover-loc-area' });
    const roleNote = h('p', { class: 'discover-spot-role muted' });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary', disabled: true }, t(editing ? 'discover.form.save' : 'discover.spot.submit'));

    function setLocation(loc) {
      v.loc = { lat: loc.lat, lng: loc.lng };
      v.isLocal = false;
      submit.disabled = true;
      locText.textContent = loc.lat.toFixed(5) + ', ' + loc.lng.toFixed(5);
      roleNote.className = 'discover-spot-role muted';
      roleNote.textContent = t('discover.spot.checking');
      const seq = ++v.roleSeq;
      ctx.api.get('/me/context', { lat: loc.lat, lng: loc.lng }).then(function (c) {
        if (view !== v || seq !== v.roleSeq) return; // a newer location was chosen
        locText.textContent = c.area_label;
        v.isLocal = c.role === 'local';
        submit.disabled = !v.isLocal;
        roleNote.className = 'discover-spot-role ' + (v.isLocal ? 'is-ok' : 'is-warn');
        roleNote.textContent = v.isLocal ? t('discover.spot.local') : t('discover.spot.notLocal');
      }).catch(function (err) {
        if (view === v && seq === v.roleSeq) {
          roleNote.textContent = '';
          ui.toastError(err);
        }
      });
    }

    async function pickOnMap() {
      const picked = await ctx.map.startPick(t('discover.spot.pickPrompt'));
      if (picked && view === v) setLocation(picked);
    }

    async function onSubmit(e) {
      e.preventDefault();
      if (!v.loc || !v.isLocal) return;
      if (editing) return saveEdit();
      const payload = {
        name: name.value.trim(),
        category: category.value,
        description: description.value.trim(),
        lat: v.loc.lat,
        lng: v.loc.lng,
        rating: stars.get(),
        review: review.value.trim(),
      };
      if (!payload.name || !payload.description || !payload.review) return ui.toast(t('discover.form.required'), { type: 'warning' });
      if (!payload.rating) return ui.toast(t('discover.review.needRating'), { type: 'warning' });
      submit.disabled = true;
      try {
        const res = await ctx.api.post('/places', payload);
        ui.toast(t('discover.spot.added', { name: res.place.name }), { type: 'success' });
        ctx.events.emit('data:changed', { kind: 'places' });
        if (view !== v) return; // closed meanwhile: don't open panels over what the user opened since
        close();
        app.openPlace(res.place.id);
      } catch (err) {
        submit.disabled = !v.isLocal;
        if (err && err.status === 409) ui.toast(t('discover.spot.duplicate'), { type: 'warning' });
        else ui.toastError(err);
      }
    }

    async function saveEdit() {
      const payload = { name: name.value.trim(), category: category.value, description: description.value.trim() };
      if (!payload.name || !payload.description) return ui.toast(t('discover.form.required'), { type: 'warning' });
      if (v.loc.lat !== editing.lat || v.loc.lng !== editing.lng) {
        payload.lat = v.loc.lat;
        payload.lng = v.loc.lng;
      }
      submit.disabled = true;
      try {
        const res = await ctx.api.patch('/places/' + encodeURIComponent(editing.id), payload);
        ui.toast(t('discover.console.updated', { name: res.place.name }), { type: 'success' });
        ctx.events.emit('data:changed', { kind: 'places' });
        if (view !== v) return; // closed meanwhile (see saveNew)
        close();
        app.openPlace(res.place.id);
      } catch (err) {
        submit.disabled = !v.isLocal;
        ui.toastError(err);
      }
    }

    function field(id, label, control) {
      return h('label', { class: 'field', for: id }, h('span', { class: 'field-label' }, label), control);
    }

    const body = v.panel.body;
    ctx.dom.clear(body);
    body.appendChild(h(
      'form',
      { class: 'discover-place-form', 'on:submit': onSubmit },
      editing ? null : h('p', { class: 'session-note' }, t('discover.spot.intro')),
      h(
        'div',
        { class: 'field discover-loc' },
        h('span', { class: 'field-label' }, t('discover.form.location')),
        h('p', { class: 'discover-loc-value' }, '📍 ', locText),
        roleNote,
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
      field('discover-s-name', t('discover.form.name'), name),
      field('discover-s-category', t('discover.form.category'), category),
      field('discover-s-desc', t('discover.spot.description'), description),
      editing ? null : h('div', { class: 'field' }, h('span', { class: 'field-label' }, t('discover.spot.rating')), stars.el),
      editing ? null : field('discover-s-review', t('discover.spot.review'), review),
      h('div', { class: 'discover-form-actions' }, submit)
    ));
    const start = editing || ctx.store.get().position || ctx.map.leaflet.getCenter();
    setLocation({ lat: start.lat, lng: start.lng });
    name.focus();
  }

  return { open: open, toggle: toggle, close: close };
}
