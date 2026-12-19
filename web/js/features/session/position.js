// features/session/position.js — the "you are here" marker, setPosition() and
// follow mode. The marker is visible in every mode and follows store.position.
//
// Follow mode (on by default, like a navigation app): the camera keeps the user
// centred as they move. Dragging the map turns it off so people can explore
// freely; a "back to my location" button then appears and turns it back on.

let marker = null;
let following = true;
let locateFab = null;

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

/** Is (lat, lng) inside the middle half of the map view? */
function nearCentre(leaflet, pos) {
  const size = leaflet.getSize();
  const pt = leaflet.latLngToContainerPoint([pos.lat, pos.lng]);
  return Math.abs(pt.x - size.x / 2) <= size.x / 4 && Math.abs(pt.y - size.y / 2) <= size.y / 4;
}

function setFollowing(ctx, on) {
  following = !!on;
  if (!locateFab) return;
  // Only offer the button when it would do something: the map has drifted away.
  locateFab.el.classList.toggle('session-locate--following', following);
  locateFab.el.setAttribute('aria-label', ctx.t('session.locate.label'));
}

/** The locate button + drag detection. Call once after createUserMarker(). */
export function createFollow(ctx) {
  const leaflet = ctx.map.leaflet;
  locateFab = ctx.ui.addFab({
    id: 'session-locate',
    icon: '\u25CE', // ◎ bullseye
    label: ctx.t('session.locate.label'),
    onClick: function () {
      const pos = ctx.store.get().position;
      if (!pos) return;
      setFollowing(ctx, true);
      ctx.map.flyTo(pos.lat, pos.lng, Math.max(leaflet.getZoom(), 15));
    },
  });
  locateFab.el.classList.add('session-locate');
  // dragstart only fires for user gestures, never for flyTo / panTo.
  leaflet.on('dragstart', function () { setFollowing(ctx, false); });
  // Other features move the camera too ("Zoom to all", "Show on map"): once a move
  // ends with the user off-centre, offer the locate button.
  leaflet.on('moveend', function () {
    const pos = ctx.store.get().position;
    if (following && pos && !nearCentre(leaflet, pos)) setFollowing(ctx, false);
  });
  setFollowing(ctx, following);
}

/**
 * Update the user position everywhere: store, marker, position:changed event.
 * opts.fly: fly the camera there (and resume following). Otherwise, in follow
 * mode the camera re-centres; when the user is exploring, it stays put.
 */
export function setPosition(ctx, lat, lng, source, opts) {
  const options = opts || {};
  const previous = ctx.store.get().position;
  // Another feature may have moved the camera (flyTo for "Show on map", fitBounds
  // for "Zoom to all"). If the user's previous spot is no longer near the middle of
  // the screen, they are looking at something else: stop following, don't yank.
  if (following && previous && !options.fly && !nearCentre(ctx.map.leaflet, previous)) {
    setFollowing(ctx, false);
  }
  const position = { lat: round6(lat), lng: round6(lng) };
  ctx.store.set({ position: position });
  ctx.events.emit('position:changed', { lat: position.lat, lng: position.lng, source: source });

  const leaflet = ctx.map.leaflet;
  if (options.fly) {
    setFollowing(ctx, true);
    ctx.map.flyTo(position.lat, position.lng, options.zoom || 15);
  } else if (following) {
    leaflet.panTo([position.lat, position.lng]);
  }
}
