// features/footprints/trip-finder.js — finds the trips in a whole location history
// (docs/design/trip-import.md "Detection pipeline"). Pure functions, no DOM: runs
// in a Web Worker (trip-worker.js) on the user's device, so the full history never
// leaves it.
//
//   findTrips(parsed, {home?, rules?}) -> {trips, anchors, routineCells, dropped, removed, stats}
//   explainDay(parsed, result, '2025-10-25') -> every point of that date and what became of it
//
// parsed: parseTimeline() output (timeline-parse.js). home: the Stratum profile's
// {lat, lng}, optional. Every trip carries its own points (server Point shape plus
// `ms`), already trimmed around home and everyday places; `trimmed` and `removed`
// list what was left out (near home, GPS spikes, in flight, jitter) for inspection.
//
// Place-local time follows the app-wide rule: UTC + round(lng / 15) h.

export const TRIP_RULES = {
  awayM: 30000,            // a point is "away" at least this far from home...
  routineClearM: 5000,     // ...and this far from every everyday place
  trimM: 5000,             // trip points this close to home / everyday places are dropped
  minHours: 4,             // a trip lasts at least this long, or covers a night
  nightHour: 3,            // the local hour that makes a trip "overnight"
  maxGapH: 48,             // missing data while away does not split a trip
  backSplitH: 6,           // back in the everyday area this long ends a trip
  cellDeg: 0.0135,         // about 1.5 km cells for everyday places
  routineWindowWeeks: 8,   // an everyday place is used in at least
  routineMinWeeks: 5,      //   5 of any 8 consecutive weeks
  frequentMinDays: 4,      // routine summary: cells with stays on at least 4 days
  stayRadiusM: 200,        // raw points this close together...
  stayMinMinutes: 10,      // ...for this long are a stay
  spikeKmh: 250,           // a lone point reached and left faster than this...
  spikeReturn: 0.3,        // ...whose neighbours are this close (share of the jump) is a GPS spike
  jitterM: 25,             // a path point this close to the previous one...
  jitterMinutes: 5,        // ...within this time adds nothing
  recurringMin: 3,         // a destination visited on 3 trips...
  recurringDays: 365,      // ...within a year is "recurring"
  recurringM: 15000,       // trips this close count as the same destination
  walkMaxKmh: 7,           // without a travel mode from the export: faster than this is a ride
  gapHours: 6,             // ...and a step with no data this long is a gap, not a leg
  transferMaxM: 500,       // a walk this short between two rides is a transfer...
  transferMaxMinutes: 30,  // ...if it also takes less than this: one ride
};

const HOUR = 3600000;
const DAY = 86400000;
const HOME_TYPES = { HOME: 1, INFERRED_HOME: 1, TYPE_HOME: 1 };
const WORK_TYPES = { WORK: 1, INFERRED_WORK: 1, TYPE_WORK: 1 };

export function distanceM(a, b) {
  const r = Math.PI / 180;
  const dLat = (b.lat - a.lat) * r;
  const dLng = (b.lng - a.lng) * r;
  const s = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
  return 2 * 6371008.8 * Math.asin(Math.min(1, Math.sqrt(s)));
}

export function utcOffsetHours(lng) {
  return isFinite(lng) ? Math.round(lng / 15) : 0;
}

/** "2025-10-25": calendar date at the place (UTC + offsetHours). */
export function localDateKey(ms, offsetHours) {
  return new Date(ms + offsetHours * HOUR).toISOString().slice(0, 10);
}

function nearest(p, anchors) {
  let best = Infinity;
  for (let i = 0; i < anchors.length; i++) {
    const d = distanceM(p, anchors[i]);
    if (d < best) best = d;
  }
  return best;
}

function meanLng(values) {
  if (!values.length) return 0;
  let lo = Infinity;
  let hi = -Infinity;
  let sum = 0;
  values.forEach(function (v) { lo = Math.min(lo, v); hi = Math.max(hi, v); sum += v; });
  if (hi - lo <= 180) return sum / values.length;
  let shifted = 0;
  values.forEach(function (v) { shifted += v < 0 ? v + 360 : v; });
  shifted /= values.length;
  return shifted > 180 ? shifted - 360 : shifted;
}

