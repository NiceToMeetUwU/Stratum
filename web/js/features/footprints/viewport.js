// features/footprints/viewport.js — which part of the map the trails are loaded for.
//
// Trails are fetched for the visible map area padded on every side (bbox), so the
// server's per-trail max_points budget is spent near what the user looks at: a
// friend's 3-year timeline still shows the exact Kyoto streets he walked. We
// refetch only when the view leaves the loaded area or the zoom changes a lot.
// extentBox / boxInView tell the Trips dropdown which whole trips touch the view.

const PAD = 0.5; // load 50% extra on every side so small pans need no refetch
const REFETCH_ZOOM_DELTA = 2; // zooming in this much -> refetch for finer detail

function wrapLng(lng) {
  return ((((lng + 180) % 360) + 360) % 360) - 180;
}

/**
 * The area to load for the current view:
 * { bounds: L.LatLngBounds (padded, unwrapped), zoom, bbox: 'minLat,minLng,maxLat,maxLng' | null }
 * bbox is null when the view spans the whole world (no filter needed).
 */
export function loadArea(leaflet) {
  const bounds = leaflet.getBounds().pad(PAD);
  const south = Math.max(-90, bounds.getSouth());
  const north = Math.min(90, bounds.getNorth());
  let bbox = null;
  if (bounds.getEast() - bounds.getWest() < 360) {
    // Wrapped west > east means the box crosses the antimeridian (the API supports it).
    bbox = [south, wrapLng(bounds.getWest()), north, wrapLng(bounds.getEast())]
      .map(function (v) { return v.toFixed(5); })
      .join(',');
  }
  return { bounds: bounds, zoom: leaflet.getZoom(), bbox: bbox };
}

/** True if the current view is no longer covered well by `loaded` (a loadArea() result). */
export function needsReload(loaded, leaflet) {
  if (!loaded) return true;
  if (!loaded.bounds.contains(leaflet.getBounds())) return true;
  return Math.abs(leaflet.getZoom() - loaded.zoom) >= REFETCH_ZOOM_DELTA;
}

/** {south, west, north, east} around `points` ({lat, lng}), or null without points. */
export function extentBox(points) {
  if (!points.length) return null;
  const box = { south: 90, west: 180, north: -90, east: -180 };
  points.forEach(function (p) {
    box.south = Math.min(box.south, p.lat);
    box.north = Math.max(box.north, p.lat);
    box.west = Math.min(box.west, p.lng);
    box.east = Math.max(box.east, p.lng);
  });
  return box;
}

/**
 * Does `box` (an extentBox, longitudes in -180..180) intersect `view` (L.LatLngBounds,
 * longitudes may be unwrapped past ±180 after panning around the world)?
 */
export function boxInView(box, view) {
  if (!box) return false;
  if (box.south > view.getNorth() || box.north < view.getSouth()) return false;
  const west = view.getWest();
  const east = view.getEast();
  if (east - west >= 360) return true;
  // Try the copies of the box one or two worlds over, so an unwrapped view still matches.
  for (let k = -2; k <= 2; k++) {
    if (box.west + k * 360 <= east && box.east + k * 360 >= west) return true;
  }
  return false;
}
