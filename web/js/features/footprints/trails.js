// features/footprints/trails.js — draws trails into map.layer('footprints.trails').
//
// Each trail (= one import) becomes an L.featureGroup of
//   - polylines in the owner's color, split where the walk "jumps"
//     (time gap > 6 h or distance gap > 5 km, e.g. flights / separate days)
//   - small circle markers for visits, with a popup
// Hovering a line highlights its trail; clicking selects it (others dim).

import { formatPlaceDay } from './format.js';

const BREAK_GAP_MS = 6 * 3600 * 1000;
const BREAK_GAP_M = 5000;
const FALLBACK_COLOR = '#d97706';

const LINE_BASE = { weight: 4, opacity: 0.72 };
const LINE_HOT = { weight: 6, opacity: 1 };
const LINE_DIM = { weight: 3, opacity: 0.22 };

/** Split time-ordered points into drawable runs (pure; exported for reuse). */
export function splitSegments(points, distanceM) {
  const segments = [];
  let current = [];
  points.forEach(function (p) {
    const prev = current[current.length - 1];
    if (prev) {
      const gapMs = Date.parse(p.t) - Date.parse(prev.t);
      if (gapMs > BREAK_GAP_MS || distanceM(prev, p) > BREAK_GAP_M) {
        segments.push(current);
        current = [];
      }
    }
    current.push(p);
  });
  if (current.length) segments.push(current);
  return segments;
}

/** Popup body for one visit. `user` = UserPublic, `title` = trip title, `point` = {place_name, t, lng}. */
export function visitPopupContent(ctx, user, title, point) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const u = user || {};
  return h(
    'div',
    { class: 'fp-popup' },
    h('div', { class: 'fp-popup-place' }, point.place_name || t('footprints.visit.unnamed')),
    h(
      'div',
      { class: 'fp-popup-meta' },
      ctx.ui.avatar(u, 20),
      h('span', null, t('footprints.visit.meta', {
        name: u.display_name || '',
        date: formatPlaceDay(point.t, point.lng),
        ago: ctx.ui.timeAgo(point.t),
      }))
    ),
    title ? h('div', { class: 'fp-popup-trip' }, t('footprints.visit.trip', { title: title })) : null
  );
}

function visitKey(importId, t, lat, lng) {
  return importId + '|' + t + '|' + Number(lat).toFixed(6) + '|' + Number(lng).toFixed(6);
}