// ---- grid cells ----------------------------------------------------------------
function cellOf(lat, lng, cellDeg) {
  const row = Math.floor(lat / cellDeg);
  const centerLat = (row + 0.5) * cellDeg;
  const lngDeg = cellDeg / Math.max(0.2, Math.cos(centerLat * Math.PI / 180));
  const col = Math.floor(lng / lngDeg);
  return { key: row + ':' + col, lat: centerLat, lng: (col + 0.5) * lngDeg };
}

/** Monday-based week number at the place (epoch day 0 = Thursday). */
function weekOf(ms, offsetHours) {
  return Math.floor((Math.floor((ms + offsetHours * HOUR) / DAY) + 3) / 7);
}

function usedInMostWeeks(weeks, rules) {
  const list = Array.from(weeks).sort(function (a, b) { return a - b; });
  let j = 0;
  for (let i = 0; i < list.length; i++) {
    if (j < i) j = i;
    while (j + 1 < list.length && list[j + 1] - list[i] < rules.routineWindowWeeks) j++;
    if (j - i + 1 >= rules.routineMinWeeks) return true;
  }
  return false;
}

/** Local nights (date keys) whose nightHour falls inside [start, end]. */
function nightsCovered(start, end, offsetHours, nightHour) {
  const nights = [];
  const shift = offsetHours * HOUR - nightHour * HOUR;
  let day = Math.ceil((start + shift) / DAY);
  const last = Math.floor((end + shift) / DAY);
  for (; day <= last && nights.length < 400; day++) nights.push(new Date(day * DAY).toISOString().slice(0, 10));
  return nights;
}

// ---- 1. noise ------------------------------------------------------------------
function inFlight(points, activities) {
  const flights = activities.filter(function (a) { return a.type === 'FLYING' && a.end > a.start; });
  const drop = new Set();
  if (!flights.length) return drop;
  let k = 0;
  points.forEach(function (p, i) {
    while (k < flights.length && flights[k].end <= p.ms) k++;
    if (k < flights.length && p.kind === 'path' && p.ms > flights[k].start && p.ms < flights[k].end) drop.add(i);
  });
  return drop;
}

/** A point the finder left out, for inspection (dev page): never uploaded. */
function removedPoint(p, reason) {
  return { lat: p.lat, lng: p.lng, ms: p.ms, kind: p.kind, reason: reason };
}

function clean(points, activities, rules) {
  const flight = inFlight(points, activities);
  const removed = [];
  let kept = points.filter(function (p, i) {
    if (flight.has(i)) removed.push(removedPoint(p, 'flight'));
    return !flight.has(i);
  });

  // A lone point that is reached and left at an impossible speed, while its two
  // neighbours stay close together, is a GPS glitch. "Reached from" counts from
  // the last moment we know they were at the previous spot: a visit's end (the
  // departure sample itself is often dropped as a duplicate of the arrival).
  const spikes = [];
  const noSpike = [];
  let lastVisit = null;
  for (let i = 0; i < kept.length; i++) {
    const p = kept[i];
    const prev = noSpike.length ? noSpike[noSpike.length - 1] : null;
    const next = kept[i + 1];
    if (prev && next && p.kind === 'path') {
      let leftMs = prev.ms;
      if (lastVisit && lastVisit.end && lastVisit.end <= p.ms && distanceM(lastVisit, prev) < 100) {
        leftMs = Math.max(leftMs, lastVisit.end);
      }
      const d1 = distanceM(prev, p);
      const d2 = distanceM(p, next);
      const v1 = d1 / Math.max(60, (p.ms - leftMs) / 1000) * 3.6;
      const v2 = d2 / Math.max(60, (next.ms - p.ms) / 1000) * 3.6;
      if (v1 > rules.spikeKmh && v2 > rules.spikeKmh && distanceM(prev, next) < rules.spikeReturn * Math.min(d1, d2)) {
        spikes.push(p);
        removed.push(removedPoint(p, 'spike'));
        continue;
      }
    }
    if (p.kind === 'visit') lastVisit = p;
    noSpike.push(p);
  }
  kept = noSpike;

  let jitter = 0;
  const out = [];
  kept.forEach(function (p) {
    const prev = out.length ? out[out.length - 1] : null;
    if (prev && p.kind === 'path' && p.ms - prev.ms <= rules.jitterMinutes * 60000 &&
        distanceM(prev, p) <= rules.jitterM) {
      jitter++;
      removed.push(removedPoint(p, 'jitter'));
      return;
    }
    out.push(p);
  });
  removed.sort(function (a, b) { return a.ms - b.ms; });
  return { points: out, flightPoints: flight.size, spikes: spikes, jitter: jitter, removed: removed };
}

