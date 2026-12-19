// features/discover/markers.js — place pins on the 'discover.places' layer.
// Pins are built with dom.h (no user text in HTML strings); the place name is a
// DOM tooltip, so merchant-supplied text is never parsed as markup.
// A locked hidden gem (place.locked) is drawn as a dashed circle of
// approx_radius_m around its approximate centre plus a "?" mystery pin.
// An unverified local spot (a traveler tip, place.verified === false) gets a smaller,
// greyed-out pin (.is-unverified, same tip position) and a "waiting for a local" tooltip line.

import { categoryEmoji, eventTiming, hasEnded, isLocked, isUnverified, placeName } from './shared.js';

const LAYER_NAME = 'discover.places';
// The pin is a 34px rotated square inside a 40x48 box; its tip sits at ~(20, 44).
export const PIN_SIZE = [40, 48];
export const PIN_ANCHOR = [20, 44];
// Tooltip above the pin's top: a regular pin is ~44px tall, an unverified one ~34px.
const TOOLTIP_OFFSET = [0, -44];
const TOOLTIP_OFFSET_SMALL = [0, -34];
// New pins drop in one after another: 30ms apart, the whole wave within ~0.4s.
const ENTER_STAGGER_MS = 30;
const ENTER_MAX_DELAY_MS = 360;

export function createMarkers(ctx, onSelect) {
  const h = ctx.dom.h;
  const layer = ctx.map.layer(LAYER_NAME);
  const pins = new Map(); // placeId -> { marker, el }
  let selectedId = null;

  function pinElement(place) {
    if (isLocked(place)) {
      return h(
        'div',
        { class: 'discover-pin discover-pin--locked discover-cat--' + place.category },
        h('span', { class: 'discover-pin-emoji' }, '?')
      );
    }
    // Events: a dotted pin, muted until their last day, then highlighted.
    const event = eventTiming(place);
    const eventClass = event ? ' is-event' + (event.lastDay ? ' is-last-day' : '') : '';
    const unverifiedClass = isUnverified(place) ? ' is-unverified' : '';
    return h(
      'div',
      { class: 'discover-pin discover-cat--' + place.category + (place.hidden_gem ? ' is-gem' : '') + eventClass + unverifiedClass },
      h('span', { class: 'discover-pin-emoji' }, categoryEmoji(place.category)),
      place.hidden_gem ? h('span', { class: 'discover-pin-gem' }, '✨') : null
    );
  }

  function createPin(place) {
    const el = pinElement(place);
    const name = placeName(ctx.t, place);
    const icon = L.divIcon({ className: 'discover-pin-wrap', html: el, iconSize: PIN_SIZE, iconAnchor: PIN_ANCHOR });
    const marker = L.marker([place.lat, place.lng], { icon: icon, title: name, alt: name, riseOnHover: true });
    const unverified = isUnverified(place);
    const tip = unverified
      ? h('span', null, name, h('span', { class: 'discover-tooltip-sub' }, ctx.t('discover.unverified.tooltip')))
      : h('span', null, name);
    marker.bindTooltip(tip, { direction: 'top', offset: unverified ? TOOLTIP_OFFSET_SMALL : TOOLTIP_OFFSET, className: 'discover-tooltip' });
    marker.on('click', function () {
      // Markers don't bubble clicks to the map, so a pending location pick would
      // otherwise open the detail panel (and close e.g. the merchant console).
      if (ctx.store.get().pickingLocation) return;
      onSelect(place);
    });
    // Not interactive: taps inside the circle reach the map (e.g. a location pick).
    const area = isLocked(place) && place.approx_radius_m
      ? L.circle([place.lat, place.lng], {
        radius: place.approx_radius_m,
        interactive: false,
        dashArray: '6 6',
        weight: 2,
        className: 'discover-locked-area discover-cat--' + place.category,
      })
      : null;
    return { marker: marker, el: el, area: area };
  }

  /** Replace all pins with `places` (ended events left out), keeping the selection highlighted. */
  function render(places) {
    const shownBefore = new Set(pins.keys()); // only pins new to the map drop in (discover.css)
    let entering = 0;
    layer.clearLayers();
    pins.clear();
    const now = Date.now();
    places.forEach(function (place) {
      if (hasEnded(place, now)) return;
      const pin = createPin(place);
      if (!shownBefore.has(place.id)) {
        pin.el.classList.add('is-entering');
        pin.el.style.animationDelay = Math.min(entering * ENTER_STAGGER_MS, ENTER_MAX_DELAY_MS) + 'ms';
        entering += 1;
      }
      pins.set(place.id, pin);
      if (pin.area) pin.area.addTo(layer);
      pin.marker.addTo(layer);
    });
    select(selectedId);
  }

  /** Highlight one pin (null clears). */
  function select(placeId) {
    const prev = selectedId ? pins.get(selectedId) : null;
    if (prev) {
      prev.el.classList.remove('is-selected');
      prev.marker.setZIndexOffset(0);
    }
    selectedId = placeId || null;
    const next = selectedId ? pins.get(selectedId) : null;
    if (next) {
      next.el.classList.add('is-selected');
      next.marker.setZIndexOffset(800);
    }
  }

  function show() {
    if (ctx.map.leaflet && !ctx.map.leaflet.hasLayer(layer)) layer.addTo(ctx.map.leaflet);
  }

  function hide() {
    if (ctx.map.leaflet && ctx.map.leaflet.hasLayer(layer)) ctx.map.leaflet.removeLayer(layer);
  }

  return { render: render, select: select, show: show, hide: hide };
}
