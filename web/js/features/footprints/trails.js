// features/footprints/trails.js — draws trails into map.layer('footprints.trails').
//
// Each trail (= one import) becomes an L.featureGroup of
//   - quiet dotted lines in the owner's color ("steps"), split where the walk "jumps"
//     (time gap > 6 h or distance gap > 5 km, e.g. flights / separate days); under each,
//     an invisible wide line takes hover and taps, so the thin dots stay easy to hit
//   - small circle markers for visits, with a popup
//   - for friends' points withheld by the server (farther than 5 km from you,
//     ARCHITECTURE §1 "Unlock on site"): a soft circle + a bubble at trail.hint
//     ("Jay was around here · Kyoto in autumn, 2023"); no route is drawn for them
// Hovering a line highlights its trail (drawn solid); clicking selects it (others dim).
// Which trails are drawn is decided by the caller: setTrails / applyVisibility take a
// predicate (filterbar.js trailFilter).

import { formatPlaceDay } from './format.js';

const BREAK_GAP_MS = 6 * 3600 * 1000;
const BREAK_GAP_M = 5000;
const FALLBACK_COLOR = '#d97706';
const REVEAL_RADIUS_M = 5000; // FRIEND_TRAIL_REVEAL_RADIUS_M (server), shown in the hint text
const HINT_AREA_M = 6000; // soft circle around a hint (the hint is rounded to ~11 km cells)
const HINT_ZOOM = 12;

// Round caps turn each very short dash into a dot: a trail reads as a line of steps.
const LINE_BASE = { weight: 2.5, opacity: 0.5, dashArray: '0.1 6' };
const LINE_HOT = { weight: 3.5, opacity: 0.95, dashArray: null }; // solid: the whole route at a glance
const LINE_DIM = { weight: 2, opacity: 0.15, dashArray: '0.1 6' };
const HIT_LINE = { weight: 16, opacity: 0 }; // transparent, but still takes pointer events
const VISIT_RADIUS = 3.5;
const VISIT_RADIUS_HOT = 5;

/** Split time-ordered points into drawable runs (pure). */
function splitSegments(points, distanceM) {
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

/** Popup body for a hint (friend's points withheld because they are far from you). */
function hintPopupContent(ctx, trail, onZoom) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const u = trail.user || {};
  const name = u.display_name || '';
  return h(
    'div',
    { class: 'fp-popup fp-hint-popup' },
    h('div', { class: 'fp-popup-place' }, t('footprints.hint.title', { name: name })),
    h(
      'div',
      { class: 'fp-popup-meta' },
      ctx.ui.avatar(u, 20),
      h('span', null, t('footprints.hint.area', { area: trail.hint.area_label }))
    ),
    h('div', { class: 'fp-popup-trip' }, t('footprints.visit.trip', { title: trail.title })),
    h('p', { class: 'fp-hint-explain' }, t('footprints.hint.explain', {
      name: name,
      radius: ctx.geo.formatDistance(REVEAL_RADIUS_M),
    })),
    h('button', { type: 'button', class: 'btn btn--ghost btn--sm fp-hint-zoom', 'on:click': onZoom }, t('footprints.hint.zoom'))
  );
}

function visitKey(importId, t, lat, lng) {
  return importId + '|' + t + '|' + Number(lat).toFixed(6) + '|' + Number(lng).toFixed(6);
}

function hintKey(importId) {
  return 'hint|' + importId;
}