// ---- 2. stays ------------------------------------------------------------------
function findStays(points, rules) {
  const stays = [];
  points.forEach(function (p) {
    if (p.kind === 'visit') stays.push({ lat: p.lat, lng: p.lng, start: p.ms, end: Math.max(p.ms, p.end || p.ms), semantic: p.semantic || null });
  });
  // Raw positions that stay put (Records.json, raw signals) are stays too.
  let i = 0;
  while (i < points.length) {
    if (points[i].kind !== 'path') { i++; continue; }
    let j = i;
    while (j + 1 < points.length && points[j + 1].kind === 'path' && distanceM(points[i], points[j + 1]) <= rules.stayRadiusM) j++;
    if (j > i && points[j].ms - points[i].ms >= rules.stayMinMinutes * 60000) {
      let lat = 0;
      let lng = 0;
      for (let k = i; k <= j; k++) { lat += points[k].lat; lng += points[k].lng; }
      stays.push({ lat: lat / (j - i + 1), lng: lng / (j - i + 1), start: points[i].ms, end: points[j].ms, semantic: null });
    }
    i = j + 1;
  }
  return stays;
}

// ---- 3. anchors (home + everyday places) ------------------------------------------
function findAnchors(stays, labels, home, rules) {
  const cells = new Map();
  stays.forEach(function (s) {
    const c = cellOf(s.lat, s.lng, rules.cellDeg);
    let cell = cells.get(c.key);
    if (!cell) {
      cell = { key: c.key, lat: 0, lng: 0, n: 0, weeks: new Set(), nightWeeks: new Set(), nights: new Set(), days: new Set(), ms: 0 };
      cells.set(c.key, cell);
    }
    const off = utcOffsetHours(s.lng);
    cell.lat += s.lat;
    cell.lng += s.lng;
    cell.n += 1;
    cell.ms += s.end - s.start;
    cell.weeks.add(weekOf(s.start, off));
    cell.days.add(localDateKey(s.start, off));
    nightsCovered(s.start, s.end, off, rules.nightHour).forEach(function (night) {
      cell.nights.add(night);
      cell.nightWeeks.add(weekOf(Date.parse(night + 'T12:00:00Z'), 0));
    });
  });
  const list = Array.from(cells.values()).map(function (c) {
    return { key: c.key, lat: c.lat / c.n, lng: c.lng / c.n, weeks: c.weeks, nightWeeks: c.nightWeeks, nights: c.nights.size, days: c.days, ms: c.ms };
  });

  const homes = [];
  const routine = [];
  if (home && isFinite(home.lat) && isFinite(home.lng)) homes.push({ lat: home.lat, lng: home.lng, source: 'profile' });
  labels.forEach(function (l) {
    (l.label === 'HOME' ? homes : routine).push({ lat: l.lat, lng: l.lng, source: 'export_' + l.label.toLowerCase() });
  });
  stays.forEach(function (s) {
    if (s.semantic && HOME_TYPES[s.semantic]) homes.push({ lat: s.lat, lng: s.lng, source: 'export_home' });
    else if (s.semantic && WORK_TYPES[s.semantic]) routine.push({ lat: s.lat, lng: s.lng, source: 'export_work' });
  });
  list.forEach(function (c) {
    if (usedInMostWeeks(c.nightWeeks, rules)) homes.push({ lat: c.lat, lng: c.lng, source: 'nights', nights: c.nights });
    else if (usedInMostWeeks(c.weeks, rules)) routine.push({ lat: c.lat, lng: c.lng, source: 'weekly', weeks: c.weeks.size });
  });
  const byNights = list.filter(function (c) { return c.nights > 0; }).sort(function (a, b) { return b.nights - a.nights; });
  const mostNights = byNights.length ? { lat: byNights[0].lat, lng: byNights[0].lng, source: 'most_nights', nights: byNights[0].nights } : null;
  if (!homes.length && mostNights) homes.push(mostNights); // last resort
  // Every candidate apart, to judge how well home was placed (dev page); the cell
  // with the most nights is listed even when another source won, unless the
  // nights rule already put a home there.
  const sameAsNights = mostNights && homes.some(function (a) { return a.source === 'nights' && distanceM(a, mostNights) < 50; });
  const candidates = homeCandidates(mostNights && homes.indexOf(mostNights) < 0 && !sameAsNights ? homes.concat([mostNights]) : homes);
  return { homes: dedupeAnchors(homes), routine: dedupeAnchors(routine), cells: list, homeCandidates: candidates };
}

