// features/footprints/timeline-parse.js — location-history parsers that run in the
// browser (docs/design/trip-import.md). A port of backend
// features/footprints/parsers.py, which stays the reference: same formats, same
// points, same order, same dedupe. Pure functions, no DOM, so they also run in a
// Web Worker (trip-worker.js).
//
//   parseTimeline(text) -> {format, points, activities, labels, stats}
//
// points: [{lat, lng, t, kind: 'visit'|'path', place_name, ms, end?, semantic?}]
//   lat/lng/t/kind/place_name are exactly the server's Point. The rest is extra,
//   for the trip finder only, and is never uploaded: ms = time in epoch ms,
//   end = a visit's end time (ms), semantic = the export's HOME/WORK type.
// activities: [{start, end, type}] (ms, Google activity type such as FLYING)
// labels: [{lat, lng, label: 'HOME'|'WORK'}] from Android userLocationProfile
//
// Errors are thrown as Error with a `code`: unknown_format | no_points | gpx_dtd.

const E7_WRAP = 4294967296; // old Takeout bug: large E7 values wrap to negative
// Coordinate and time strings are short; longer values are rejected before a regex runs
// (PAIR_RE and ISO_RE backtrack quadratically on long runs of digits or spaces).
// Same limit as backend parsers.MAX_VALUE_CHARS.
const MAX_VALUE_CHARS = 64;
const PAIR_RE = /([-+]?\d+(?:\.\d+)?)\s*\u00b0?\s*[,;\s]\s*([-+]?\d+(?:\.\d+)?)\s*\u00b0?/;
const ISO_RE = /^\s*(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?)?\s*(Z|z|[+-]\d{2}(?::?\d{2})?)?\s*$/;
const EPOCH_RE = /^\s*\d{9,14}\s*$/;
const GPX_ROOT_RE = /<(\w+:)?gpx[\s>/]/;
const DTD_RE = /<!\s*(?:DOCTYPE|ENTITY)/i;

// Android / iOS exports have no place names, only a semantic type.
const SEMANTIC_NAMES = {
  HOME: 'Home', INFERRED_HOME: 'Home', TYPE_HOME: 'Home',
  WORK: 'Work', INFERRED_WORK: 'Work', TYPE_WORK: 'Work',
};

function fail(code, message) {
  const err = new Error(message);
  err.code = code;
  return err;
}

