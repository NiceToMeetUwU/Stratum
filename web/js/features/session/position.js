// features/session/position.js — the "you are here" marker and setPosition().
// The marker is visible in every mode and follows store.position.

let marker = null;

function round6(n) {
  return Math.round(n * 1e6) / 1e6;
}

export function createUserMarker(ctx) {
  const leaflet = ctx.map.leaflet;
  const pos = ctx.store.get().position;
  // Static markup only (no user data) — the pulse color comes from --accent.
  const icon = L.divIcon({
    className: 'session-user-marker',
    html: '<span class="session-user-pulse"></span><span class="session-user-dot"></span>',
    iconSize: [24, 24],
    iconAnchor: [12, 12],
  });
  marker = L.marker([pos.lat, pos.lng], {
    icon: icon,
    interactive: false,
    keyboard: false,
    zIndexOffset: 1000,
    title: ctx.t('session.sim.youAreHere'),
  }).addTo(leaflet);

  ctx.store.subscribe(function (state, changed) {
    if (changed.indexOf('position') >= 0 && state.position) {
      marker.setLatLng([state.position.lat, state.position.lng]);
    }
  });
}

/**
 * Update the user position everywhere: store, marker, position:changed event.
 * opts.fly: fly the camera there; otherwise pan only if it left the viewport.
 */
export function setPosition(ctx, lat, lng, source, opts) {
  const options = opts || {};
  const position = { lat: round6(lat), lng: round6(lng) };
  ctx.store.set({ position: position });
  ctx.events.emit('position:changed', { lat: position.lat, lng: position.lng, source: source });

  const leaflet = ctx.map.leaflet;
  if (options.fly) {
    ctx.map.flyTo(position.lat, position.lng, options.zoom || 15);
  } else if (!leaflet.getBounds().pad(-0.1).contains([position.lat, position.lng])) {
    leaflet.panTo([position.lat, position.lng]);
  }
}