/** Home candidates per source, the same spot (within 50 m) counted once. */
function homeCandidates(homes) {
  const out = [];
  homes.forEach(function (a) {
    for (let i = 0; i < out.length; i++) {
      if (out[i].source === a.source && distanceM(out[i], a) < 50) { out[i].count += 1; return; }
    }
    const c = { lat: a.lat, lng: a.lng, source: a.source, count: 1 };
    if (a.nights) c.nights = a.nights.size !== undefined ? a.nights.size : a.nights;
    out.push(c);
  });
  return out;
}

function dedupeAnchors(anchors) {
  const out = [];
  anchors.forEach(function (a) {
    for (let i = 0; i < out.length; i++) if (distanceM(out[i], a) < 300) return;
    out.push(a);
  });
  return out;
}

// ---- 4. away episodes ------------------------------------------------------------
function episodes(points, everyday, homes, rules) {
  // One sample per point, plus one at the end of every visit.
  const samples = [];
  points.forEach(function (p, i) {
    const dHome = homes.length ? nearest(p, homes) : Infinity;
    const dEveryday = everyday.length ? nearest(p, everyday) : Infinity;
    const s = { ms: p.ms, i: i, away: dHome >= rules.awayM && dEveryday >= rules.routineClearM, near: dEveryday < rules.trimM, dHome: dHome };
    p._near = s.near;
    p._dHome = dHome;
    samples.push(s);
    if (p.kind === 'visit' && p.end && p.end > p.ms) samples.push({ ms: p.end, i: i, away: s.away, near: s.near, dHome: dHome });
  });
  samples.sort(function (a, b) { return a.ms - b.ms; });

  const found = [];
  let cur = null;
  let backSince = null; // first "near" sample since the last away sample
  samples.forEach(function (s, idx) {
    if (s.away) {
      if (cur && (s.ms - cur.lastMs > rules.maxGapH * HOUR || (backSince !== null && s.ms - backSince >= rules.backSplitH * HOUR))) {
        found.push(cur);
        cur = null;
      }
      if (!cur) cur = { startMs: s.ms, lastMs: s.ms, firstIdx: idx, lastIdx: idx, maxHome: 0 };
      cur.lastMs = s.ms;
      cur.lastIdx = idx;
      if (s.dHome >= cur.maxHome) {
        cur.maxHome = s.dHome;
        cur.farIdx = s.i;
      }
      backSince = null;
    } else if (cur && s.near && backSince === null) {
      backSince = s.ms;
    }
  });
  if (cur) found.push(cur);
  return { samples: samples, found: found };
}

// ---- 5. legs: on foot / by bike / ride / flight ---------------------------------------
// Option C of the drawing discussion: legs on foot and by bike are drawn as routes,
// rides (train, subway, bus, car, ferry) and flights only as a hop from where they
// started to where they ended. The mode of each step between two points is the
// export's activity at the middle of the step, or, without one, a guess from speed.

/** 'walk' | 'cycle' | 'flight' | 'ride' | null (STILL, UNKNOWN_ACTIVITY_TYPE, ...). */
export function modeOfActivity(type) {
  const t = String(type || '').toUpperCase().replace(/[\s-]+/g, '_');
  if (/^(WALKING|ON_FOOT|RUNNING|HIKING)$/.test(t)) return 'walk';
  if (/CYCL|BICYCLE|BIKING/.test(t)) return 'cycle';
  if (/^(FLYING|IN_AIRPLANE|IN_PLANE)$/.test(t)) return 'flight';
  if (/^IN_|VEHICLE|MOTOR|DRIVING|TRAIN|BUS|SUBWAY|TRAM|FERRY|BOAT|CAR|TAXI|SKIING|SAILING|CABLE|GONDOLA/.test(t)) return 'ride';
  return null;
}

/** The activity that covers time t (activities sorted by start), or null. */
function activityAt(activities, t) {
  let lo = 0;
  let hi = activities.length - 1;
  let idx = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (activities[mid].start <= t) { idx = mid; lo = mid + 1; } else hi = mid - 1;
  }
  for (let k = idx; k >= 0 && k > idx - 4; k--) {
    if (activities[k].end >= t && modeOfActivity(activities[k].type)) return activities[k];
  }
  return null;
}

