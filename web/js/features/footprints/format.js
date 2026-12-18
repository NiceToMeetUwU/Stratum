// features/footprints/format.js — date helpers shared by the footprints modules.
//
// Every footprint date is shown in the approximate local time AT THE PLACE, with
// the same rule as the backend (core/geo.py utc_offset_hours): UTC + round(lng / 15) h.
// So a 07:30 Kyoto visit shows its Kyoto date no matter the viewer's timezone, and
// a trip's range matches its server-side default title.

function pad(n) {
  return n < 10 ? '0' + n : String(n);
}

/** Approximate UTC offset (whole hours) at a longitude. Math.round = backend rule. */
export function utcOffsetHours(lng) {
  const n = Number(lng);
  return isFinite(n) ? Math.round(n / 15) : 0;
}

/** {y, m, d} of `iso` shifted by `offsetHours`, or null for a bad timestamp. */
function shiftedDate(iso, offsetHours) {
  const ms = Date.parse(iso);
  if (isNaN(ms)) return null;
  const shifted = new Date(ms + (offsetHours || 0) * 3600 * 1000);
  return { y: shifted.getUTCFullYear(), m: shifted.getUTCMonth() + 1, d: shifted.getUTCDate() };
}

/** Calendar date at the place (see the header) → {y, m, d} or null. */
export function placeDate(iso, lng) {
  return shiftedDate(iso, utcOffsetHours(lng));
}

function ymd(p) {
  return p.y + '/' + pad(p.m) + '/' + pad(p.d);
}

/** "2023/11/19" (date at the place, see placeDate). */
export function formatPlaceDay(iso, lng) {
  const p = placeDate(iso, lng);
  return p ? ymd(p) : '';
}

/**
 * A trip's date range in its own local dates. `offsetHours` is the import's
 * utc_offset_hours (from the API: offset of the mean longitude of its points).
 * → "2023/11/18 – 11/20", "2023/11/18" (same day) or "2023/12/30 – 2024/01/02".
 */
export function formatRange(startIso, endIso, offsetHours) {
  const a = shiftedDate(startIso, offsetHours);
  const b = shiftedDate(endIso, offsetHours) || a;
  if (!a) return '';
  const first = ymd(a);
  if (a.y === b.y && a.m === b.m && a.d === b.d) return first;
  if (a.y === b.y) return first + ' – ' + pad(b.m) + '/' + pad(b.d);
  return first + ' – ' + ymd(b);
}