export function createTrailLayer(ctx) {
  const h = ctx.dom.h;
  const layer = ctx.map.layer('footprints.trails');
  let entries = []; // [{trail, group, lines, casings, visits}]
  const markers = new Map(); // visitKey -> circleMarker
  let hoverId = null;
  let selectedId = null;

  function tooltipContent(trail) {
    return h('span', null, ctx.t('footprints.trail.tip', { name: trail.user.display_name, title: trail.title }));
  }

  function addSegments(entry, color) {
    const trail = entry.trail;
    splitSegments(trail.points, ctx.geo.distanceM).forEach(function (seg) {
      if (seg.length < 2) return;
      const latlngs = seg.map(function (p) { return [p.lat, p.lng]; });
      const casing = L.polyline(latlngs, { color: '#fffaf0', weight: 8, opacity: 0.5, interactive: false });
      const line = L.polyline(latlngs, Object.assign({ color: color, lineCap: 'round', lineJoin: 'round', className: 'fp-trail-line' }, LINE_BASE));
      line.bindTooltip(function () { return tooltipContent(trail); }, { sticky: true, direction: 'top', className: 'fp-trail-tip' });
      line.on('mouseover', function () { setHover(trail.id); });
      line.on('mouseout', function () { setHover(null); });
      line.on('click', function (e) {
        // During a location pick, let the click reach the map (core/map.js resolves it).
        // CSS (footprints.css) normally makes trails click-through then; this is a fallback.
        if (ctx.store.get().pickingLocation) return;
        L.DomEvent.stopPropagation(e);
        select(selectedId === trail.id ? null : trail.id);
      });
      entry.casings.push(casing);
      entry.lines.push(line);
      entry.group.addLayer(casing);
      entry.group.addLayer(line);
    });
  }

  function addVisits(entry, color) {
    const trail = entry.trail;
    trail.points.forEach(function (p) {
      if (p.kind !== 'visit') return;
      const marker = L.circleMarker([p.lat, p.lng], {
        radius: 6, color: '#ffffff', weight: 2, fillColor: color, fillOpacity: 1, className: 'fp-visit',
      });
      marker.bindPopup(function () { return visitPopupContent(ctx, trail.user, trail.title, p); }, {
        className: 'fp-popup-wrap', maxWidth: 280, autoPanPaddingTopLeft: [24, 180],
      });
      marker.on('mouseover', function () { setHover(trail.id); });
      marker.on('mouseout', function () { setHover(null); });
      entry.visits.push(marker);
      entry.group.addLayer(marker);
      markers.set(visitKey(trail.id, p.t, p.lat, p.lng), marker);
    });
  }

  function buildEntry(trail) {
    const color = (trail.user && trail.user.color) || FALLBACK_COLOR;
    const entry = { trail: trail, group: L.featureGroup(), lines: [], casings: [], visits: [] };
    addSegments(entry, color);
    addVisits(entry, color); // after lines so dots sit on top
    return entry;
  }

  function isShown(entry) {
    return layer.hasLayer(entry.group);
  }

  function restyle() {
    entries.forEach(function (entry) {
      const id = entry.trail.id;
      const hot = id === hoverId || id === selectedId;
      const dim = !!selectedId && !hot;
      const lineStyle = hot ? LINE_HOT : dim ? LINE_DIM : LINE_BASE;
      entry.lines.forEach(function (l) { l.setStyle(lineStyle); });
      entry.casings.forEach(function (c) { c.setStyle({ opacity: dim ? 0.12 : 0.5 }); });
      entry.visits.forEach(function (v) { v.setStyle({ fillOpacity: dim ? 0.35 : 1, opacity: dim ? 0.4 : 1 }); });
    });
  }

  // Raise only on selection: re-ordering SVG nodes under the cursor on hover
  // makes browsers fire mouseout/mouseover again (flicker loop).
  function raiseSelected() {
    entries.forEach(function (e) {
      if (e.trail.id === selectedId && isShown(e)) e.group.bringToFront();
    });
  }

  function setHover(id) {
    if (hoverId === id) return;
    hoverId = id;
    restyle();
  }

  function select(id) {
    selectedId = id;
    restyle();
    raiseSelected();
  }

  /** Replace every trail. hiddenUserIds: owners to keep off the map. */
  function setTrails(trails, hiddenUserIds) {
    const openKey = openPopupKey(); // a reload after panning must not close the visit popup
    layer.clearLayers();
    markers.clear();
    hoverId = null;
    if (selectedId && !trails.some(function (tr) { return tr.id === selectedId; })) selectedId = null;
    entries = trails.map(buildEntry);
    applyVisibility(hiddenUserIds);
    const reopen = openKey ? markers.get(openKey) : null;
    if (reopen && ctx.map.leaflet && ctx.map.leaflet.hasLayer(reopen)) reopen.openPopup();
  }

  function openPopupKey() {
    let key = null;
    markers.forEach(function (m, k) { if (m.isPopupOpen()) key = k; });
    return key;
  }

  function applyVisibility(hiddenUserIds) {
    const hidden = hiddenUserIds || [];
    entries.forEach(function (entry) {
      const off = hidden.indexOf(entry.trail.user.id) >= 0;
      if (off) {
        layer.removeLayer(entry.group);
        if (selectedId === entry.trail.id) selectedId = null;
      } else if (!isShown(entry)) {
        layer.addLayer(entry.group);
      }
    });
    restyle();
  }

  /** Padding that keeps fitted bounds clear of the floating top bar, FABs and side panel. */
  function fitPadding() {
    const desktop = window.matchMedia && window.matchMedia('(min-width: 900px)').matches;
    const panelOpen = document.body.classList.contains('has-panel');
    return {
      paddingTopLeft: [24, desktop ? 150 : 190],
      paddingBottomRight: [desktop && panelOpen ? 470 : 80, panelOpen && !desktop ? 260 : 48],
      maxZoom: 16,
    };
  }

  /**
   * Fly the camera to `points` ([{lat, lng}], e.g. whole trails fetched without
   * a bbox). Returns false if there is nothing to fit.
   */
  function fitPoints(points) {
    if (!points.length || !ctx.map.leaflet) return false;
    const bounds = L.latLngBounds(points.map(function (p) { return [p.lat, p.lng]; }));
    if (!bounds.isValid()) return false;
    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) ctx.map.leaflet.fitBounds(bounds, Object.assign({ animate: false }, fitPadding()));
    else ctx.map.leaflet.flyToBounds(bounds, Object.assign({ duration: 1.0 }, fitPadding()));
    return true;
  }

  /** Select (highlight) one drawn trail. Returns false if it is not on the map. */
  function selectTrail(id) {
    const entry = entries.find(function (e) { return e.trail.id === id; });
    if (!entry || !isShown(entry)) return false;
    select(id);
    return true;
  }

  /** Open the popup of a drawn visit marker; false if that visit is not on the map. */
  function openVisit(importId, t, lat, lng) {
    const marker = markers.get(visitKey(importId, t, lat, lng));
    if (!marker) return false;
    const entry = entries.find(function (e) { return e.trail.id === importId; });
    if (!entry || !isShown(entry)) return false;
    marker.openPopup();
    return true;
  }

  function attach() {
    if (ctx.map.leaflet && !ctx.map.leaflet.hasLayer(layer)) layer.addTo(ctx.map.leaflet);
  }

  function detach() {
    if (ctx.map.leaflet) ctx.map.leaflet.removeLayer(layer);
    hoverId = null;
  }

  return {
    setTrails: setTrails,
    applyVisibility: applyVisibility,
    fitPoints: fitPoints,
    selectTrail: selectTrail,
    openVisit: openVisit,
    clearSelection: function () { if (selectedId) select(null); },
    attach: attach,
    detach: detach,
  };
}