/** Mode of moving from a to b, leaving at `from` (ms). */
function stepMode(a, b, from, activities, rules) {
  const d = distanceM(a, b);
  const act = activityAt(activities, (from + b.ms) / 2);
  if (act) return { mode: modeOfActivity(act.type), source: 'export', type: act.type, d: d };
  if (d < 30) return { mode: 'walk', source: 'still', type: null, d: d };
  if (b.ms - from > rules.gapHours * HOUR) return { mode: 'gap', source: 'speed', type: null, d: d };
  const kmh = d / Math.max(1, (b.ms - from) / 1000) * 3.6;
  return { mode: kmh <= rules.walkMaxKmh ? 'walk' : 'ride', source: 'speed', type: null, d: d };
}

/** Legs [{mode, from, to (point indices), startMs, endMs, lengthM, sources, types, transfers}] of a trip.
 *  mode: walk | cycle | ride | flight | stay (at a stop) | gap (no data for hours).
 *  The moment someone leaves a stop is the stop's end: the departure sample itself is
 *  usually dropped as a repeat of the arrival, so the next point can be much later. */
function buildLegs(points, activities, rules) {
  let legs = [];
  let visit = null; // the last stop
  for (let i = 0; i + 1 < points.length; i++) {
    const a = points[i];
    const b = points[i + 1];
    if (a.kind === 'visit') visit = a;
    let from = a.ms;
    if (visit && visit.end > a.ms && distanceM(visit, a) < rules.stayRadiusM) from = Math.min(visit.end, b.ms);
    const afterStay = a.kind === 'visit' || from - a.ms > 60000;
    const step = stepMode(a, b, from, activities, rules);
    a.mode = step.mode;
    a.modeSource = step.source;
    if (step.type) a.activity = step.type;
    // A stop ends the leg before it, so a lunch between two train rides never
    // looks like a change of trains.
    if (afterStay && (!legs.length || legs[legs.length - 1].mode !== 'stay')) {
      legs.push({ mode: 'stay', from: i, to: i, startMs: a.ms, endMs: from, lengthM: 0, sources: {}, types: {}, transfers: 0 });
    }
    const last = legs[legs.length - 1];
    if (last && last.mode === step.mode && last.to === i) {
      last.to = i + 1;
      last.endMs = b.ms;
      last.lengthM += step.d;
    } else {
      legs.push({ mode: step.mode, from: i, to: i + 1, startMs: from, endMs: b.ms, lengthM: step.d, sources: {}, types: {}, transfers: 0 });
    }
    const leg = legs[legs.length - 1];
    leg.sources[step.source] = true;
    if (step.type) leg.types[step.type] = true;
  }
  if (points.length) {
    const lastP = points[points.length - 1];
    const prevP = points[points.length - 2];
    lastP.mode = prevP ? prevP.mode : 'walk';
    lastP.modeSource = prevP ? prevP.modeSource : 'still';
  }
  // A short walk between two rides (changing trains) joins them into one ride.
  let merged = true;
  while (merged) {
    merged = false;
    for (let k = 1; k + 1 < legs.length; k++) {
      const a = legs[k - 1];
      const w = legs[k];
      const b = legs[k + 1];
      const minutes = (w.endMs - w.startMs) / 60000;
      if (a.mode === 'ride' && w.mode === 'walk' && b.mode === 'ride' &&
          w.lengthM <= rules.transferMaxM && minutes <= rules.transferMaxMinutes) {
        a.to = b.to;
        a.endMs = b.endMs;
        a.lengthM += w.lengthM + b.lengthM;
        a.transfers += 1 + b.transfers;
        Object.assign(a.sources, b.sources);
        Object.assign(a.types, b.types);
        legs.splice(k, 2);
        merged = true;
        break;
      }
    }
  }
  return legs.map(function (l) {
    return { mode: l.mode, from: l.from, to: l.to, startMs: l.startMs, endMs: l.endMs, lengthM: Math.round(l.lengthM), transfers: l.transfers,
      sources: Object.keys(l.sources), types: Object.keys(l.types) };
  });
}

function legTotals(legs) {
  const km = { walk: 0, cycle: 0, ride: 0, flight: 0 };
  const count = { walk: 0, cycle: 0, ride: 0, flight: 0 };
  legs.forEach(function (l) {
    if (km[l.mode] === undefined) return;
    km[l.mode] += l.lengthM / 1000;
    count[l.mode] += 1;
  });
  return { km: km, count: count };
}