function isObj(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function first(d) {
  if (!isObj(d)) return null;
  for (let i = 1; i < arguments.length; i++) {
    const v = d[arguments[i]];
    if (v !== null && v !== undefined) return v;
  }
  return null;
}

/** Like Python's float(): numbers and numeric strings only ('' and '12abc' are not). */
function toNumber(value) {
  if (typeof value === 'number') return value;
  if (typeof value === 'boolean') return value ? 1 : 0;
  if (typeof value === 'string' && value.trim() !== '') return Number(value);
  return NaN;
}

function e7(value) {
  let n = Math.trunc(toNumber(value));
  if (!isFinite(n)) return null;
  if (n > 1800000000) n -= E7_WRAP;
  return n / 1e7;
}

function latlngStr(value) {
  if (typeof value !== 'string' || value.length > MAX_VALUE_CHARS) return null;
  let text = value.trim();
  if (text.toLowerCase().indexOf('geo:') === 0) text = text.slice(4).split(';')[0];
  const m = PAIR_RE.exec(text);
  return m ? [parseFloat(m[1]), parseFloat(m[2])] : null;
}

function deviceLatLng(value) {
  if (isObj(value)) value = first(value, 'latLng', 'LatLng', 'point');
  return latlngStr(value) || [null, null];
}

function valid(lat, lng) {
  if (lat === null || lng === null || lat === undefined || lng === undefined) return false;
  if (!isFinite(lat) || !isFinite(lng)) return false;
  if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return false;
  return !(lat === 0 && lng === 0); // (0, 0) = "no fix" in practice
}

/** Python's datetime only covers the years 1..9999 (a JS Date reaches much further). */
function inDatetimeRange(ms) {
  const year = new Date(ms).getUTCFullYear(); // NaN for an invalid date
  return year >= 1 && year <= 9999;
}

/** ISO 8601 (any offset / fraction, naive = UTC) or epoch ms / s -> epoch ms, or null. */
export function parseTime(value) {
  if (value === null || value === undefined || typeof value === 'boolean') return null;
  if (typeof value === 'string' && value.length > MAX_VALUE_CHARS) return null;
  if (typeof value === 'number' || (typeof value === 'string' && EPOCH_RE.test(value))) {
    const n = Number(value);
    if (!isFinite(n)) return null;
    const ms = n > 1e11 ? n : n * 1000; // timestampMs vs epoch seconds
    return inDatetimeRange(ms) ? Math.floor(ms) : null;
  }
  if (typeof value !== 'string') return null;
  const m = ISO_RE.exec(value);
  if (!m) return null;
  const y = +m[1];
  if (y < 1) return null;
  const frac = (m[7] || '0').slice(0, 3);
  const ms3 = +(frac + '00').slice(0, 3);
  const date = new Date(0);
  date.setUTCFullYear(y, +m[2] - 1, +m[3]);
  date.setUTCHours(+(m[4] || 0), +(m[5] || 0), +(m[6] || 0), ms3);
  // Reject what Python's datetime rejects (Feb 30, hour 24, ...).
  if (date.getUTCMonth() !== +m[2] - 1 || date.getUTCDate() !== +m[3] ||
      date.getUTCHours() !== +(m[4] || 0) || date.getUTCMinutes() !== +(m[5] || 0) ||
      date.getUTCSeconds() !== +(m[6] || 0)) return null;
  let ms = date.getTime();
  const tz = m[8];
  if (tz && tz !== 'Z' && tz !== 'z') {
    const sign = tz[0] === '+' ? 1 : -1;
    const digits = tz.slice(1).replace(':', '');
    ms -= sign * (parseInt(digits.slice(0, 2), 10) * 60 + (parseInt(digits.slice(2, 4), 10) || 0)) * 60000;
  }
  return inDatetimeRange(ms) ? ms : null;
}

function toIso(ms) {
  return new Date(ms).toISOString(); // "...T05:25:00.000Z", like core.ids.to_iso
}

function cleanName(value) {
  if (typeof value !== 'string') return null;
  const text = value.split(/\s+/).filter(Boolean).join(' ');
  // 200 code points, like Python's text[:200]; slice() counts UTF-16 units and could
  // cut an emoji in half, leaving a lone surrogate the server rejects.
  return (text.length <= 200 ? text : Array.from(text).slice(0, 200).join('')) || null;
}

/** Python's round(x, 6). toFixed rounds the exact binary value like Python does;
 *  Math.round(x * 1e6) does not (35.0256815 -> 35.025682 instead of 35.025681). */
function round6(x) {
  return parseFloat(x.toFixed(6));
}

function Collector() {
  this.points = [];
  this.activities = [];
  this.labels = [];
  this.skipped = 0;
  this.seq = 0;
}

Collector.prototype.add = function (lat, lng, ms, kind, placeName, extra) {
  if (ms === null || ms === undefined || !valid(lat, lng)) {
    this.skipped += 1;
    return false;
  }
  const p = {
    lat: round6(lat), lng: round6(lng), t: toIso(ms), kind: kind,
    place_name: kind === 'visit' ? cleanName(placeName) : null,
    ms: ms, seq: this.seq++,
  };
  if (extra) Object.keys(extra).forEach(function (k) { if (extra[k] !== null && extra[k] !== undefined) p[k] = extra[k]; });
  this.points.push(p);
  return true;
};

function haversineM(lat1, lng1, lat2, lng2) {
  const r = Math.PI / 180;
  const s = Math.sin((lat2 - lat1) * r / 2) * Math.sin((lat2 - lat1) * r / 2) +
    Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin((lng2 - lng1) * r / 2) * Math.sin((lng2 - lng1) * r / 2);
  return 2 * 6371000 * Math.asin(Math.min(1, Math.sqrt(s)));
}

/** Spread start..end over a polyline proportionally to distance travelled. */
function interpolateTimes(coords, start, end) {
  if (coords.length === 1) return [start];
  const legs = [];
  let total = 0;
  for (let i = 1; i < coords.length; i++) {
    const leg = haversineM(coords[i - 1][0], coords[i - 1][1], coords[i][0], coords[i][1]);
    legs.push(leg);
    total += leg;
  }
  const times = [start];
  let walked = 0;
  for (let i = 0; i < legs.length; i++) {
    walked += legs[i];
    const frac = total > 0 ? walked / total : (i + 1) / legs.length;
    times.push(start + Math.floor((end - start) * frac));
  }
  return times;
}

// ---- format 1: google_semantic (Takeout "Semantic Location History") ----------
function semanticDuration(obj) {
  const dur = obj.duration || {};
  const start = parseTime(first(dur, 'startTimestamp', 'startTimestampMs'));
  const end = parseTime(first(dur, 'endTimestamp', 'endTimestampMs'));
  return [start, end === null ? start : end];
}

function e7Pair(d) {
  if (!isObj(d)) return [null, null];
  return [e7(first(d, 'latE7', 'latitudeE7')), e7(first(d, 'lngE7', 'longitudeE7'))];
}

function semanticVisit(visit, out) {
  const loc = visit.location || {};
  let lat = e7(loc.latitudeE7);
  let lng = e7(loc.longitudeE7);
  if (lat === null || lng === null) {
    lat = e7(visit.centerLatE7);
    lng = e7(visit.centerLngE7);
  }
  const se = semanticDuration(visit);
  out.add(lat, lng, se[0], 'visit', first(loc, 'name', 'address'),
    { end: se[1], semantic: typeof loc.semanticType === 'string' ? loc.semanticType.toUpperCase() : null });
}

function waypointsWithTimes(seg, start, end, out) {
  const coords = [];
  const wps = (seg.waypointPath || {}).waypoints || [];
  wps.forEach(function (w) {
    const p = e7Pair(w);
    if (valid(p[0], p[1])) coords.push(p);
    else out.skipped += 1;
  });
  if (!coords.length) return [];
  const firstP = e7Pair(seg.startLocation);
  const lastP = e7Pair(seg.endLocation);
  const hasFirst = valid(firstP[0], firstP[1]);
  const poly = (hasFirst ? [firstP] : []).concat(coords, valid(lastP[0], lastP[1]) ? [lastP] : []);
  const times = interpolateTimes(poly, start, end);
  const inner = hasFirst ? times.slice(1) : times;
  return coords.map(function (c, i) { return [c[0], c[1], inner[i]]; });
}

function semanticActivity(seg, out) {
  const se = semanticDuration(seg);
  const start = se[0];
  const end = se[1];
  if (start === null) {
    out.skipped += 1;
    return;
  }
  if (typeof seg.activityType === 'string') out.activities.push({ start: start, end: end, type: seg.activityType });
  const raw = (seg.simplifiedRawPath || {}).points || [];
  const timed = raw.filter(function (p) { return isObj(p) && first(p, 'timestamp', 'timestampMs') !== null; });
  const s = e7Pair(seg.startLocation);
  out.add(s[0], s[1], start, 'path');
  if (timed.length) {
    timed.forEach(function (p) {
      const ll = e7Pair(p);
      out.add(ll[0], ll[1], parseTime(first(p, 'timestamp', 'timestampMs')), 'path');
    });
  } else {
    waypointsWithTimes(seg, start, end, out).forEach(function (w) { out.add(w[0], w[1], w[2], 'path'); });
  }
  const e = e7Pair(seg.endLocation);
  out.add(e[0], e[1], end, 'path');
}

function parseSemantic(data, out) {
  (data.timelineObjects || []).forEach(function (obj) {
    if (!isObj(obj)) out.skipped += 1;
    else if (isObj(obj.placeVisit)) semanticVisit(obj.placeVisit, out);
    else if (isObj(obj.activitySegment)) semanticActivity(obj.activitySegment, out);
    else out.skipped += 1;
  });
}

// ---- format 2: google_records (Takeout Records.json) ---------------------------
function parseRecords(data, out) {
  const items = isObj(data) ? data.locations : data;
  (items || []).forEach(function (loc) {
    if (!isObj(loc)) {
      out.skipped += 1;
      return;
    }
    out.add(e7(loc.latitudeE7), e7(loc.longitudeE7), parseTime(first(loc, 'timestamp', 'timestampMs')), 'path');
  });
}

// ---- format 3 + 4: google_device (Android Timeline.json) / google_ios ----------
function visitName(top) {
  return first(top, 'name') || SEMANTIC_NAMES[String(top.semanticType || '').toUpperCase()] || null;
}

function addVisitAndActivity(entry, start, end, out) {
  let handled = false;
  if (isObj(entry.visit)) {
    const top = entry.visit.topCandidate || {};
    const ll = deviceLatLng(top.placeLocation);
    out.add(ll[0], ll[1], start, 'visit', visitName(top),
      { end: end, semantic: typeof top.semanticType === 'string' ? top.semanticType.toUpperCase() : null });
    handled = true;
  }
  if (isObj(entry.activity)) {
    const act = entry.activity;
    const type = first(act.topCandidate, 'type');
    if (typeof type === 'string' && start !== null) out.activities.push({ start: start, end: end, type: type.toUpperCase() });
    const a = deviceLatLng(act.start);
    const b = deviceLatLng(act.end);
    out.add(a[0], a[1], start, 'path');
    out.add(b[0], b[1], end, 'path');
    handled = true;
  }
  return handled;
}

function parseDevice(data, out) {
  (data.semanticSegments || []).forEach(function (seg) {
    if (!isObj(seg)) {
      out.skipped += 1;
      return;
    }
    const start = parseTime(seg.startTime);
    const endT = parseTime(seg.endTime);
    const end = endT === null ? start : endT;
    let handled = addVisitAndActivity(seg, start, end, out);
    if (Array.isArray(seg.timelinePath)) {
      handled = true;
      seg.timelinePath.forEach(function (p) {
        const ll = deviceLatLng(isObj(p) ? p.point : null);
        out.add(ll[0], ll[1], parseTime(first(p, 'time')), 'path');
      });
    }
    if (!handled && !('timelineMemory' in seg)) out.skipped += 1;
  });
  (data.rawSignals || []).forEach(function (sig) {
    const pos = isObj(sig) ? sig.position : null;
    if (isObj(pos)) {
      const ll = deviceLatLng(pos);
      out.add(ll[0], ll[1], parseTime(pos.timestamp), 'path');
    }
  });
  const places = ((data.userLocationProfile || {}).frequentPlaces) || [];
  places.forEach(function (fp) {
    if (!isObj(fp)) return;
    const ll = deviceLatLng(fp.placeLocation);
    const label = String(fp.label || '').toUpperCase();
    if (valid(ll[0], ll[1]) && (label === 'HOME' || label === 'WORK')) {
      out.labels.push({ lat: ll[0], lng: ll[1], label: label });
    }
  });
}

function iosOffsetTime(start, point) {
  const raw = point.durationMinutesOffsetFromStartTime;
  const minutes = raw === undefined ? 0 : toNumber(raw);
  if (!isFinite(minutes)) return null;
  const ms = start + minutes * 60000;
  return inDatetimeRange(ms) ? Math.floor(ms) : null;
}

function parseIos(data, out) {
  data.forEach(function (entry) {
    if (!isObj(entry)) {
      out.skipped += 1;
      return;
    }
    const start = parseTime(entry.startTime);
    const endT = parseTime(entry.endTime);
    const end = endT === null ? start : endT;
    let handled = addVisitAndActivity(entry, start, end, out);
    if (Array.isArray(entry.timelinePath)) {
      handled = true;
      entry.timelinePath.forEach(function (p) {
        if (!isObj(p) || start === null) {
          out.skipped += 1;
          return;
        }
        const ll = deviceLatLng(p.point);
        out.add(ll[0], ll[1], iosOffsetTime(start, p), 'path');
      });
    }
    if (!handled && !('timelineMemory' in entry)) out.skipped += 1;
  });
}

// ---- format 5: gpx (no DOMParser in a worker: a small tag scanner) -------------
const XML_ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };

