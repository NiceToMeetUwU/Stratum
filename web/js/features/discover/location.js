// features/discover/location.js — the "Location" field of the place forms (merchant
// console, shop sign-up, local spot): the chosen spot, "Pick on the map"
// (map.startPick), "Use my position", and optionally a draggable preview pin.

import { PIN_ANCHOR, PIN_SIZE } from './markers.js';

// One layer for every form: only one panel (so one form) is open at a time.
const PREVIEW_LAYER = 'discover.pick';

/** Stop a running map pick and remove the preview pin (the form closed or made way). */
export function resetLocationPick(ctx) {
  ctx.map.cancelPick();
  ctx.map.layer(PREVIEW_LAYER).clearLayers();
}

/**
 * opts:
 *   label        field label
 *   pickPrompt   banner text while picking on the map
 *   isOpen()     false once the form is gone: a pick that ends later is then ignored
 *   onChange(loc, value)  called with every new location {lat, lng}; `value` is the
 *                value line's text span, which shows the coordinates
 *   pin          emoji of a draggable preview pin. With a pin, the value line also shows
 *                the area label (GET /areas/label) as a hint; without one, neither.
 *   note         optional node under the value line
 * Returns { el, set(loc), get(), setPin(emoji) } (setPin swaps the preview pin's emoji).
 */
export function createLocationField(ctx, opts) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const layer = ctx.map.layer(PREVIEW_LAYER);
  const value = h('span', { class: opts.pin ? 'discover-loc-coords' : 'discover-loc-area' });
  const hint = opts.pin ? h('span', { class: 'discover-loc-area muted' }) : null;
  let loc = null;

  function set(next) {
    const here = { lat: next.lat, lng: next.lng };
    loc = here;
    value.textContent = here.lat.toFixed(5) + ', ' + here.lng.toFixed(5);
    if (opts.pin) {
      hint.textContent = '';
      showPin(here);
      ctx.api.get('/areas/label', { lat: here.lat, lng: here.lng })
        .then(function (res) { if (loc === here) hint.textContent = res.area_label; })
        .catch(function () { /* the label is only a hint */ });
    }
    opts.onChange(here, value);
  }

  function setPin(emoji) {
    opts.pin = emoji;
    if (loc) showPin(loc, true);
  }

  function showPin(at, stay) {
    layer.clearLayers();
    const el = h('div', { class: 'discover-pin discover-pin--preview' }, h('span', { class: 'discover-pin-emoji' }, opts.pin));
    const marker = L.marker([at.lat, at.lng], {
      icon: L.divIcon({ className: 'discover-pin-wrap', html: el, iconSize: PIN_SIZE, iconAnchor: PIN_ANCHOR }),
      draggable: true,
      zIndexOffset: 900,
    });
    marker.on('dragend', function () {
      const ll = marker.getLatLng();
      set({ lat: ll.lat, lng: ll.lng });
    });
    marker.addTo(layer);
    const map = ctx.map.leaflet;
    if (map && !map.hasLayer(layer)) layer.addTo(map);
    if (!stay && map && !map.getBounds().contains([at.lat, at.lng])) ctx.map.flyTo(at.lat, at.lng);
  }

  async function pickOnMap() {
    const picked = await ctx.map.startPick(opts.pickPrompt);
    if (picked && opts.isOpen()) set(picked);
  }

  const el = h(
    'div',
    { class: 'field discover-loc' },
    h('span', { class: 'field-label' }, opts.label),
    hint ? h('p', { class: 'discover-loc-value' }, '📍 ', value, ' ', hint) : h('p', { class: 'discover-loc-value' }, '📍 ', value),
    opts.note || null,
    h(
      'div',
      { class: 'discover-loc-actions' },
      h('button', { type: 'button', class: 'btn btn--sm', 'on:click': pickOnMap }, t('discover.form.pickOnMap')),
      h('button', {
        type: 'button',
        class: 'btn btn--sm btn--ghost',
        'on:click': function () {
          const p = ctx.store.get().position;
          if (p) set(p);
        },
      }, t('discover.form.useCurrent'))
    )
  );

  return { el: el, set: set, get: function () { return loc; }, setPin: setPin };
}