// ---- 6. trips ----------------------------------------------------------------------
function buildTrip(ep, samples, points, rules, activities) {
  // The window runs from the last moment near home / an everyday place before the
  // episode to the first one after it (at most maxGapH away), so the outbound and
  // return legs are kept, minus their first and last trimM.
  let from = ep.startMs;
  for (let k = ep.firstIdx - 1; k >= 0; k--) {
    if (ep.startMs - samples[k].ms > rules.maxGapH * HOUR) break;
    from = samples[k].ms;
    if (samples[k].near) break;
  }
  let to = ep.lastMs;
  for (let k = ep.lastIdx + 1; k < samples.length; k++) {
    if (samples[k].ms - ep.lastMs > rules.maxGapH * HOUR) break;
    to = samples[k].ms;
    if (samples[k].near) break;
  }
  const tripPoints = points.filter(function (p) { return p.ms >= from && p.ms <= to && !p._near; });
  if (!tripPoints.length) return null;
  const trimmed = points.filter(function (p) { return p.ms >= from && p.ms <= to && p._near; })
    .map(function (p) { return removedPoint(p, 'near_everyday'); });

  const offset = utcOffsetHours(meanLng(tripPoints.map(function (p) { return p.lng; })));
  const startMs = tripPoints[0].ms;
  const last = tripPoints[tripPoints.length - 1];
  const endMs = Math.max(last.ms, last.kind === 'visit' && last.end ? last.end : last.ms);
  const nights = nightsCovered(ep.startMs, ep.lastMs, offset, rules.nightHour);

  // Destination: where most time was spent while away.
  const byCell = new Map();
  tripPoints.forEach(function (p) {
    if (p.kind !== 'visit' || p._dHome < rules.awayM) return;
    const c = cellOf(p.lat, p.lng, rules.cellDeg * 6);
    const cell = byCell.get(c.key) || { lat: p.lat, lng: p.lng, ms: 0 };
    cell.ms += Math.max(60000, (p.end || p.ms) - p.ms);
    byCell.set(c.key, cell);
  });
  let destination = null;
  byCell.forEach(function (c) { if (!destination || c.ms > destination.ms) destination = c; });
  if (!destination) {
    tripPoints.forEach(function (p) { if (!destination || p._dHome > destination.d) destination = { lat: p.lat, lng: p.lng, d: p._dHome }; });
  }

  const names = {};
  tripPoints.forEach(function (p) {
    if (p.kind === 'visit' && p.place_name && p.place_name !== 'Home' && p.place_name !== 'Work') {
      names[p.place_name] = (names[p.place_name] || 0) + Math.max(60000, (p.end || p.ms) - p.ms);
    }
  });
  const topNames = Object.keys(names).sort(function (a, b) { return names[b] - names[a]; }).slice(0, 3);

  const outPoints = tripPoints.map(function (p) {
    const out = { lat: p.lat, lng: p.lng, t: p.t, kind: p.kind, place_name: p.place_name, ms: p.ms };
    if (p.end) out.end = p.end;
    return out;
  });
  const legs = buildLegs(outPoints, activities, rules);

  return {
    windowStartMs: from,
    windowEndMs: to,
    trimmed: trimmed,
    startMs: startMs,
    endMs: endMs,
    awayStartMs: ep.startMs,
    awayEndMs: ep.lastMs,
    offsetHours: offset,
    startDate: localDateKey(startMs, offset),
    endDate: localDateKey(endMs, offset),
    awayHours: (ep.lastMs - ep.startMs) / HOUR,
    nights: nights.length,
    kind: nights.length ? 'overnight' : 'day_trip',
    farthestKm: ep.maxHome / 1000,
    destination: { lat: destination.lat, lng: destination.lng },
    names: topNames,
    recurring: false,
    points: outPoints,
    legs: legs,
    byMode: legTotals(legs),
    visits: tripPoints.filter(function (p) { return p.kind === 'visit'; }).length,
  };
}

function markRecurring(trips, rules) {
  trips.forEach(function (t) {
    const same = trips.filter(function (o) { return distanceM(o.destination, t.destination) <= rules.recurringM; })
      .map(function (o) { return o.startMs; }).sort(function (a, b) { return a - b; });
    for (let i = 0; i < same.length; i++) {
      const winEnd = same[i] + rules.recurringDays * DAY;
      if (same[i] > t.startMs || winEnd < t.startMs) continue;
      const inWindow = same.filter(function (s) { return s >= same[i] && s <= winEnd; }).length;
      if (inWindow >= rules.recurringMin) {
        t.recurring = true;
        t.recurringCount = same.length;
        return;
      }
    }
  });
}