function xmlText(raw) {
  if (raw === null || raw === undefined) return null;
  let text = raw.replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, function (_, c) { return c; });
  text = text.replace(/<[^>]*>/g, '');
  text = text.replace(/&(#x[0-9a-f]+|#\d+|\w+);/gi, function (all, ent) {
    if (ent[0] === '#') {
      const code = ent[1] === 'x' || ent[1] === 'X' ? parseInt(ent.slice(2), 16) : parseInt(ent.slice(1), 10);
      return isFinite(code) && code > 0 && code < 0x110000 ? String.fromCodePoint(code) : all;
    }
    return Object.prototype.hasOwnProperty.call(XML_ENTITIES, ent) ? XML_ENTITIES[ent] : all;
  });
  return text.trim() || null;
}

function childText(body, name) {
  const re = new RegExp('<(?:\\w+:)?' + name + '(?:\\s[^>]*)?>([\\s\\S]*?)</(?:\\w+:)?' + name + '\\s*>');
  const m = re.exec(body || '');
  return m ? xmlText(m[1]) : null;
}

function attr(attrs, name) {
  const m = new RegExp('(?:^|\\s)' + name + '\\s*=\\s*("([^"]*)"|\'([^\']*)\')').exec(attrs);
  if (!m) return null;
  const n = toNumber(m[2] !== undefined ? m[2] : m[3]);
  return isFinite(n) ? n : null;
}