export function createTrailLayer(ctx) {
  const h = ctx.dom.h;
  const layer = ctx.map.layer('footprints.trails');
  let entries = []; // [{trail, group, lines, visits, hints, hintAreas}]
  const markers = new Map(); // visitKey / hintKey -> marker (popup kept open across reloads)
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
      const line = L.polyline(latlngs, Object.assign({ color: color, lineCap: 'round', lineJoin: 'round', interactive: false, className: 'fp-trail-steps' }, LINE_BASE));
      // fp-trail-line: footprints.css lets taps fall through it during a location pick.
      const hit = L.polyline(latlngs, Object.assign({ color: color, lineCap: 'round', lineJoin: 'round', className: 'fp-trail-line' }, HIT_LINE));
      hit.bindTooltip(function () { return tooltipContent(trail); }, { sticky: true, direction: 'top', className: 'fp-trail-tip' });
      hit.on('mouseover', function () { setHover(trail.id); });
      hit.on('mouseout', function () { setHover(null); });
      hit.on('click', function (e) {
        // During a location pick, let the click reach the map (core/map.js resolves it).
        // CSS (footprints.css) normally makes trails click-through then; this is a fallback.
        if (ctx.store.get().pickingLocation) return;
        L.DomEvent.stopPropagation(e);
        select(selectedId === trail.id ? null : trail.id);
      });
      entry.lines.push(line);
      entry.group.addLayer(line);
      entry.group.addLayer(hit);
    });
  }

  function addVisits(entry, color) {
    const trail = entry.trail;
    trail.points.forEach(function (p) {
      if (p.kind !== 'visit') return;
      const marker = L.circleMarker([p.lat, p.lng], {
        radius: VISIT_RADIUS, color: '#ffffff', weight: 1.5, fillColor: color, fillOpacity: 0.9, className: 'fp-visit',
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

  function addHint(entry, color) {
    const trail = entry.trail;
    const hint = trail.hint;
    if (!hint) return;
    const u = trail.user || {};
    const label = ctx.t('footprints.hint.label', { name: u.display_name || '', title: trail.title });
    const area = L.circle([hint.lat, hint.lng], {
      radius: HINT_AREA_M, color: color, weight: 1.5, opacity: 0.45, dashArray: '4 6',
      fillColor: color, fillOpacity: 0.07, interactive: false, className: 'fp-hint-area',
    });
    const bubble = h(
      'div',
      { class: 'fp-hint', style: { '--fp-color': color } },
      ctx.ui.avatar(u, 22),
      h('span', { class: 'fp-hint-text' }, label)
    );
    const marker = L.marker([hint.lat, hint.lng], {
      icon: L.divIcon({ className: 'fp-hint-wrap', html: bubble, iconSize: [0, 0], iconAnchor: [0, 0] }),
      title: label,
      alt: label,
      keyboard: true,
      riseOnHover: true,
    });
    marker.bindPopup(function () {
      return hintPopupContent(ctx, trail, function () {
        marker.closePopup();
        ctx.map.flyTo(hint.lat, hint.lng, Math.max(HINT_ZOOM, ctx.map.leaflet ? ctx.map.leaflet.getZoom() : 0));
      });
    }, { className: 'fp-popup-wrap', maxWidth: 280, offset: [0, -34], autoPanPaddingTopLeft: [24, 180] });
    marker.on('mouseover', function () { setHover(trail.id); });
    marker.on('mouseout', function () { setHover(null); });
    entry.hintAreas.push(area);
    entry.hints.push(marker);
    entry.group.addLayer(area);
    entry.group.addLayer(marker);
    markers.set(hintKey(trail.id), marker);
  }

  function buildEntry(trail) {
    const color = (trail.user && trail.user.color) || FALLBACK_COLOR;
    const entry = { trail: trail, group: L.featureGroup(), lines: [], visits: [], hints: [], hintAreas: [] };
    addHint(entry, color); // first: returned points and their dots sit on top of the soft circle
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
      entry.visits.forEach(function (v) {
        v.setStyle({ fillOpacity: dim ? 0.3 : 0.9, opacity: dim ? 0.35 : 1 });
        v.setRadius(hot ? VISIT_RADIUS_HOT : VISIT_RADIUS);
      });
      entry.hintAreas.forEach(function (a) { a.setStyle({ opacity: dim ? 0.15 : 0.45, fillOpacity: dim ? 0.03 : 0.07 }); });
      entry.hints.forEach(function (m) {
        const el = m.getElement();
        if (el) {
          el.classList.toggle('is-dim', dim);
          el.classList.toggle('is-hot', hot);
        }
      });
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

  /** Replace every trail. isShownTrail(trail) → bool decides which are drawn. */
  function setTrails(trails, isShownTrail) {
    const openKey = openPopupKey(); // a reload after panning must not close the visit popup
    layer.clearLayers();
    markers.clear();
    hoverId = null;
    if (selectedId && !trails.some(function (tr) { return tr.id === selectedId; })) selectedId = null;
    entries = trails.map(buildEntry);
    applyVisibility(isShownTrail);
    const reopen = openKey ? markers.get(openKey) : null;
    if (reopen && ctx.map.leaflet && ctx.map.leaflet.hasLayer(reopen)) reopen.openPopup();
  }

  function openPopupKey() {
    let key = null;
    markers.forEach(function (m, k) { if (m.isPopupOpen()) key = k; });
    return key;
  }

  /** Draw exactly the trails for which isShownTrail(trail) is true. */
  function applyVisibility(isShownTrail) {
    entries.forEach(function (entry) {
      if (!isShownTrail(entry.trail)) {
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
