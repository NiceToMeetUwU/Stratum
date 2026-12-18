// core/geo.js — distance helpers. Points are {lat, lng}.

import { getLang, t } from './i18n.js';

const EARTH_RADIUS_M = 6371008.8;

function toRad(deg) {
  return (deg * Math.PI) / 180;
}

/** Great-circle (haversine) distance in meters. */
export function distanceM(a, b) {
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const s =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
  return 2 * EARTH_RADIUS_M * Math.asin(Math.min(1, Math.sqrt(s)));
}

/** "120 m" / "3.4 km" (localized via core.unit.*). ≥100 km drops decimals. */
export function formatDistance(m) {
  if (m === null || m === undefined || isNaN(m)) return '';
  // Round first so 999.6 m becomes "1 km", not "1000 m".
  if (Math.round(m) < 1000) return t('core.unit.m', { n: Math.round(m) });
  const km = m / 1000;
  const n = km >= 100 ? Math.round(km).toLocaleString(getLang()) : (Math.round(km * 10) / 10).toString();
  return t('core.unit.km', { n: n });
}

/** Move a point by meters north / east (used by the location simulator). */
export function offsetM(point, northM, eastM) {
  const dLat = northM / 111320;
  const dLng = eastM / (111320 * Math.cos(toRad(point.lat)));
  return { lat: point.lat + dLat, lng: point.lng + dLng };
}

export const geo = { distanceM, formatDistance, offsetM };
export default geo;
