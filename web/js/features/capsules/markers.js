// features/capsules/markers.js — capsule pins + unlock-radius circles in map.layer('capsules.markers').
//   unlocked → 💌 glowing pin · locked (too far) → 🔒 muted pin + dashed circle · not_yet → ⏳ + dashed circle
// Colors live in capsules.css (Leaflet paths get CSS classes via `className`).

import { GLYPHS, capsuleStatus } from './util.js';

const LAYER_NAME = 'capsules.markers';
const PIN_SIZE = [40, 46];
const PIN_ANCHOR = [20, 44]; // bottom tip of the pin

// One static divIcon per status (no user data in the markup).
const icons = {};

function iconFor(status) {
  if (!icons[status]) {
    icons[status] = L.divIcon({
      className: 'capsule-marker capsule-marker--' + status,
      html: '<span class="capsule-pin"><span class="capsule-pin-glyph">' + GLYPHS[status] + '</span></span>',
      iconSize: PIN_SIZE,
      iconAnchor: PIN_ANCHOR,
      tooltipAnchor: [0, -40],
    });
  }
  return icons[status];
}

export function createMarkers(feature) {
  const ctx = feature.ctx;
  const h = ctx.dom.h;
  const layer = ctx.map.layer(LAYER_NAME);

  function addCapsule(c) {
    const status = capsuleStatus(c);
    if (status !== 'unlocked') {
      L.circle([c.lat, c.lng], {
        radius: c.unlock_radius_m,
        className: 'capsule-radius capsule-radius--' + status,
        dashArray: '6 8',
        weight: 2,
        fillOpacity: 0.06,
        interactive: false,
      }).addTo(layer);
    }
    const marker = L.marker([c.lat, c.lng], {
      icon: iconFor(status),
      title: c.title, // Leaflet sets it via setAttribute (safe for user text)
      alt: c.title,
      riseOnHover: true,
      zIndexOffset: status === 'unlocked' ? 600 : 400,
    });
    marker.bindTooltip(
      h('span', { class: 'capsule-tooltip' },
        h('strong', null, c.title),
        h('span', { class: 'capsule-tooltip-sub' }, c.user.display_name + ' · ' + ctx.geo.formatDistance(c.distance_m))),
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
