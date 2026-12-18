// dev/raw-records.js — the original records of a location-history file, as written,
// for the trip-finder developer page: "what does the file really say about this day?"
// Runs in the browser only; nothing is sent anywhere.
//
//   indexRawRecords(text) -> {format, records: [{startMs, endMs, kind, where, value}], untimed}
//   recordsBetween(index, fromMs, toMs) -> the records that overlap [fromMs, toMs)
//
// value is the record itself (a parsed JSON object) or, for GPX, its XML text.

import { detectFormat, parseTime } from '/js/features/footprints/timeline-parse.js';

function isObj(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function firstKey(obj, keys) {
  for (let i = 0; i < keys.length; i++) if (isObj(obj) && obj[keys[i]] !== undefined) return keys[i];
  return null;
}

function kindOf(obj, keys) {
  return firstKey(obj, keys) || 'record';
}

/** A record with times; end defaults to start. */
function add(list, value, start, end, kind, where) {
  if (start === null || start === undefined) return false;
  list.push({ startMs: start, endMs: end === null || end === undefined ? start : Math.max(start, end), kind: kind, where: where, value: value });
  return true;
}

function deviceRecords(data, list) {
  let untimed = 0;
  (data.semanticSegments || []).forEach(function (seg, i) {
    if (!add(list, seg, parseTime(seg && seg.startTime), parseTime(seg && seg.endTime),
      kindOf(seg, ['visit', 'activity', 'timelinePath']), 'semanticSegments[' + i + ']')) untimed++;
  });
  (data.rawSignals || []).forEach(function (sig, i) {
    const k = kindOf(sig, ['position', 'wifiScan', 'activityRecord']);
    const body = isObj(sig) ? sig[k] : null;
    const t = isObj(body) ? (body.timestamp || body.deliveryTime || null) : null;
    if (!add(list, sig, parseTime(t), null, 'rawSignal ' + k, 'rawSignals[' + i + ']')) untimed++;
  });
  return untimed;
}

function iosRecords(data, list) {
  let untimed = 0;
  data.forEach(function (entry, i) {
    if (!add(list, entry, parseTime(entry && entry.startTime), parseTime(entry && entry.endTime),
      kindOf(entry, ['visit', 'activity', 'timelinePath', 'timelineMemory']), '[' + i + ']')) untimed++;
  });
  return untimed;
}

function semanticRecords(data, list) {
  let untimed = 0;
  (data.timelineObjects || []).forEach(function (obj, i) {
    const k = kindOf(obj, ['placeVisit', 'activitySegment']);
    const dur = isObj(obj) && isObj(obj[k]) ? obj[k].duration : null;
    const start = isObj(dur) ? parseTime(dur.startTimestamp !== undefined ? dur.startTimestamp : dur.startTimestampMs) : null;
    const end = isObj(dur) ? parseTime(dur.endTimestamp !== undefined ? dur.endTimestamp : dur.endTimestampMs) : null;
    if (!add(list, obj, start, end, k, 'timelineObjects[' + i + ']')) untimed++;
  });
  return untimed;
}

function recordsRecords(data, list) {
  let untimed = 0;
  const items = isObj(data) ? data.locations : data;
  (items || []).forEach(function (loc, i) {
    const t = isObj(loc) ? (loc.timestamp !== undefined ? loc.timestamp : loc.timestampMs) : null;
    if (!add(list, loc, parseTime(t), null, 'location', (isObj(data) ? 'locations' : '') + '[' + i + ']')) untimed++;
  });
  return untimed;
}

function gpxRecords(text, list) {
  let untimed = 0;
  const body = text.replace(/<!--[\s\S]*?-->/g, '');
  const re = /<(?:\w+:)?(trkpt|rtept|wpt)\b[^>]*?(?:\/>|>[\s\S]*?<\/(?:\w+:)?\1\s*>)/g;
  let m;
  let n = 0;
  while ((m = re.exec(body)) !== null) {
    const time = /<(?:\w+:)?time(?:\s[^>]*)?>([\s\S]*?)<\/(?:\w+:)?time\s*>/.exec(m[0]);
    if (!add(list, m[0], time ? parseTime(time[1].trim()) : null, null, m[1], m[1] + ' #' + (n + 1))) untimed++;
    n++;
  }
  return untimed;
}

/** All timed records of a file, oldest first (file order kept at equal times). */
export function indexRawRecords(text) {
  const trimmed = text.replace(/^[\ufeff \t\r\n]+/, '');
  const data = trimmed[0] === '<' ? trimmed : JSON.parse(trimmed);
  const format = detectFormat(data);
  const list = [];
  const untimed = {
    google_device: deviceRecords,
    google_ios: iosRecords,
    google_semantic: semanticRecords,
    google_records: recordsRecords,
    gpx: gpxRecords,
  }[format](data, list);
  list.forEach(function (r, i) { r.order = i; });
  list.sort(function (a, b) { return a.startMs - b.startMs || a.order - b.order; });
  return { format: format, records: list, untimed: untimed };
}

/** Records that overlap [fromMs, toMs). */
export function recordsBetween(index, fromMs, toMs) {
  return index.records.filter(function (r) { return r.startMs < toMs && r.endMs >= fromMs; });
}