// ---- 7. routine summary (for the "frequent place" role rule) -----------------------
function routineSummary(stays, trips, rules) {
  const days = new Map();
  stays.forEach(function (s) {
    for (let i = 0; i < trips.length; i++) if (s.start >= trips[i].startMs && s.start <= trips[i].endMs) return;
    const c = cellOf(s.lat, s.lng, rules.cellDeg);
    const cell = days.get(c.key) || { lat: Math.round(c.lat * 1e5) / 1e5, lng: Math.round(c.lng * 1e5) / 1e5, days: new Set() };
    cell.days.add(localDateKey(s.start, utcOffsetHours(s.lng)));
    days.set(c.key, cell);
  });
  const out = [];
  days.forEach(function (c) {
    if (c.days.size >= rules.frequentMinDays) out.push({ lat: c.lat, lng: c.lng, days: c.days.size });
  });
  return out.sort(function (a, b) { return b.days - a.days; });
}

// ---- 8. one day, point by point (dev page: was a trip missed?) ----------------------
// Every point of one local calendar date with what the finder made of it:
//   trip            part of a trip (tripId)
//   trip_trimmed    inside a trip, but within trimM of home / an everyday place
//   dropped         away, but in an outing shorter than minHours without a night
//   spike | flight | jitter   removed as noise
//   everyday_far    beyond awayM from home, but within routineClearM of an everyday place
//   home_area       within trimM of home or an everyday place
//   local           between trimM and awayM from home
//   away            away, yet in no trip or dropped outing (should not happen)

function nearestAnchor(p, anchors) {
  let best = null;
  let bestD = Infinity;
  for (let i = 0; i < anchors.length; i++) {
    const d = distanceM(p, anchors[i]);
    if (d < bestD) { bestD = d; best = anchors[i]; }
  }
  return { d: bestD, anchor: best };
}

function activityCovering(activities, t) {
  let lo = 0;
  let hi = activities.length - 1;
  let idx = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (activities[mid].start <= t) { idx = mid; lo = mid + 1; } else hi = mid - 1;
  }
  for (let k = idx; k >= 0 && k > idx - 4; k--) if (activities[k].end >= t) return activities[k].type;
  return null;
}

