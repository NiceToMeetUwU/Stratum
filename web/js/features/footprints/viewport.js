// features/footprints/viewport.js — which part of the map the trails are loaded for.
//
// Trails are fetched for the visible map area padded on every side (bbox), so the
// server's per-trail max_points budget is spent near what the user looks at: a
// friend's 3-year timeline still shows the exact Kyoto streets he walked. We
// refetch only when the view leaves the loaded area or the zoom changes a lot.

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
