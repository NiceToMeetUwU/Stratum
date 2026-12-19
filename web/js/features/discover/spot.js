// features/discover/spot.js — "Add local spot" (POST /places): a local adds a place
// together with their first recommendation (ARCHITECTURE §1 "Local spots").
//
// The location starts at the user's position; "Pick on the map" (or dragging the
// preview pin, which shows the chosen category) moves it. For each
// location the form asks /me/context whether the user is a local there and only
// enables "Add spot" if so (the server checks the same rule).
// The spot has one text: the recommendation, saved as its first review (the place's
// description stays empty). Edit mode (open({place})): the adder changes name,
// category or location of their own spot (PATCH /places/{id}); a description only
// shows up for older spots that have one. No rating / review fields there.
// Emits data:changed {kind:'places'} after saving, then opens the place.

import { categoryEmoji, categorySelect, EVENT, eventDurationField, field, focusIfMouse, setPanelBody } from './shared.js';
import { createLocationField, resetLocationPick } from './location.js';

const SPOT_PANEL = 'discover-spot';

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
        resetLocationPick(ctx);
        app.setSpotActive(false);
        if (view === v) view = null;
      },
    });
    if (!editing) app.setSpotActive(true);
    render(v);
  }

  function render(v) {
    const editing = v.editing;
    const name = h('input', { class: 'input', id: 'discover-s-name', maxlength: 80, required: true, placeholder: t('discover.spot.namePlaceholder'), value: editing ? editing.name : '' });
    // An event stays an event and a place never becomes one (the server checks the same).
    const category = categorySelect(ctx, 'discover-s-category', editing ? editing.category : 'food',
      editing ? (editing.category === EVENT ? 'only' : 'no') : 'yes');
    const duration = eventDurationField(ctx, category, editing);
    // Older spots (and the seeded ones) have a description; new ones keep all text in the review.
    const description = editing && editing.description
      ? h('textarea', { class: 'textarea', id: 'discover-s-desc', rows: 3, maxlength: 2000, required: true, placeholder: t('discover.spot.descriptionPlaceholder'), value: editing.description })
      : null;
    const stars = ui.starInput(0);
    const review = h('textarea', { class: 'textarea', id: 'discover-s-review', rows: 4, maxlength: 1000, required: true, placeholder: t('discover.spot.reviewPlaceholder') });
    const roleNote = h('p', { class: 'discover-spot-role muted' });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary', disabled: true }, t(editing ? 'discover.form.save' : 'discover.spot.submit'));
    const location = createLocationField(ctx, {
      label: t('discover.form.location'),
      pickPrompt: t('discover.spot.pickPrompt'),
      note: roleNote,
      pin: categoryEmoji(category.value),
      isOpen: function () { return view === v; },
      onChange: checkRole,
    });
    category.addEventListener('change', function () { location.setPin(categoryEmoji(category.value)); });

    /** Is the user a local at this spot? Only then can it be saved (the server checks the same). */
    function checkRole(loc) {
      v.loc = loc;
      v.isLocal = false;
      submit.disabled = true;
      roleNote.className = 'discover-spot-role muted';
      roleNote.textContent = t('discover.spot.checking');
      const seq = ++v.roleSeq;
      ctx.api.get('/me/context', { lat: loc.lat, lng: loc.lng }).then(function (c) {
        if (view !== v || seq !== v.roleSeq) return; // a newer location was chosen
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

    async function onSubmit(e) {
      e.preventDefault();
      if (!v.loc || !v.isLocal) return;
      if (editing) return saveEdit();
      const payload = {
        name: name.value.trim(),
        category: category.value,
        lat: v.loc.lat,
        lng: v.loc.lng,
        duration_days: duration.days() || undefined,
        rating: stars.get(),
        review: review.value.trim(),
      };
      if (!payload.name || !payload.review) return ui.toast(t('discover.form.required'), { type: 'warning' });
      if (!payload.rating) return ui.toast(t('discover.review.needRating'), { type: 'warning' });
      submit.disabled = true;
      try {
        const res = await ctx.api.post('/places', payload);
        ui.toast(t('discover.spot.added', { name: res.place.name }), { type: 'success' });
        app.keepPlace(res.place);
        ctx.events.emit('data:changed', { kind: 'places' });
        if (view !== v) return; // closed meanwhile: don't open panels over what the user opened since
        close();
        app.showPlace(res.place);
      } catch (err) {
        submit.disabled = !v.isLocal;
        if (err && err.status === 409) ui.toast(t('discover.spot.duplicate'), { type: 'warning' });
        else ui.toastError(err);
      }
    }

    async function saveEdit() {
      const payload = { name: name.value.trim() };
      if (!category.disabled) payload.category = category.value;
      if (duration.days()) payload.duration_days = duration.days();
      if (description) payload.description = description.value.trim();
      if (!payload.name || payload.description === '') return ui.toast(t('discover.form.required'), { type: 'warning' });
      if (v.loc.lat !== editing.lat || v.loc.lng !== editing.lng) {
        payload.lat = v.loc.lat;
        payload.lng = v.loc.lng;
      }
      submit.disabled = true;
      try {
        const res = await ctx.api.patch('/places/' + encodeURIComponent(editing.id), payload);
        ui.toast(t('discover.console.updated', { name: res.place.name }), { type: 'success' });
        app.keepPlace(res.place);
        ctx.events.emit('data:changed', { kind: 'places' });
        if (view !== v) return; // closed meanwhile (see saveNew)
        close();
        app.showPlace(res.place);
      } catch (err) {
        submit.disabled = !v.isLocal;
        ui.toastError(err);
      }
    }

    setPanelBody(ctx, v.panel, h(
      'form',
      { class: 'discover-place-form', 'on:submit': onSubmit },
      editing ? null : h('p', { class: 'discover-spot-intro' }, t('discover.spot.intro')),
      location.el,
      field(ctx, 'discover-s-name', t('discover.form.name'), name),
      field(ctx, 'discover-s-category', t('discover.form.category'), category),
      duration.el,
      description ? field(ctx, 'discover-s-desc', t('discover.spot.description'), description) : null,
      editing ? null : h('div', { class: 'field' }, h('span', { class: 'field-label' }, t('discover.spot.rating')), stars.el),
      editing ? null : field(ctx, 'discover-s-review', t('discover.spot.review'), review),
      h('div', { class: 'discover-form-actions' }, submit)
    ));
    location.set(editing || ctx.store.get().position || ctx.map.leaflet.getCenter());
    focusIfMouse(name);
  }

  return { open: open, toggle: toggle, close: close };
}
