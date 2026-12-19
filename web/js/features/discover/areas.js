// features/discover/areas.js — area bubbles on map.layer('discover.areas').
// Pins only load within RADIUS_M of the user's position, so farther away the map
// would look empty. Each area with places (GET /places/areas, same filters as the
// pins) shows as one bubble with its count instead; its colour step repeats the
// count for a quick read (the number is what counts).
//
// - Hidden while its point lies within RADIUS_M of the last successful pins load:
//   there the pins themselves are on the map. Never decided by zoom or map centre.
// - Bubbles that would overlap at the current zoom merge (counts add up), so Kyoto
//   is one bubble from afar and splits when zooming in. Recomputed on zoomend.
// - A click only moves the camera (merged: zoom to its areas; single: fly there and
//   explain that pins show near you). It never sets the position, so it can never
//   unlock a hidden gem.
// - Refetched only when the filter or the places change (own sequence number);
//   a failed load just shows no bubbles.

import { RADIUS_M } from './shared.js';

const LAYER_NAME = 'discover.areas';
const STEP_MIN = [1, 5, 10, 20]; // count >= STEP_MIN[i] → colour/size step i + 1 (discover.css)
const SIZES = [32, 36, 40, 46]; // px, per step
const MERGE_PX = SIZES[SIZES.length - 1]; // closer than one large bubble: merge
const AREA_ZOOM = 12; // a single area flown to fills the screen at about this zoom
const MAX_NAMES = 3;
const BUBBLE_Z = 400; // above plain pins, below a selected pin (markers.js: 800)

/** Colour / size step (1–4) for a count. */
export function areaStep(n) {
  let step = 1;
  STEP_MIN.forEach(function (min, i) { if (n >= min) step = i + 1; });
  return step;
}

/**
 * opts: { getFilter() → {category, hiddenOnly}, loadedAt() → {lat,lng}|null (the
 *         position of the last successful pins load), onChange() after new counts }
 * → { load(), invalidate(), render(), show(), hide(), nearest(pos) }
 */
export function createAreas(ctx, opts) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const layer = ctx.map.layer(LAYER_NAME);
  let areas = []; // [{label, lat, lng, count}], most first
  let seq = 0;
  let stale = true;
  let active = false;

  function areaName(area) {
    return area.label || t('discover.areas.unnamed');
  }

  /** Areas whose pins are not on the map (farther than RADIUS_M from the last load). */
  function outside() {
    const at = opts.loadedAt();
    if (!at) return areas;
    return areas.filter(function (a) { return ctx.geo.distanceM(at, a) > RADIUS_M; });
  }

  /** Merge areas that would overlap on screen; the biggest area anchors its group. */
  function groups() {
    const leaflet = ctx.map.leaflet;
    const zoom = leaflet.getZoom();
    const out = [];
    outside().forEach(function (area) { // the server sorts most first
      const point = leaflet.project([area.lat, area.lng], zoom);
      for (let i = 0; i < out.length; i++) {
        if (out[i].point.distanceTo(point) < MERGE_PX) {
          out[i].members.push(area);
          out[i].count += area.count;
          return;
        }
      }
      out.push({ lat: area.lat, lng: area.lng, point: point, count: area.count, members: [area] });
    });
    return out;
  }

  function groupTitle(group) {
    const names = group.members.slice(0, MAX_NAMES).map(areaName).join(', ');
    const rest = group.members.length - MAX_NAMES;
    return rest > 0 ? names + ' ' + t('discover.areas.more', { n: rest }) : names;
  }

  function onClick(group) {
    if (ctx.store.get().pickingLocation) return; // a pending location pick owns map taps
    const leaflet = ctx.map.leaflet;
    if (group.members.length > 1) {
      const bounds = L.latLngBounds(group.members.map(function (a) { return [a.lat, a.lng]; }));
      leaflet.flyToBounds(bounds, { padding: [80, 80], maxZoom: AREA_ZOOM });
      return;
    }
    ctx.map.flyTo(group.lat, group.lng, Math.max(leaflet.getZoom(), AREA_ZOOM));
    ctx.ui.toast(t('discover.areas.flown', { name: areaName(group.members[0]), n: group.count, km: RADIUS_M / 1000 }), { icon: '🧭' });
  }

  function createBubble(group) {
    const step = areaStep(group.count);
    const size = SIZES[step - 1];
    const title = groupTitle(group);
    const countText = t('discover.areas.count', { n: group.count });
    const el = h('div', { class: 'discover-area discover-area--' + step }, String(group.count));
    const icon = L.divIcon({ className: 'discover-area-wrap', html: el, iconSize: [size, size], iconAnchor: [size / 2, size / 2] });
    const marker = L.marker([group.lat, group.lng], {
      icon: icon, title: title + ' · ' + countText, alt: title, keyboard: true,
      zIndexOffset: BUBBLE_Z, // counts stay readable over stacked pins when zoomed out
    });
    const hint = group.members.length > 1 ? t('discover.areas.zoomHint') : t('discover.areas.hint', { km: RADIUS_M / 1000 });
    marker.bindTooltip(
      h('span', { class: 'discover-area-tip' },
        h('strong', null, title), h('span', null, countText), h('span', { class: 'discover-area-hint' }, hint)),
      { direction: 'top', offset: [0, -size / 2], className: 'discover-tooltip' }
    );
    marker.on('click', function () { onClick(group); });
    return marker;
  }

  function render() {
    layer.clearLayers();
    if (!ctx.map.leaflet) return;
    groups().forEach(function (group) { createBubble(group).addTo(layer); });
  }

  /** Fetch the counts for the current filter; stale responses are dropped. */
  function load() {
    const mine = ++seq;
    stale = false;
    const filter = opts.getFilter();
    return ctx.api.get('/places/areas', {
      category: filter.category === 'all' ? null : filter.category,
      hidden_gem: filter.hiddenOnly ? true : null,
    }).then(function (res) {
      if (mine !== seq) return;
      areas = res.areas || [];
      render();
      if (opts.onChange) opts.onChange();
    }, function () {
      if (mine !== seq) return;
      areas = []; // quietly no bubbles; the pins' own status already reports errors
      stale = true; // try again on the next enter
      render();
    });
  }

  /** The filter or the places changed: drop any in-flight response at once. */
  function invalidate() {
    seq += 1;
    stale = true;
  }

  /** The nearest area outside the loaded circle, with its distance, or null. */
  function nearest(pos) {
    let best = null;
    outside().forEach(function (area) {
      const d = ctx.geo.distanceM(pos, area);
      if (!best || d < best.distance_m) best = { area: area, name: areaName(area), distance_m: d };
    });
    return best;
  }

  function show() {
    active = true;
    if (ctx.map.leaflet && !ctx.map.leaflet.hasLayer(layer)) layer.addTo(ctx.map.leaflet);
    if (stale) return load();
    render();
    return Promise.resolve();
  }

  function hide() {
    active = false;
    if (ctx.map.leaflet && ctx.map.leaflet.hasLayer(layer)) ctx.map.leaflet.removeLayer(layer);
  }

  if (ctx.map.leaflet) {
    ctx.map.leaflet.on('zoomend', function () { if (active) render(); });
  }

  return { load: load, invalidate: invalidate, render: render, show: show, hide: hide, nearest: nearest };
}
