// features/capsules/markers.js — capsule pins + unlock-radius circles in map.layer('capsules.markers').
//   unlocked → 💌 glowing pin · locked (too far) → 🔒 muted pin + dashed circle · not_yet → ⏳ + dashed circle
//   approx (someone else's capsule, not reached yet) → ✉️? mystery pin at the centre of a dashed
//   "somewhere around here" circle; the real spot is not known to the client.
// Colors live in capsules.css (Leaflet paths get CSS classes via `className`).

import { GLYPHS, capsuleStatus, formatAway, isApprox } from './util.js';

const LAYER_NAME = 'capsules.markers';
const PIN_SIZE = [40, 46];
const PIN_ANCHOR = [20, 44]; // bottom tip of the pin

/** A capsule pin (also the form's preview pin). `inner` is static markup: never user data. */
export function pinIcon(className, inner) {
  return L.divIcon({
    className: 'capsule-marker ' + className,
    html: '<span class="capsule-pin">' + inner + '</span>',
    iconSize: PIN_SIZE,
    iconAnchor: PIN_ANCHOR,
    tooltipAnchor: [0, -40],
  });
}

// One divIcon per status (+ stranger variant).
const icons = {};

function iconFor(status, stranger) {
  const key = status + (stranger ? ':stranger' : '');
  if (!icons[key]) {
    const badge = status === 'approx' ? '<span class="capsule-pin-badge">?</span>' : '';
    const globe = stranger ? '<span class="capsule-pin-stranger" aria-hidden="true">🌐</span>' : '';
    icons[key] = pinIcon('capsule-marker--' + status + (stranger ? ' capsule-marker--stranger' : ''),
      '<span class="capsule-pin-glyph">' + GLYPHS[status] + '</span>' + badge + globe);
  }
  return icons[key];
}

/** Strangers' public capsules sit below friends' ones and look different. */
function isStranger(c) {
  return c.relation === 'stranger';
}

export function createMarkers(feature) {
  const ctx = feature.ctx;
  const h = ctx.dom.h;
  const layer = ctx.map.layer(LAYER_NAME);

  function addCapsule(c) {
    if (isApprox(c)) return addApprox(c);
    const status = capsuleStatus(c);
    if (status !== 'unlocked') {
      L.circle([c.lat, c.lng], {
        radius: c.unlock_radius_m,
        className: 'capsule-radius capsule-radius--' + status + (isStranger(c) ? ' capsule-radius--stranger' : ''),
        dashArray: '6 8',
        weight: 2,
        fillOpacity: 0.06,
        interactive: false,
      }).addTo(layer);
    }
    addPin(c, iconFor(status, isStranger(c)), (status === 'unlocked' ? 600 : 400) - (isStranger(c) ? 150 : 0),
      [c.user.display_name + ' · ' + ctx.geo.formatDistance(c.distance_m)]);
  }

  /** Approximate circle + mystery pin at its centre (no unlock-radius circle: its centre is unknown). */
  function addApprox(c) {
    L.circle([c.lat, c.lng], {
      radius: c.approx_radius_m,
      className: 'capsule-approx' + (isStranger(c) ? ' capsule-approx--stranger' : ''),
      dashArray: '4 8',
      weight: 2,
      fillOpacity: 0.1,
      interactive: false,
    }).addTo(layer);
    addPin(c, iconFor('approx', isStranger(c)), isStranger(c) ? 150 : 300,
      [c.user.display_name + ' · ' + ctx.t('capsules.approx.around'), formatAway(ctx, c)]);
  }

  /** c's pin: a tooltip with its title and the `subs` lines; a click opens the capsule. */
  function addPin(c, icon, zIndexOffset, subs) {
    const marker = L.marker([c.lat, c.lng], {
      icon: icon,
      title: c.title, // Leaflet sets it via setAttribute (safe for user text)
      alt: c.title,
      riseOnHover: true,
      zIndexOffset: zIndexOffset,
    });
    marker.bindTooltip(
      h('span', { class: 'capsule-tooltip' },
        h('strong', null, c.title),
        subs.map(function (text) { return h('span', { class: 'capsule-tooltip-sub' }, text); })),
      { direction: 'top' }
    );
    marker.on('click', function () {
      if (ctx.store.get().pickingLocation) return; // a location pick is in progress
      feature.openCapsule(c.id);
    });
    marker.addTo(layer);
  }

  /** Replace all pins with `list` (CapsuleSummary[]). */
  function render(list) {
    layer.clearLayers();
    (list || []).forEach(addCapsule);
  }

  return {
    render: render,
    show: function () { if (ctx.map.leaflet && !ctx.map.leaflet.hasLayer(layer)) layer.addTo(ctx.map.leaflet); },
    hide: function () { layer.remove(); },
  };
}