/** {date, points, counts, summary} for local date `dateKey` ("2025-10-25"). */
export function explainDay(parsed, result, dateKey) {
  const rules = result.rules;
  // The kind is part of the key: the path sample on arrival often has the time and
  // place of the stop that follows it.
  const keyOf = function (p) { return p.ms + ':' + p.lat + ':' + p.lng + ':' + p.kind; };
  const removed = new Map();
  result.removed.forEach(function (r) { removed.set(keyOf(r), r.reason); });
  const inTrip = new Map();
  const trimmed = new Map();
  result.trips.forEach(function (t) {
    t.points.forEach(function (p) { inTrip.set(keyOf(p), t.id); });
    t.trimmed.forEach(function (p) { trimmed.set(keyOf(p), t.id); });
  });
  const homes = result.anchors.homes;
  const everyday = homes.concat(result.anchors.routine);
  const activities = (parsed.activities || []).slice().sort(function (a, b) { return a.start - b.start; });
  const midnight = Date.parse(dateKey + 'T00:00:00Z');

  const points = [];
  const counts = {};
  const summary = { trips: [], dropped: [], maxHomeKm: 0, farthest: null, beyondFirstMs: null, beyondLastMs: null,
    everydayFar: null };
  parsed.points.forEach(function (p) {
    const off = utcOffsetHours(p.lng);
    const dayStart = midnight - off * HOUR;
    const end = p.end && p.end > p.ms ? p.end : p.ms;
    if (end < dayStart || p.ms >= dayStart + DAY) return;

    const key = keyOf(p);
    const home = nearestAnchor(p, homes);
    const near = nearestAnchor(p, everyday);
    let status;
    let tripId = null;
    let droppedIdx = null;
    if (removed.has(key)) status = removed.get(key);
    else if (inTrip.has(key)) { status = 'trip'; tripId = inTrip.get(key); }
    else if (trimmed.has(key)) { status = 'trip_trimmed'; tripId = trimmed.get(key); }
    else if (home.d >= rules.awayM && near.d >= rules.routineClearM) {
      status = 'away';
      result.dropped.forEach(function (d, i) { if (p.ms >= d.startMs && p.ms <= d.endMs) droppedIdx = i; });
      if (droppedIdx !== null) status = 'dropped';
    } else if (home.d >= rules.awayM) status = 'everyday_far';
    else if (near.d < rules.trimM) status = 'home_area';
    else status = 'local';

    counts[status] = (counts[status] || 0) + 1;
    if (tripId && summary.trips.indexOf(tripId) < 0) summary.trips.push(tripId);
    if (droppedIdx !== null && summary.dropped.indexOf(droppedIdx) < 0) summary.dropped.push(droppedIdx);
    if (status !== 'spike' && status !== 'flight' && isFinite(home.d)) {
      if (home.d / 1000 > summary.maxHomeKm) {
        summary.maxHomeKm = home.d / 1000;
        summary.farthest = { lat: p.lat, lng: p.lng, ms: p.ms };
      }
      if (home.d >= rules.awayM) {
        if (summary.beyondFirstMs === null) summary.beyondFirstMs = p.ms;
        summary.beyondLastMs = Math.max(summary.beyondLastMs || 0, end);
      }
    }
    if (status === 'everyday_far' && !summary.everydayFar) {
      summary.everydayFar = { lat: near.anchor.lat, lng: near.anchor.lng, source: near.anchor.source, km: near.d / 1000 };
    }
    const out = {
      lat: p.lat, lng: p.lng, ms: p.ms, kind: p.kind, place_name: p.place_name || null, offsetHours: off,
      status: status, tripId: tripId, droppedIdx: droppedIdx,
      homeKm: isFinite(home.d) ? home.d / 1000 : null,
      everydayKm: isFinite(near.d) ? near.d / 1000 : null,
      everydaySource: near.anchor ? near.anchor.source : null,
      activity: p.kind === 'visit' ? null : activityCovering(activities, p.ms),
    };
    if (p.end) out.end = p.end;
    points.push(out);
  });
  // Same moment: the arrival sample before the stop it arrives at.
  points.sort(function (a, b) { return a.ms - b.ms || (a.kind === 'visit') - (b.kind === 'visit'); });
  return { date: dateKey, points: points, counts: counts, summary: summary };
}

/** See the header. */
export function findTrips(parsed, options) {
  const opts = options || {};
  const rules = Object.assign({}, TRIP_RULES, opts.rules || {});
  const cleaned = clean(parsed.points, parsed.activities || [], rules);
  const points = cleaned.points;
  const stays = findStays(points, rules);
  const anchors = findAnchors(stays, parsed.labels || [], opts.home || null, rules);
  const everyday = anchors.homes.concat(anchors.routine);
  const ep = episodes(points, everyday, anchors.homes, rules);

  const trips = [];
  const dropped = [];
  ep.found.forEach(function (e) {
    const hours = (e.lastMs - e.startMs) / HOUR;
    const offset = utcOffsetHours(points[ep.samples[e.firstIdx].i].lng);
    const overnight = nightsCovered(e.startMs, e.lastMs, offset, rules.nightHour).length > 0;
    if (hours < rules.minHours && !overnight) {
      const far = points[e.farIdx];
      dropped.push({ startMs: e.startMs, endMs: e.lastMs, hours: hours, farthestKm: e.maxHome / 1000, reason: 'too_short',
        offsetHours: offset, farthest: { lat: far.lat, lng: far.lng } });
      return;
    }
    const trip = buildTrip(e, ep.samples, points, rules, parsed.activities || []);
    if (trip) trips.push(trip);
  });
  markRecurring(trips, rules);
  trips.forEach(function (t, i) { t.id = 'trip_' + (i + 1); });
  points.forEach(function (p) { delete p._near; delete p._dHome; });

  return {
    trips: trips,
    anchors: {
      homes: anchors.homes.map(function (a) { return { lat: a.lat, lng: a.lng, source: a.source }; }),
      routine: anchors.routine.map(function (a) { return { lat: a.lat, lng: a.lng, source: a.source }; }),
      homeCandidates: anchors.homeCandidates,
    },
    routineCells: routineSummary(stays, trips, rules),
    dropped: dropped,
    removed: cleaned.removed,
    stats: {
      points: parsed.points.length,
      kept: points.length,
      flightPoints: cleaned.flightPoints,
      spikes: cleaned.spikes.length,
      jitter: cleaned.jitter,
      stays: stays.length,
    },
    rules: rules,
  };
}