function parseGpx(text, out) {
  if (DTD_RE.test(text)) throw fail('gpx_dtd', 'GPX files must not contain DOCTYPE or ENTITY declarations.');
  const body = text.replace(/<!--[\s\S]*?-->/g, '');
  const re = /<(?:\w+:)?(trkpt|rtept|wpt)\b([^>]*?)(?:\/>|>([\s\S]*?)<\/(?:\w+:)?\1\s*>)/g;
  let m;
  while ((m = re.exec(body)) !== null) {
    const kind = m[1] === 'wpt' ? 'visit' : 'path';
    const lat = attr(m[2], 'lat');
    const lng = attr(m[2], 'lon');
    const name = kind === 'visit' ? childText(m[3], 'name') : null;
    out.add(lat, lng, parseTime(childText(m[3], 'time')), kind, name);
  }
}

// ---- detection + entry point ---------------------------------------------------
function looksLikeIos(items) {
  const keys = ['visit', 'activity', 'timelinePath', 'timelineMemory'];
  return items.slice(0, 50).some(function (e) {
    return isObj(e) && 'startTime' in e && keys.some(function (k) { return k in e; });
  });
}

function looksLikeRecords(items) {
  return items.slice(0, 50).some(function (e) { return isObj(e) && 'latitudeE7' in e; });
}

