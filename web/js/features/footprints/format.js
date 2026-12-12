// features/footprints/format.js — date helpers shared by the footprints modules.

function pad(n) {
  return n < 10 ? '0' + n : String(n);
}

/**
 * Calendar date AT THE PLACE, approximated like the backend: UTC + round(lng / 15) h.
 * So a 07:30 Kyoto visit shows its Kyoto date no matter the viewer's timezone.
 * → {y, m, d} or null.
 */
export function placeDate(iso, lng) {
  const ms = Date.parse(iso);
  if (isNaN(ms)) return null;
  const shifted = new Date(ms + Math.round((lng || 0) / 15) * 3600 * 1000);
  return { y: shifted.getUTCFullYear(), m: shifted.getUTCMonth() + 1, d: shifted.getUTCDate() };
}

/** "2023/11/19" (date at the place, see placeDate). */
export function formatPlaceDay(iso, lng) {
  const p = placeDate(iso, lng);
  return p ? p.y + '/' + pad(p.m) + '/' + pad(p.d) : '';
}

function localDate(iso) {
  const dt = new Date(iso);
  return isNaN(dt.getTime()) ? null : { y: dt.getFullYear(), m: dt.getMonth() + 1, d: dt.getDate() };
}

/** "2023/11/18 – 11/20", "2023/11/18" (same day) or "2023/12/30 – 2024/01/02" (viewer's timezone). */
export function formatRange(startIso, endIso) {
  const a = localDate(startIso);
  const b = localDate(endIso) || a;
  if (!a) return '';
  const first = a.y + '/' + pad(a.m) + '/' + pad(a.d);
  if (a.y === b.y && a.m === b.m && a.d === b.d) return first;
  if (a.y === b.y) return first + ' – ' + pad(b.m) + '/' + pad(b.d);
  return first + ' – ' + b.y + '/' + pad(b.m) + '/' + pad(b.d);
}
