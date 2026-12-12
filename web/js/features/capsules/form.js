// features/capsules/form.js — "✉️ 留下膠囊" form (POST /capsules).
// Rendered in a panel (not a modal) so the live unlock-radius preview on the map
// stays visible and the map stays clickable for map.startPick().

import { PANEL_IDS, isDesktop, localDateToIso, todayLocal } from './util.js';

const TITLE_MAX = 80;
const BODY_MAX = 2000;
const PLACE_MAX = 80;
const RADIUS = { min: 50, max: 1000, step: 10, initial: 150 };
const PREVIEW_LAYER = 'capsules.preview';

export function createForm(feature) {
  const ctx = feature.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;
  const previewLayer = ctx.map.layer(PREVIEW_LAYER);

  // Draft of the open form: {location, picked, radius, visibility, refs}; null when closed.
  let draft = null;

  // ---- map preview -------------------------------------------------------

  function drawPreview() {
    previewLayer.clearLayers();
    if (!draft) return;
    const ll = [draft.location.lat, draft.location.lng];
    L.circle(ll, {
      radius: draft.radius,
      className: 'capsule-radius capsule-radius--preview',
      weight: 2,
      fillOpacity: 0.12,
      interactive: false,
    }).addTo(previewLayer);
    L.marker(ll, {
      icon: L.divIcon({
        className: 'capsule-marker capsule-marker--preview',
        html: '<span class="capsule-pin"><span class="capsule-pin-glyph">✉️</span></span>',
        iconSize: [40, 46],
        iconAnchor: [20, 44],
      }),
      interactive: false,
      keyboard: false,
      zIndexOffset: 900,
    }).addTo(previewLayer);
    if (!ctx.map.leaflet.hasLayer(previewLayer)) previewLayer.addTo(ctx.map.leaflet);
  }

  /** Frame the preview circle in the part of the map not covered by the panel. */
  function fitPreview() {
    if (!draft || !ctx.map.leaflet) return;
    const bounds = L.latLng(draft.location.lat, draft.location.lng).toBounds(draft.radius * 2.4);
    const padBottomRight = isDesktop() ? [460, 40] : [20, Math.round(window.innerHeight * 0.6)];
    ctx.map.leaflet.fitBounds(bounds, { paddingTopLeft: [20, 110], paddingBottomRight: padBottomRight, maxZoom: 17 });
  }

  function clearPreview() {
    previewLayer.clearLayers();
    previewLayer.remove();
  }

  // ---- form fields -------------------------------------------------------

  function field(label, control, hint) {
    return h('label', { class: 'field' },
      h('span', { class: 'field-label' }, label),
      control,
      hint ? h('span', { class: 'capsule-form-hint' }, hint) : null);
  }

  function counted(control, max) {
    const counter = h('span', { class: 'capsule-form-counter' }, t('capsules.form.counter', { n: 0, max: max }));
    control.addEventListener('input', function () {
      counter.textContent = t('capsules.form.counter', { n: control.value.length, max: max });
    });
    return h('div', { class: 'capsule-form-counted' }, control, counter);
  }

  function visibilityControl() {
    const options = [['friends', t('capsules.form.visFriends')], ['private', t('capsules.form.visPrivate')]];
    const buttons = options.map(function (opt) {
      return h('button', {
        type: 'button',
        class: 'segmented-btn',
        role: 'radio',
        dataset: { value: opt[0] },
        'on:click': function () { setVisibility(opt[0]); },
      }, opt[1]);
    });
    function setVisibility(value) {
      if (draft) draft.visibility = value;
      buttons.forEach(function (b) {
        const on = b.dataset.value === value;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-checked', on ? 'true' : 'false');
      });
    }
    setVisibility('friends');
    return h('div', { class: 'segmented capsule-form-vis', role: 'radiogroup', 'aria-label': t('capsules.form.fieldVisibility') }, buttons);
  }

  function radiusControl() {
    const label = h('span', { class: 'field-label' }, t('capsules.form.fieldRadius', { radius: RADIUS.initial }));
    const input = h('input', {
      type: 'range',
      class: 'capsule-range',
      min: RADIUS.min,
      max: RADIUS.max,
      step: RADIUS.step,
      value: String(RADIUS.initial),
      'aria-label': t('capsules.form.fieldRadius', { radius: RADIUS.initial }),
    });
    input.addEventListener('input', function () {
      const r = Number(input.value);
      label.textContent = t('capsules.form.fieldRadius', { radius: r });
      input.setAttribute('aria-label', label.textContent);
      if (draft) {
        draft.radius = r;
        drawPreview();
      }
    });
    input.addEventListener('change', fitPreview);
    return h('div', { class: 'field' }, label, input, h('span', { class: 'capsule-form-hint' }, t('capsules.form.radiusHint')));
  }

  function locationControl() {
    const text = h('span', { class: 'capsule-form-loc-text' });
    const coords = h('span', { class: 'capsule-form-loc-coords' });
    const resetBtn = h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': useCurrentPosition }, t('capsules.form.useCurrent'));
    const pickBtn = h('button', { type: 'button', class: 'btn btn--sm', 'on:click': pickOnMap }, t('capsules.form.pick'));
    const el = h('div', { class: 'field capsule-form-loc' },
      h('span', { class: 'field-label' }, t('capsules.form.fieldLocation')),
      h('div', { class: 'capsule-form-loc-row' }, h('div', { class: 'capsule-form-loc-info' }, text, coords), h('div', { class: 'capsule-form-loc-actions' }, resetBtn, pickBtn)));
    return {
      el: el,
      render: function () {
        text.textContent = t(draft.picked ? 'capsules.form.locPicked' : 'capsules.form.locCurrent');
        coords.textContent = draft.location.lat.toFixed(5) + ', ' + draft.location.lng.toFixed(5);
        resetBtn.hidden = !draft.picked;
      },
    };
  }

  // ---- open / close ------------------------------------------------------

  function open() {
    const s = ctx.store.get();
    if (!s.me || !s.token) return ui.toast(t('capsules.signInFirst'), { type: 'warning' });
    if (!s.position) return ui.toast(t('capsules.form.noPosition'), { type: 'warning' });

    draft = { location: { lat: s.position.lat, lng: s.position.lng }, picked: false, radius: RADIUS.initial, visibility: 'friends' };
    const refs = buildForm(s);
    draft.refs = refs;
    const myDraft = draft;
    ui.openPanel({
      id: PANEL_IDS.create,
      title: t('capsules.form.title'),
      content: refs.form,
      onClose: function () {
        // Don't leave map pick mode (banner, pickingLocation) running without a form.
        if (myDraft.picking) ctx.map.cancelPick();
        if (draft === myDraft) draft = null;
        clearPreview();
      },
    });
    refs.location.render();
    drawPreview();
    fitPreview();
    window.setTimeout(function () { refs.title.focus({ preventScroll: true }); }, 50);
  }

  function buildForm(s) {
    const refs = {};
    refs.title = h('input', { type: 'text', class: 'input', maxlength: TITLE_MAX, required: true, placeholder: t('capsules.form.titlePlaceholder') });
    refs.body = h('textarea', { class: 'textarea capsule-form-body', maxlength: BODY_MAX, required: true, rows: 6, placeholder: t('capsules.form.bodyPlaceholder') });
    refs.place = h('input', {
      type: 'text', class: 'input', maxlength: PLACE_MAX,
      value: (s.context && s.context.area_label) || '',
      placeholder: t('capsules.form.placePlaceholder'),
    });
    // Once the user types a label, stop auto-filling it from the location.
    refs.place.addEventListener('input', function () { if (draft) draft.placeEdited = true; });
    refs.openAt = h('input', { type: 'date', class: 'input', min: todayLocal() });
    refs.location = locationControl();
    refs.submit = h('button', { type: 'submit', class: 'btn btn--primary btn--block' }, t('capsules.form.submit'));
    refs.form = h('form', { class: 'capsule-form', novalidate: true },
      h('p', { class: 'capsule-form-intro' }, t('capsules.form.intro')),
      field(t('capsules.form.fieldTitle'), counted(refs.title, TITLE_MAX)),
      field(t('capsules.form.fieldBody'), counted(refs.body, BODY_MAX)),
      field(t('capsules.form.fieldPlace'), refs.place),
      refs.location.el,
      radiusControl(),
      h('div', { class: 'field' }, h('span', { class: 'field-label' }, t('capsules.form.fieldVisibility')), visibilityControl()),
      field(t('capsules.form.fieldOpenAt'), refs.openAt, t('capsules.form.openAtHint')),
      refs.submit);
    refs.form.addEventListener('submit', function (e) {
      e.preventDefault();
      submit();
    });
    return refs;
  }

  // ---- location ------------------------------------------------------------

  function setLocation(lat, lng, picked) {
    if (!draft) return;
    draft.location = { lat: lat, lng: lng };
    draft.picked = picked;
    draft.refs.location.render();
    drawPreview();
    refreshPlaceLabel();
  }

  /** Keep the place label in step with the location until the user types their own. */
  function refreshPlaceLabel() {
    const myDraft = draft;
    if (!myDraft || myDraft.placeEdited) return;
    const loc = myDraft.location;
    ctx.api.get('/areas/label', { lat: loc.lat, lng: loc.lng })
      .then(function (res) {
        if (draft === myDraft && !myDraft.placeEdited && myDraft.location === loc) myDraft.refs.place.value = res.area_label;
      })
      .catch(function () { /* label is only a default; the server fills one in if empty */ });
  }

  function useCurrentPosition() {
    const pos = feature.position();
    if (!pos) return;
    setLocation(pos.lat, pos.lng, false);
    fitPreview();
  }

  async function pickOnMap() {
    const myDraft = draft;
    if (!myDraft) return;
    myDraft.picking = true; // lets onClose cancel a pick this form started
    const picked = await ctx.map.startPick(t('capsules.form.pickPrompt'));
    myDraft.picking = false;
    if (!picked || draft !== myDraft) return; // cancelled, or the form was closed meanwhile
    setLocation(picked.lat, picked.lng, true);
    fitPreview();
  }

  /** Follow the user while the form is open, unless a spot was picked on the map. */
  function onPositionChanged(e) {
    if (draft && !draft.picked && e && typeof e.lat === 'number') setLocation(e.lat, e.lng, false);
  }

  // ---- submit --------------------------------------------------------------

  async function submit() {
    if (!draft) return;
    const refs = draft.refs;
    const title = refs.title.value.trim();
    const body = refs.body.value.trim();
    if (!title || !body) {
      ui.toast(t('capsules.form.required'), { type: 'warning' });
      (title ? refs.body : refs.title).focus();
      return;
    }
    const payload = {
      title: title,
      body: body,
      lat: draft.location.lat,
      lng: draft.location.lng,
      place_label: refs.place.value.trim() || null,
      unlock_radius_m: draft.radius,
      visibility: draft.visibility,
      open_at: localDateToIso(refs.openAt.value),
    };
    refs.submit.disabled = true;
    refs.submit.textContent = t('capsules.form.submitting');
    try {
      const res = await ctx.api.post('/capsules', payload);
      ui.closePanel(PANEL_IDS.create);
      ui.toast(t('capsules.form.created', { title: res.capsule.title }), { type: 'success', icon: '✉️' });
      feature.notifyChanged();
      feature.openCapsule(res.capsule.id);
    } catch (err) {
      ui.toastError(err, err.status === 422 ? null : t('capsules.form.failed'));
      refs.submit.disabled = false;
      refs.submit.textContent = t('capsules.form.submit');
    }
  }

  return {
    open: open,
    close: function () { ui.closePanel(PANEL_IDS.create); },
    onPositionChanged: onPositionChanged,
  };
}