const UNKNOWN_FORMAT_MSG = 'Unrecognized file format. Please use a Google Maps Timeline export as JSON' +
  ' (Timeline.json from your phone, Records.json from Takeout, or a monthly' +
  ' Semantic Location History file), or a GPX file.';

function coerce(text) {
  if (typeof text !== 'string') return text;
  const trimmed = text.replace(/^[\ufeff \t\r\n]+/, '');
  if (trimmed[0] === '<') return trimmed;
  try {
    return JSON.parse(trimmed);
  } catch (e) {
    throw fail('unknown_format', UNKNOWN_FORMAT_MSG);
  }
}

/** Name of the format of `data` (text or parsed JSON). Throws unknown_format. */
export function detectFormat(data) {
  if (typeof data === 'string') {
    if (GPX_ROOT_RE.test(data)) return 'gpx';
  } else if (isObj(data)) {
    if (Array.isArray(data.timelineObjects)) return 'google_semantic';
    if (Array.isArray(data.locations)) return 'google_records';
    if (Array.isArray(data.semanticSegments) || Array.isArray(data.rawSignals)) return 'google_device';
  } else if (Array.isArray(data)) {
    if (looksLikeIos(data)) return 'google_ios';
    if (looksLikeRecords(data)) return 'google_records';
  }
  throw fail('unknown_format', UNKNOWN_FORMAT_MSG);
}

const PARSERS = {
  google_semantic: parseSemantic,
  google_records: parseRecords,
  google_device: parseDevice,
  google_ios: parseIos,
  gpx: parseGpx,
};

function sameAsPrevious(prev, p) {
  if (!prev) return false;
  const sameSpot = prev.lat === p.lat && prev.lng === p.lng && prev.kind === p.kind && prev.place_name === p.place_name;
  return sameSpot && (p.kind === 'path' || prev.t === p.t);
}

function dedupe(points) {
  const result = [];
  const seen = new Set();
  points.forEach(function (p) {
    const key = p.t + '|' + p.lat + '|' + p.lng + '|' + p.kind + '|' + p.place_name;
    if (seen.has(key) || sameAsPrevious(result.length ? result[result.length - 1] : null, p)) return;
    seen.add(key);
    result.push(p);
  });
  return result;
}

/** Detect + parse a whole export (text). See the header for the result. */
export function parseTimeline(text) {
  const data = coerce(text);
  const format = detectFormat(data);
  const out = new Collector();
  PARSERS[format](data, out);
  // Stable sort by time; at equal times a visit comes before the path leaving it.
  out.points.sort(function (a, b) {
    return (a.ms - b.ms) || ((a.kind === 'visit' ? 0 : 1) - (b.kind === 'visit' ? 0 : 1)) || (a.seq - b.seq);
  });
  const points = dedupe(out.points);
  points.forEach(function (p) { delete p.seq; });
  if (!points.length) throw fail('no_points', 'The file has no usable location records.');
  out.activities.sort(function (a, b) { return a.start - b.start; });
  const visits = points.filter(function (p) { return p.kind === 'visit'; }).length;
  return {
    format: format,
    points: points,
    activities: out.activities,
    labels: out.labels,
    stats: { detected_format: format, points: points.length, visits: visits, paths: points.length - visits, skipped: out.skipped },
  };
}
