// features/discover/location.js — the "Location" field of the place forms (merchant
// console, shop sign-up, local spot): the chosen spot, "Pick on the map"
// (map.startPick), "Use my position", and optionally a draggable preview pin.
// With `reach` (local spots, the 50 m rule of ARCHITECTURE §1) a circle around the
// user's position is drawn and every chosen spot is pulled back inside it.

import { PIN_ANCHOR, PIN_SIZE } from './markers.js';

// One layer for every form: only one panel (so one form) is open at a time.
const PREVIEW_LAYER = 'discover.pick';
const REACH_LAYER = 'discover.reach';
// Clamp a little inside the circle: the client's and the server's distance maths
// differ by a few centimetres, and a pin right on the edge must still be accepted.
const REACH_MARGIN_M = 2;
const M_PER_DEG_LAT = 111320;

/** Stop a running map pick and remove the preview pin and reach circle (the form closed or made way). */
export function resetLocationPick(ctx) {
  ctx.map.cancelPick();
  ctx.map.layer(PREVIEW_LAYER).clearLayers();
  ctx.map.layer(REACH_LAYER).clearLayers();
}

/** `point` if it lies within `maxM` of `center`, else the point at `maxM` in its direction. */
function clampTo(ctx, center, point, maxM) {
  if (ctx.geo.distanceM(center, point) <= maxM) return point;
  const north = (point.lat - center.lat) * M_PER_DEG_LAT;
  const east = (point.lng - center.lng) * M_PER_DEG_LAT * Math.cos((center.lat * Math.PI) / 180);
  const len = Math.sqrt(north * north + east * east);
  if (!len) return { lat: center.lat, lng: center.lng };
  return ctx.geo.offsetM(center, (north / len) * maxM, (east / len) * maxM);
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
 *   reach        optional {radiusM, follow}: keep the spot within radiusM of the user's
 *                position (store.position), drawn as a circle that follows the position.
 *                Drags, map picks and set() are pulled back inside it. follow: while the
 *                user has not chosen a spot yet, the pin moves along with the position.
 * Returns { el, set(loc, initial), get(), setPin(emoji), destroy() }. set(loc, true)
 * places the pin without clamping or counting as a choice (an edited spot's current
 * location); setPin swaps the preview pin's emoji; destroy() stops following the
 * position (call it when the form closes).
 */
export function createLocationField(ctx, opts) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const layer = ctx.map.layer(PREVIEW_LAYER);
  const value = h('span', { class: opts.pin ? 'discover-loc-coords' : 'discover-loc-area' });
  const hint = opts.pin ? h('span', { class: 'discover-loc-area muted' }) : null;
  const reach = opts.reach || null;
  const reachLayer = ctx.map.layer(REACH_LAYER);
  let loc = null;
  let chosen = false; // the user picked, dragged or reset the spot (not just the initial pin)

  /** Within reach of the current position (no position yet: unchanged). */
  function clampToReach(point) {
    const pos = ctx.store.get().position;
    if (!reach || !pos) return point;
    return clampTo(ctx, pos, point, reach.radiusM - REACH_MARGIN_M);
  }

  function drawReach() {
    reachLayer.clearLayers();
    const pos = ctx.store.get().position;
    if (!reach || !pos) return;
    L.circle([pos.lat, pos.lng], {
      radius: reach.radiusM,
      interactive: false, // taps inside still reach the map (a location pick)
      weight: 2,
      dashArray: '4 6',
      className: 'discover-reach-area',
    }).addTo(reachLayer);
    const map = ctx.map.leaflet;
    if (map && !map.hasLayer(reachLayer)) reachLayer.addTo(map);
  }

  // The user moved (simulator, GPS): the circle follows, and the spot stays inside it.
  const offPosition = reach ? ctx.events.on('position:changed', function () {
    if (!opts.isOpen()) return destroy();
    drawReach();
    if (!loc) return;
    if (!chosen && reach.follow) {
      const pos = ctx.store.get().position;
      if (pos) set(pos, true);
    } else if (chosen) {
      const inside = clampToReach(loc);
      if (inside !== loc) set(inside);
    }
  }) : null;

  function destroy() {
    if (offPosition) offPosition();
    reachLayer.clearLayers();
  }

  function set(next, initial) {
    const here = initial ? { lat: next.lat, lng: next.lng } : clampToReach({ lat: next.lat, lng: next.lng });
    if (!initial) chosen = true;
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
    if (picked && opts.isOpen()) set(picked); // with reach: pulled back inside the circle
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

  drawReach();
  return { el: el, set: set, get: function () { return loc; }, setPin: setPin, destroy: destroy };
}
