// features/discover/spot.js — "Add local spot" (POST /places): a member, local or
// traveler, adds a place together with their first recommendation (ARCHITECTURE §1
// "Local spots").
//
// The 50 m rule: the location starts at the user's position, inside a 50 m circle
// around it; "Pick on the map" and dragging the preview pin (which shows the chosen
// category) move it, but never out of that circle (location.js `reach`). The request
// sends the position as here_lat / here_lng; the server checks the same rule.
// For each location the form asks /me/context whether the user is a local there, only
// to say what the spot will be: a local pick right away, or a traveler tip until a
// local reviews it (nothing is blocked on it).
// The spot has one text: the recommendation, saved as its first review (the place's
// description stays empty). Edit mode (open({place})): the adder changes name,
// category or location of their own spot (PATCH /places/{id}); the pin starts at the
// spot, and moving it follows the same 50 m rule. A description only shows up for
// older spots that have one. No rating / review fields there.
// A new spot may carry one photo (photo.js: shrunk to a JPEG on the device); edit mode
// has no photo field.
// Emits data:changed {kind:'places'} after saving, then opens the place.

import { ADD_SPOT_RADIUS_M, categoryEmoji, categorySelect, EVENT, eventDurationField, field, focusIfMouse, setPanelBody } from './shared.js';
import { createLocationField, resetLocationPick } from './location.js';
import { createPhotoField } from './photo.js';

const SPOT_PANEL = 'discover-spot';

export function createSpotForm(app) {
  const ctx = app.ctx;
  const ui = ctx.ui;
  const h = ctx.dom.h;
  const t = ctx.t;
  let view = null; // {panel, loc, location, roleSeq, editing}

  function toggle() {
    if (ui.currentPanel() === SPOT_PANEL) close();
    else open();
  }

  function close() {
    if (ui.currentPanel() === SPOT_PANEL) ui.closePanel(SPOT_PANEL);
  }

  function open(opts) {
    const editing = opts && opts.place ? opts.place : null;
    const v = { roleSeq: 0, loc: null, location: null, editing: editing };
    view = v;
    v.panel = ui.openPanel({
      id: SPOT_PANEL,
      title: editing ? t('discover.spot.editTitle', { name: editing.name }) : t('discover.spot.title'),
      content: h('div'),
      onClose: function () {
        if (v.location) v.location.destroy();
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
    const photo = editing ? null : createPhotoField(ctx);
    const roleNote = h('p', { class: 'discover-spot-role muted' });
    const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, t(editing ? 'discover.form.save' : 'discover.spot.submit'));
    const reach = { dist: ctx.geo.formatDistance(ADD_SPOT_RADIUS_M) };
    const location = createLocationField(ctx, {
      label: t('discover.form.location'),
      pickPrompt: t('discover.spot.pickPrompt', reach),
      note: roleNote,
      pin: categoryEmoji(category.value),
      reach: { radiusM: ADD_SPOT_RADIUS_M, follow: !editing },
      isOpen: function () { return view === v; },
      onChange: editing ? function (loc) { v.loc = loc; } : checkRole,
    });
    v.location = location;
    category.addEventListener('change', function () { location.setPin(categoryEmoji(category.value)); });
    if (editing) roleNote.textContent = t('discover.spot.moveHint', reach);

    /** Is the user a local at this spot? Says what the spot will be (nothing is blocked on it). */
    function checkRole(loc) {
      v.loc = loc;
      roleNote.className = 'discover-spot-role muted';
      roleNote.textContent = t('discover.spot.checking');
      const seq = ++v.roleSeq;
      ctx.api.get('/me/context', { lat: loc.lat, lng: loc.lng }).then(function (c) {
        if (view !== v || seq !== v.roleSeq) return; // a newer location was chosen
        const local = c.role === 'local';
        roleNote.className = 'discover-spot-role ' + (local ? 'is-ok' : 'is-tip');
        roleNote.textContent = local ? t('discover.spot.local') : t('discover.spot.traveler');
      }).catch(function () {
        // Only a hint: the spot can be added either way.
        if (view === v && seq === v.roleSeq) roleNote.textContent = '';
      });
    }

    /** where the user is now, for the 50 m rule; null (and a toast) without a position. */
    function herePayload() {
      const pos = ctx.store.get().position;
      if (!pos) {
        ui.toast(t('discover.spot.needPosition'), { type: 'warning' });
        return null;
      }
      return { here_lat: pos.lat, here_lng: pos.lng };
    }

    /** A save failed: the 50 m rule (403) gets its own message. */
    function saveFailed(err) {
      if (err && err.status === 403 && /too far/i.test(err.detail || '')) {
        ui.toast(t('discover.spot.tooFar', reach), { type: 'warning' });
      } else {
        ui.toastError(err);
      }
    }

    async function onSubmit(e) {
      e.preventDefault();
      if (!v.loc) return;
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
      if (photo.busy()) return ui.toast(t('discover.spot.photoBusy'), { type: 'warning' });
      if (photo.value()) payload.photo = { data: photo.value() };
      const here = herePayload();
      if (!here) return;
      payload.here_lat = here.here_lat;
      payload.here_lng = here.here_lng;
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
        submit.disabled = false;
        if (err && err.status === 409) ui.toast(t('discover.spot.duplicate'), { type: 'warning' });
        else saveFailed(err);
      }
    }

    async function saveEdit() {
      const payload = { name: name.value.trim() };
      if (!category.disabled) payload.category = category.value;
      if (duration.days()) payload.duration_days = duration.days();
      if (description) payload.description = description.value.trim();
      if (!payload.name || payload.description === '') return ui.toast(t('discover.form.required'), { type: 'warning' });
      if (v.loc.lat !== editing.lat || v.loc.lng !== editing.lng) {
        const here = herePayload(); // a move follows the 50 m rule
        if (!here) return;
        payload.lat = v.loc.lat;
        payload.lng = v.loc.lng;
        payload.here_lat = here.here_lat;
        payload.here_lng = here.here_lng;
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
        submit.disabled = false;
        saveFailed(err);
      }
    }

    setPanelBody(ctx, v.panel, h(
      'form',
      { class: 'discover-place-form', 'on:submit': onSubmit },
      editing ? null : h('p', { class: 'discover-spot-intro' }, t('discover.spot.intro', reach)),
      location.el,
      field(ctx, 'discover-s-name', t('discover.form.name'), name),
      field(ctx, 'discover-s-category', t('discover.form.category'), category),
      duration.el,
      description ? field(ctx, 'discover-s-desc', t('discover.spot.description'), description) : null,
      editing ? null : h('div', { class: 'field' }, h('span', { class: 'field-label' }, t('discover.spot.rating')), stars.el),
      editing ? null : field(ctx, 'discover-s-review', t('discover.spot.review'), review),
      photo ? photo.el : null,
      h('div', { class: 'discover-form-actions' }, submit)
    ));
    // An edited spot starts where it is (not pulled into the circle unless the user moves it).
    location.set(editing || ctx.store.get().position || ctx.map.leaflet.getCenter(), true);
    focusIfMouse(name);
  }

  return { open: open, toggle: toggle, close: close };
}
