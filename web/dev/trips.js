// dev/trips.js — trip-finder developer page (docs/design/trip-import.md). Runs the
// footprints trip worker on a local file and shows what it found. Nothing is sent
// anywhere. Optional: also pick sample_year_expected_trips.json to compare.

import { h, clear } from '/js/core/dom.js';
import { indexRawRecords, recordsBetween } from '/dev/raw-records.js';

const COLORS = ['#d97706', '#0d9488', '#7c3aed', '#dc2626', '#2563eb', '#16a34a', '#db2777', '#0891b2'];
const BREAK_GAP_MS = 6 * 3600 * 1000; // same line breaks as footprints/trails.js
const BREAK_GAP_M = 5000;

const filesInput = document.getElementById('files');
const homeInput = document.getElementById('home');
const runBtn = document.getElementById('run');
const statusEl = document.getElementById('status');
const summaryEl = document.getElementById('summary');
const tripsEl = document.getElementById('trips');
const compareEl = document.getElementById('compare');
const droppedEl = document.getElementById('dropped');

const map = L.map('map', { zoomControl: true }).setView([35.68, 139.7], 6);
// Same basemap as the app (core/map.js).
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}', {
  maxNativeZoom: 16,
  maxZoom: 19,
  attribution: 'Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors',
}).addTo(map);
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}', {
  maxNativeZoom: 16,
  maxZoom: 19,
}).addTo(map);
const anchorLayer = L.layerGroup().addTo(map);
const tripLayer = L.featureGroup().addTo(map);
// Thousands of dots stay smooth on canvas. Own pane above the trip lines: Leaflet's
// CSS stacks SVG over canvas within one pane, so the lines would swallow hovers.
map.createPane('trip-points');
map.getPane('trip-points').style.zIndex = 450;
const pointRenderer = L.canvas({ padding: 0.5, pane: 'trip-points' });
const pointLayer = L.layerGroup().addTo(map);
const showPointsInput = document.getElementById('show-points');
const showRemovedInput = document.getElementById('show-removed');
const legendEl = document.getElementById('legend');
const routeStyleInput = document.getElementById('route-style');
const dayInput = document.getElementById('day');
const dayPrevBtn = document.getElementById('day-prev');
const dayNextBtn = document.getElementById('day-next');
const dayShowBtn = document.getElementById('day-show');
const dayView = document.getElementById('day-view');
const dayLayer = L.layerGroup().addTo(map);
const REMOVED_STYLE = {
  near_everyday: { color: '#7c3aed', label: 'Left out: within 5 km of home or an everyday place' },
  spike: { color: '#dc2626', fill: '#dc2626', label: 'Left out: GPS spike' },
  flight: { color: '#2563eb', label: 'Left out: in flight' },
  jitter: { color: '#94a3b8', label: 'Left out: jitter / repeat of the previous point' },
};

let worker = null;
let runSeq = 0;
let timeline = null;
let expected = null;
let lastResult = null;
let selected = null;
let daySeq = 0;
let shownDay = null; // date key of the day in the day panel
let dayColour = 'time'; // day map: 'time' (scatter by hour) or 'verdict'
let dayTab = 'raw'; // day list: 'raw' (the file's own records, as written) or 'timeline' (parsed points)
let rawIndex = null; // {file, promise} of indexRawRecords() for the current file
let rawSeq = 0;

function setStatus(text, isError) {
  statusEl.textContent = text;
  statusEl.classList.toggle('is-error', !!isError);
}

function readHome() {
  const m = /^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$/.exec(homeInput.value || '');
  return m ? { lat: parseFloat(m[1]), lng: parseFloat(m[2]) } : null;
}

// Files can be picked together or one at a time: a pick that holds only the
// answer file keeps the timeline chosen before.
filesInput.addEventListener('change', async function () {
  const files = Array.prototype.slice.call(filesInput.files || []);
  for (let i = 0; i < files.length; i++) {
    const f = files[i];
    if (/expected/i.test(f.name) && f.size < 1000000) {
      try {
        const data = JSON.parse(await f.text());
        if (data && Array.isArray(data.trips)) {
          expected = data;
          if (!homeInput.value && data.home) homeInput.value = data.home.lat + ', ' + data.home.lng;
          continue;
        }
      } catch (e) { /* not the answer file: treat it as a timeline */ }
    }
    timeline = f;
  }
  runBtn.disabled = !timeline;
  setStatus(timeline ? 'Ready: ' + timeline.name + ' (' + (timeline.size / 1e6).toFixed(1) + ' MB)' +
    (expected ? ' + expected trips' : '') : 'Pick a timeline file.');
  if (timeline) run();
});

runBtn.addEventListener('click', run);
showPointsInput.addEventListener('change', drawPoints);
showRemovedInput.addEventListener('change', drawPoints);
routeStyleInput.addEventListener('change', function () {
  if (!lastResult) return;
  const keep = selected;
  drawAll(lastResult.result);
  if (keep) select(keep);
});

function run() {
  if (!timeline) return;
  const seq = ++runSeq;
  if (worker) worker.terminate();
  worker = new Worker('/js/features/footprints/trip-worker.js', { type: 'module' });
  const started = performance.now();
  runBtn.disabled = true;
  setDayControls(false);
  setStatus('Reading ' + timeline.name + '…');
  worker.onmessage = function (event) {
    const msg = event.data;
    if (typeof msg.id === 'string') { onDayMessage(msg); return; }
    if (msg.id !== seq) return;
    if (msg.type === 'progress') {
      setStatus({ reading: 'Reading the file…', parsing: 'Parsing…', finding: 'Looking for trips…' }[msg.step] || msg.step);
      return;
    }
    runBtn.disabled = false;
    if (msg.type === 'error') {
      setStatus('Error (' + msg.code + '): ' + msg.message, true);
      return;
    }
    const ms = Math.round(performance.now() - started);
    setStatus('Done in ' + ms + ' ms on this device: ' + msg.result.trips.length + ' trips found.');
    lastResult = msg;
    render(msg);
    setDayControls(true);
    if (shownDay) showDay(shownDay);
  };
  worker.onerror = function (e) {
    runBtn.disabled = false;
    setStatus('Worker failed: ' + (e.message || 'unknown error'), true);
  };
  worker.postMessage({ id: seq, file: timeline, home: readHome() });
}

// ---- rendering -------------------------------------------------------------------
function fmtHours(hours) {
  return hours >= 48 ? (hours / 24).toFixed(1) + ' days' : hours.toFixed(1) + ' h';
}

function fmtDates(trip) {
  return trip.startDate === trip.endDate ? trip.startDate : trip.startDate + ' → ' + trip.endDate;
}

function colorOf(i) {
  return COLORS[i % COLORS.length];
}

// ---- local time at the place (UTC + offsetHours, the app-wide rule) --------------
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

function localParts(ms, offsetHours) {
  const d = new Date(ms + offsetHours * 3600000);
  const iso = d.toISOString();
  return { date: iso.slice(0, 10), time: iso.slice(11, 16), weekday: WEEKDAYS[d.getUTCDay()] };
}

function fmtLocal(ms, offsetHours) {
  const p = localParts(ms, offsetHours);
  return p.date + ' ' + p.time;
}

function fmtOffset(offsetHours) {
  return 'UTC' + (offsetHours >= 0 ? '+' : '') + offsetHours;
}

function fmtDuration(ms) {
  const min = Math.round(ms / 60000);
  if (min < 60) return min + ' min';
  const hours = min / 60;
  return hours < 48 ? hours.toFixed(1) + ' h' : (hours / 24).toFixed(1) + ' days';
}

function homeKm(p) {
  const homes = lastResult ? lastResult.result.anchors.homes : [];
  let best = Infinity;
  homes.forEach(function (a) { best = Math.min(best, map.distance([a.lat, a.lng], [p.lat, p.lng])); });
  return isFinite(best) ? Math.round(best / 1000) + ' km from home' : '';
}

function coords(p) {
  return p.lat.toFixed(4) + ', ' + p.lng.toFixed(4);
}

function focusPoint(p, label) {
  map.setView([p.lat, p.lng], 15);
  L.popup({ autoPan: true }).setLatLng([p.lat, p.lng]).setContent(textNode(label)).openOn(map);
}

function textNode(text) {
  const el = document.createElement('div');
  el.textContent = text;
  return el;
}

const GAP_MS = 3 * 3600000; // a hole in the data this long is listed

/** Day-by-day stops and data gaps of a trip, in local time at the place. */
function tripDetails(trip) {
  const off = trip.offsetHours;
  const why = trip.nights ? 'spent ' + trip.nights + (trip.nights === 1 ? ' night' : ' nights') + ' away'
    : 'more than ' + lastResult.result.rules.minHours + ' h away';
  const facts = h('dl', { class: 'dev-kv' },
    h('dt', null, 'Local time'), h('dd', null, fmtLocal(trip.startMs, off) + ' → ' + fmtLocal(trip.endMs, off) + ' (' + fmtOffset(off) + ')'),
    h('dt', null, 'Beyond ' + Math.round(lastResult.result.rules.awayM / 1000) + ' km'),
    h('dd', null, fmtLocal(trip.awayStartMs, off) + ' → ' + fmtLocal(trip.awayEndMs, off) + ' (' + fmtHours(trip.awayHours) + ')'),
    h('dt', null, 'Counted because'), h('dd', null, why),
    h('dt', null, 'Farthest'), h('dd', null, Math.round(trip.farthestKm) + ' km from home'),
    h('dt', null, 'Getting around'), h('dd', null, modeSummary(trip).map(function (el) { return el.textContent; }).join(' · ') || '—'),
    h('dt', null, 'Destination'), h('dd', null, coords(trip.destination) + (trip.recurring ? ' (visited on ' + trip.recurringCount + ' trips)' : '')));

  const days = [];
  let day = null;
  trip.points.forEach(function (p, idx) {
    const lp = localParts(p.ms, off);
    if (!day || day.date !== lp.date) {
      day = { date: lp.date, weekday: lp.weekday, first: p.ms, last: p.ms, points: 0, rows: [] };
      days.push(day);
    }
    day.points += 1;
    const endsToday = p.end && localParts(p.end, off).date === lp.date;
    day.last = Math.max(day.last, endsToday ? p.end : p.ms); // an overnight stay counts until it starts
    if (p.kind === 'visit') {
      const name = p.place_name || 'Stop';
      const span = p.end && p.end > p.ms ? lp.time + '–' + localParts(p.end, off).time : lp.time;
      const label = name + ' · ' + coords(p);
      const row = h('tr', { class: 'dev-stop', title: 'Show on the map' },
        h('td', null, span),
        h('td', null, p.end && p.end > p.ms ? fmtDuration(p.end - p.ms) : ''),
        h('td', null, name, h('div', { class: 'dev-note' }, coords(p) + ' · ' + homeKm(p))));
      row.addEventListener('click', function (e) { e.stopPropagation(); focusPoint(p, label + ' · ' + fmtLocal(p.ms, off)); });
      day.rows.push(row);
    }
    const next = trip.points[idx + 1];
    const until = p.end || p.ms;
    if (next && next.ms - until >= GAP_MS) {
      day.rows.push(h('tr', { class: 'dev-gap' }, h('td', null, localParts(until, off).time + ' →'),
        h('td', null, fmtDuration(next.ms - until)),
        h('td', null, 'No data until ' + fmtLocal(next.ms, off))));
    }
  });

  return h('div', { class: 'dev-details' }, facts, days.map(function (d) {
    const every = h('span', { class: 'dev-link', role: 'button', tabindex: '0', title: 'Every point of this day, kept or not' }, 'all points');
    every.addEventListener('click', function () { showDay(d.date); });
    return h('section', { class: 'dev-day' },
      h('h3', null, d.weekday + ' ' + d.date,
        h('span', { class: 'dev-note' }, ' · ' + localParts(d.first, off).time + '–' + localParts(d.last, off).time + ', ' + d.points + ' points · '), every),
      d.rows.length ? h('table', { class: 'dev-table' }, h('tbody', null, d.rows))
        : h('p', { class: 'dev-note' }, 'Only on the move this day (no stops recorded).'));
  }));
}

/** All trips as tab-separated text, for a spreadsheet. */
function tripsAsTsv(r) {
  const head = ['start (local)', 'end (local)', 'utc offset', 'kind', 'nights', 'hours beyond ' + Math.round(r.rules.awayM / 1000) + ' km',
    'farthest km', 'stops', 'recurring', 'destination', 'place names'];
  const rows = r.trips.map(function (t) {
    return [fmtLocal(t.startMs, t.offsetHours), fmtLocal(t.endMs, t.offsetHours), fmtOffset(t.offsetHours), t.kind, t.nights,
      t.awayHours.toFixed(1), Math.round(t.farthestKm), t.visits, t.recurring ? 'yes (' + t.recurringCount + ')' : 'no',
      coords(t.destination), t.names.join(' / ')].join('\t');
  });
  return [head.join('\t')].concat(rows).join('\n');
}

function render(msg) {
  const r = msg.result;
  clear(summaryEl);
  summaryEl.appendChild(h('h2', null, 'File'));
  summaryEl.appendChild(h('dl', { class: 'dev-kv' },
    h('dt', null, 'Format'), h('dd', null, msg.format),
    h('dt', null, 'Points'), h('dd', null, msg.stats.points + ' (' + msg.stats.visits + ' visits, ' + msg.stats.skipped + ' skipped)'),
    h('dt', null, 'Noise removed'), h('dd', null, r.stats.spikes + ' GPS spikes, ' + r.stats.flightPoints + ' in-flight points, ' + r.stats.jitter + ' repeated or jittery points'),
    h('dt', null, 'Home'), h('dd', null, r.anchors.homes.map(function (a) { return coords(a) + ' (' + homeSourceName(a.source) + ')'; }).join('; ') || 'not found'),
    h('dt', null, 'Everyday places'), h('dd', null, String(r.anchors.routine.length)),
    h('dt', null, 'Routine summary'), h('dd', null, r.routineCells.length + ' cells (~1.5 km) kept for the local role, never shown')
  ));
  summaryEl.appendChild(homeSection(r));

  clear(tripsEl);
  const copyBtn = h('button', { type: 'button', class: 'dev-small' }, 'Copy as table');
  copyBtn.addEventListener('click', function () {
    const text = tripsAsTsv(r);
    const done = function () { copyBtn.textContent = 'Copied ✓'; setTimeout(function () { copyBtn.textContent = 'Copy as table'; }, 1500); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () { showText(text); });
    } else {
      showText(text);
    }
  });
  tripsEl.appendChild(h('h2', { class: 'dev-h2-row' }, r.trips.length + ' trips', copyBtn));
  r.trips.slice().reverse().forEach(function (trip) {
    const i = r.trips.indexOf(trip);
    const badges = [h('span', { class: 'dev-badge' + (trip.kind === 'day_trip' ? ' is-day' : '') },
      trip.kind === 'day_trip' ? 'day trip' : trip.nights + (trip.nights === 1 ? ' night' : ' nights'))];
    if (trip.recurring) badges.push(h('span', { class: 'dev-badge is-recurring' }, 'recurring ×' + trip.recurringCount));
    const box = h('input', { type: 'checkbox', 'aria-label': 'Import this trip' });
    box.checked = !trip.recurring;
    box.addEventListener('click', function (e) { e.stopPropagation(); });
    const li = h('li', { class: 'dev-trip', 'data-id': trip.id },
      box,
      h('span', { class: 'dev-swatch', style: 'background:' + colorOf(i) }),
      h('div', { class: 'dev-trip-body' },
        h('div', { class: 'dev-trip-dates' }, fmtDates(trip)),
        h('div', { class: 'dev-trip-meta' }, fmtHours(trip.awayHours) + ' away · up to ' + Math.round(trip.farthestKm) + ' km from home · ' +
          trip.points.length + ' points, ' + trip.visits + ' stops'),
        trip.names.length ? h('div', { class: 'dev-trip-names' }, trip.names.join(' · ')) : null,
        h('div', { class: 'dev-modes' }, modeSummary(trip)),
        h('div', { class: 'dev-badges' }, badges)));
    const more = h('button', { type: 'button', class: 'dev-small', 'aria-expanded': 'false' }, 'Details');
    let details = null;
    more.addEventListener('click', function (e) {
      e.stopPropagation();
      if (details) {
        details.remove();
        details = null;
      } else {
        details = tripDetails(trip);
        details.addEventListener('click', function (ev) { ev.stopPropagation(); });
        li.querySelector('.dev-trip-body').appendChild(details);
      }
      more.setAttribute('aria-expanded', details ? 'true' : 'false');
      more.textContent = details ? 'Hide' : 'Details';
    });
    li.querySelector('.dev-badges').appendChild(more);
    li.addEventListener('click', function () { select(trip.id); });
    tripsEl.appendChild(li);
  });

  renderCompare(r);
  renderDropped(r);
  drawAll(r);
}

function renderCompare(r) {
  clear(compareEl);
  if (!expected) return;
  const used = {};
  const rows = expected.trips.map(function (exp) {
    const hit = r.trips.filter(function (t) { return t.startDate <= exp.end && t.endDate >= exp.start; });
    hit.forEach(function (t) { used[t.id] = true; });
    const t = hit[0];
    const datesOk = t && t.startDate === exp.start && t.endDate === exp.end;
    const kindOk = t && t.kind === exp.kind;
    const recOk = t && !!t.recurring === !!exp.recurring;
    const ok = hit.length === 1 && datesOk && kindOk && recOk;
    const problems = [];
    if (!t) problems.push('not found');
    else {
      if (hit.length > 1) problems.push('split into ' + hit.length);
      if (!datesOk) problems.push('dates ' + fmtDates(t));
      if (!kindOk) problems.push('kind ' + t.kind);
      if (!recOk) problems.push(t.recurring ? 'marked recurring' : 'not marked recurring');
    }
    return h('tr', null,
      h('td', { class: ok ? 'dev-ok' : 'dev-bad' }, ok ? '✓' : '✗'),
      dayCell(exp.start, exp.start === exp.end ? exp.start : exp.start + ' → ' + exp.end),
      h('td', null, exp.label, problems.length ? h('div', { class: 'dev-note' }, problems.join('; ')) : null));
  });
  const extra = r.trips.filter(function (t) { return !used[t.id]; });
  extra.forEach(function (t) {
    rows.push(h('tr', null, h('td', { class: 'dev-bad' }, '+'), dayCell(t.startDate, fmtDates(t)),
      h('td', null, 'Unexpected trip', h('div', { class: 'dev-note' }, fmtHours(t.awayHours) + ', ' + Math.round(t.farthestKm) + ' km'))));
  });
  const passed = rows.filter(function (row) { return row.firstChild.textContent === '✓'; }).length;
  compareEl.appendChild(h('h2', null, 'Expected: ' + passed + ' / ' + expected.trips.length + ' match' +
    (extra.length ? ', ' + extra.length + ' unexpected' : '')));
  compareEl.appendChild(h('table', { class: 'dev-table' }, h('tbody', null, rows)));
}

function showText(text) {
  const area = h('textarea', { class: 'dev-copy', rows: 8, readonly: 'readonly' });
  area.value = text;
  tripsEl.insertBefore(area, tripsEl.children[1] || null);
  area.select();
}

function renderDropped(r) {
  clear(droppedEl);
  if (!r.dropped.length) return;
  droppedEl.appendChild(h('h2', null, r.dropped.length + ' short outings dropped (beyond ' + Math.round(r.rules.awayM / 1000) +
    ' km for under ' + r.rules.minHours + ' h, no night)'));
  droppedEl.appendChild(h('p', { class: 'dev-note' }, 'Local time at the place. Click a row to see every point of that day.'));
  droppedEl.appendChild(h('table', { class: 'dev-table' }, h('tbody', null, r.dropped.map(function (d) {
    const row = h('tr', { class: 'dev-stop', title: 'Show on the map' },
      h('td', null, fmtLocal(d.startMs, d.offsetHours) + '–' + localParts(d.endMs, d.offsetHours).time),
      h('td', null, fmtDuration(d.endMs - d.startMs)),
      h('td', null, Math.round(d.farthestKm) + ' km', h('div', { class: 'dev-note' }, coords(d.farthest))));
    row.addEventListener('click', function () { showDay(localParts(d.startMs, d.offsetHours).date); });
    return row;
  }))));
}

function lineSegments(points) {
  const segs = [];
  let cur = [];
  points.forEach(function (p, i) {
    const prev = points[i - 1];
    if (prev && (p.ms - prev.ms > BREAK_GAP_MS || map.distance([prev.lat, prev.lng], [p.lat, p.lng]) > BREAK_GAP_M)) {
      if (cur.length > 1) segs.push(cur);
      cur = [];
    }
    cur.push([p.lat, p.lng]);
  });
  if (cur.length > 1) segs.push(cur);
  return segs;
}

function drawAll(r) {
  anchorLayer.clearLayers();
  tripLayer.clearLayers();
  selected = null;
  r.anchors.homes.forEach(function (a) {
    L.circle([a.lat, a.lng], { radius: r.rules.awayM, color: '#16a34a', weight: 1, fill: false, dashArray: '4 6', interactive: false }).addTo(anchorLayer);
    L.circle([a.lat, a.lng], { radius: r.rules.trimM, color: '#16a34a', weight: 1, fillOpacity: 0.04, interactive: false }).addTo(anchorLayer);
  });
  drawHomeMarkers(r);
  r.anchors.routine.forEach(function (a) {
    L.circle([a.lat, a.lng], { radius: r.rules.routineClearM, color: '#64748b', weight: 1, fillOpacity: 0.05, interactive: false }).addTo(anchorLayer);
    L.circleMarker([a.lat, a.lng], { radius: 4, color: '#64748b', fillOpacity: 0.9 }).bindTooltip('Everyday place (' + a.source + ')').addTo(anchorLayer);
  });
  r.trips.forEach(function (trip, i) {
    drawTripShape(trip, i, { weight: 3, opacity: 0.85 });
  });
  const bounds = tripLayer.getBounds();
  if (bounds.isValid()) map.fitBounds(bounds.pad(0.1), { animate: false });
}

function select(id) {
  if (!lastResult) return;
  const r = lastResult.result;
  selected = selected === id ? null : id;
  dayLayer.clearLayers();
  Array.prototype.forEach.call(tripsEl.querySelectorAll('.dev-trip'), function (li) {
    li.classList.toggle('is-selected', li.getAttribute('data-id') === selected);
  });
  tripLayer.clearLayers();
  r.trips.forEach(function (trip, i) {
    const on = !selected || trip.id === selected;
    drawTripShape(trip, i, { weight: on ? 4 : 2, opacity: on ? 0.9 : 0.2 });
    if (trip.id === selected) {
      trip.points.forEach(function (p) {
        if (p.kind !== 'visit') return;
        const label = (p.place_name || 'Stop') + ' · ' + p.t.slice(0, 16).replace('T', ' ') + 'Z';
        // A string tooltip is inserted as HTML, and place_name comes from the user's file.
        L.circleMarker([p.lat, p.lng], { radius: 4, color: colorOf(i), fillOpacity: 1 }).bindTooltip(textNode(label)).addTo(tripLayer);
      });
    }
  });
  const pick = selected ? r.trips.filter(function (t) { return t.id === selected; })[0] : null;
  drawPoints();
  const pts = pick ? pick.points.map(function (p) { return [p.lat, p.lng]; }) : null;
  // No animation: a fit that starts while another zoom is still animating gets lost.
  if (pts && pts.length) map.fitBounds(L.latLngBounds(pts).pad(0.15), { animate: false });
  else if (tripLayer.getBounds().isValid()) map.fitBounds(tripLayer.getBounds().pad(0.1), { animate: false });
}

// ---- every point of the selected trip ------------------------------------------------
function fmtSeconds(ms, offsetHours) {
  return new Date(ms + offsetHours * 3600000).toISOString().slice(0, 19).replace('T', ' ');
}

function fmtMeters(m) {
  return m < 1000 ? Math.round(m) + ' m' : (m / 1000).toFixed(m < 10000 ? 2 : 1) + ' km';
}

/** Hover text of one kept point: order, local time, and the step from the previous point. */
function pointLabel(trip, idx) {
  const p = trip.points[idx];
  const off = trip.offsetHours;
  const lines = ['#' + (idx + 1) + ' of ' + trip.points.length + ' · ' + (p.kind === 'visit' ? (p.place_name || 'Stop') : 'GPS point'),
    fmtSeconds(p.ms, off) + ' (' + fmtOffset(off) + ')' + (p.kind === 'visit' && p.end > p.ms ? ', stayed ' + fmtDuration(p.end - p.ms) : '')];
  const prev = trip.points[idx - 1];
  if (prev) {
    const from = prev.kind === 'visit' && prev.end ? Math.max(prev.ms, Math.min(prev.end, p.ms)) : prev.ms;
    const d = map.distance([prev.lat, prev.lng], [p.lat, p.lng]);
    const dt = p.ms - from;
    lines.push('from previous: ' + fmtMeters(d) + ' in ' + (dt < 60000 ? Math.round(dt / 1000) + ' s' : fmtDuration(dt)) +
      (dt > 0 ? ' (' + (d / (dt / 1000) * 3.6).toFixed(d / (dt / 1000) * 3.6 < 10 ? 1 : 0) + ' km/h)' : ''));
  }
  const step = idx > 0 ? trip.points[idx - 1] : null;
  if (step && step.mode) {
    lines.push('getting here: ' + (MODE_NAMES[step.mode] || step.mode) + ' · ' +
      (step.modeSource === 'export' ? 'Google: ' + step.activity : step.modeSource === 'still' ? 'not moving' : 'guessed from speed'));
  }
  lines.push(coords(p) + (p.kind === 'visit' ? '' : ' · ' + homeKm(p)));
  return lines;
}

function labelNode(lines) {
  const el = document.createElement('div');
  lines.forEach(function (line, i) {
    const row = document.createElement('div');
    row.textContent = line;
    if (i === 0) row.style.fontWeight = '600';
    el.appendChild(row);
  });
  return el;
}

function drawPoints() {
  pointLayer.clearLayers();
  const on = showPointsInput.checked;
  legendEl.hidden = !on;
  legendEl.classList.toggle('no-removed', !showRemovedInput.checked);
  if (!on || !lastResult || !selected) return;
  const r = lastResult.result;
  const i = r.trips.map(function (t) { return t.id; }).indexOf(selected);
  const trip = r.trips[i];
  const color = colorOf(i);

  if (showRemovedInput.checked) {
    const left = trip.trimmed.concat(r.removed.filter(function (p) {
      return p.ms >= trip.windowStartMs && p.ms <= trip.windowEndMs;
    }));
    left.forEach(function (p) {
      const style = REMOVED_STYLE[p.reason] || REMOVED_STYLE.jitter;
      L.circleMarker([p.lat, p.lng], {
        renderer: pointRenderer, radius: 3.5, weight: 1.5, color: style.color,
        fillColor: style.fill || '#ffffff', fillOpacity: style.fill ? 0.9 : 0.6,
      }).bindTooltip(labelNode([style.label, fmtSeconds(p.ms, trip.offsetHours) + ' (' + fmtOffset(trip.offsetHours) + ')', coords(p)]))
        .addTo(pointLayer);
    });
  }

  // Jumps the app does not draw (same rule as footprints/trails.js), dashed here.
  trip.points.forEach(function (p, idx) {
    const prev = trip.points[idx - 1];
    if (prev && (p.ms - prev.ms > BREAK_GAP_MS || map.distance([prev.lat, prev.lng], [p.lat, p.lng]) > BREAK_GAP_M)) {
      L.polyline([[prev.lat, prev.lng], [p.lat, p.lng]], { renderer: pointRenderer, color: '#64748b', weight: 1.5, dashArray: '4 6', interactive: false })
        .addTo(pointLayer);
    }
  });
  trip.points.forEach(function (p, idx) {
    const visit = p.kind === 'visit';
    L.circleMarker([p.lat, p.lng], {
      renderer: pointRenderer, radius: visit ? 6 : 3, weight: visit ? 2 : 1.5, color: color,
      fillColor: visit ? color : '#ffffff', fillOpacity: 1,
    }).bindTooltip(labelNode(pointLabel(trip, idx)))
      .bindPopup(labelNode(pointLabel(trip, idx)))
      .addTo(pointLayer);
  });
}

// ---- option C: routes on foot / by bike, rides as arcs ------------------------------
const MODE_NAMES = { walk: 'on foot', cycle: 'by bike', ride: 'ride', flight: 'flight', gap: 'no data' };

function modeSummary(trip) {
  const b = trip.byMode;
  if (!b) return [];
  const parts = [];
  if (b.km.walk >= 0.05) parts.push('on foot ' + b.km.walk.toFixed(1) + ' km');
  if (b.km.cycle >= 0.05) parts.push('by bike ' + b.km.cycle.toFixed(1) + ' km');
  if (b.count.ride) parts.push(b.count.ride + (b.count.ride === 1 ? ' ride' : ' rides') + ' (' + Math.round(b.km.ride) + ' km)');
  if (b.count.flight) parts.push(b.count.flight + (b.count.flight === 1 ? ' flight' : ' flights'));
  return parts.map(function (t) { return h('span', null, t); });
}

/** Points of a curved arc from a to b (a quadratic Bézier, bulging to the left). */
function arcPoints(a, b) {
  const k = Math.cos((a.lat + b.lat) / 2 * Math.PI / 180);
  const ax = a.lng * k;
  const bx = b.lng * k;
  const mx = (ax + bx) / 2;
  const my = (a.lat + b.lat) / 2;
  const dx = bx - ax;
  const dy = b.lat - a.lat;
  const cx = mx - dy * 0.2;
  const cy = my + dx * 0.2;
  const out = [];
  for (let s = 0; s <= 24; s++) {
    const t = s / 24;
    const x = (1 - t) * (1 - t) * ax + 2 * (1 - t) * t * cx + t * t * bx;
    const y = (1 - t) * (1 - t) * a.lat + 2 * (1 - t) * t * cy + t * t * b.lat;
    out.push([y, x / k]);
  }
  return out;
}

function hopLabel(trip, leg) {
  const a = trip.points[leg.from];
  const b = trip.points[leg.to];
  const off = trip.offsetHours;
  const what = leg.mode === 'flight' ? 'Flight' : 'Ride' + (leg.types.length ? ' (' + leg.types.join(', ') + ')' : ' (guessed from speed)');
  return [what, fmtLocal(leg.startMs, off) + ' → ' + localParts(leg.endMs, off).time + ' · ' + fmtDuration(leg.endMs - leg.startMs),
    fmtMeters(map.distance([a.lat, a.lng], [b.lat, b.lng])) + ' as the crow flies' + (leg.transfers ? ' · ' + leg.transfers + (leg.transfers === 1 ? ' change' : ' changes') : '')];
}

/** One trip on tripLayer, in the chosen route style. */
function drawTripShape(trip, i, style) {
  const color = colorOf(i);
  const pick = function () { select(trip.id); };
  if (routeStyleInput.value === 'all' || !trip.legs) {
    lineSegments(trip.points).forEach(function (seg) {
      L.polyline(seg, { color: color, weight: style.weight, opacity: style.opacity }).on('click', pick).addTo(tripLayer);
    });
    return;
  }
  trip.legs.forEach(function (leg) {
    const pts = trip.points.slice(leg.from, leg.to + 1);
    if (leg.mode === 'walk' || leg.mode === 'cycle') {
      lineSegments(pts).forEach(function (seg) {
        L.polyline(seg, { color: color, weight: style.weight, opacity: style.opacity, dashArray: leg.mode === 'cycle' ? '10 6' : null })
          .on('click', pick).addTo(tripLayer);
      });
    } else if (leg.mode === 'ride' || leg.mode === 'flight') {
      const a = pts[0];
      const b = pts[pts.length - 1];
      if (map.distance([a.lat, a.lng], [b.lat, b.lng]) < 150) return;
      L.polyline(arcPoints(a, b), {
        color: color, weight: Math.max(1.5, style.weight - 1.5), opacity: style.opacity * 0.55,
        dashArray: '1 7', lineCap: 'round',
      }).bindTooltip(labelNode(hopLabel(trip, leg)), { sticky: true }).on('click', pick).addTo(tripLayer);
      [a, b].forEach(function (p) {
        L.circleMarker([p.lat, p.lng], { radius: 3, weight: 1.5, color: color, fillColor: '#ffffff', fillOpacity: 1, opacity: style.opacity })
          .on('click', pick).addTo(tripLayer);
      });
    }
  });
}

// ---- explain a day: every point of one date and what the finder made of it ------------
// To check for missed trips: pick a date (or click one in "Expected", the dropped
// outings or a trip's day) and see each point's verdict, on the map and as a table.
const DAY_ORDER = ['trip', 'trip_trimmed', 'dropped', 'away', 'everyday_far', 'local', 'home_area', 'spike', 'flight', 'jitter'];

function dayStatus(status, rules) {
  const away = Math.round(rules.awayM / 1000) + ' km';
  const trim = Math.round(rules.trimM / 1000) + ' km';
  return {
    trip: { color: null, fill: true, short: 'trip', label: 'in a trip' },
    trip_trimmed: { color: '#7c3aed', short: 'trip, trimmed', label: 'in a trip, but within ' + trim + ' of home or an everyday place, so left out' },
    dropped: { color: '#f59e0b', fill: true, short: 'dropped', label: 'away, but the outing was too short and had no night, so dropped' },
    away: { color: '#ea580c', fill: true, short: 'away?', label: 'away, yet in no trip and no dropped outing (unexpected)' },
    everyday_far: { color: '#db2777', fill: true, short: 'everyday', label: 'beyond ' + away + ' from home, but near an everyday place, so not away' },
    local: { color: '#64748b', short: 'local', label: 'within ' + away + ' of home' },
    home_area: { color: '#16a34a', short: 'home area', label: 'within ' + trim + ' of home or an everyday place' },
    spike: { color: REMOVED_STYLE.spike.color, fill: true, short: 'spike', label: 'removed: GPS spike' },
    flight: { color: REMOVED_STYLE.flight.color, short: 'in flight', label: 'removed: in flight' },
    jitter: { color: REMOVED_STYLE.jitter.color, short: 'jitter', label: 'removed: repeat of the previous point' },
  }[status];
}

function tripIndex(id) {
  return lastResult ? lastResult.result.trips.map(function (t) { return t.id; }).indexOf(id) : -1;
}

function statusColor(p, rules) {
  return p.status === 'trip' ? colorOf(tripIndex(p.tripId)) : dayStatus(p.status, rules).color;
}

function setDayControls(on) {
  dayInput.disabled = !on;
  dayPrevBtn.disabled = !on;
  dayNextBtn.disabled = !on;
  dayShowBtn.disabled = !on;
}

function shiftDate(date, days) {
  return new Date(Date.parse(date + 'T00:00:00Z') + days * 86400000).toISOString().slice(0, 10);
}

/** "2026-10-08", "2026/10/8", "2026.10.08" or "20261008" -> "2026-10-08", else null. */
function typedDate(text) {
  const m = /^\s*(\d{4})\s*[-/.\s]?\s*(\d{1,2})\s*[-/.\s]?\s*(\d{1,2})\s*$/.exec(text || '');
  if (!m) return null;
  const date = m[1] + '-' + ('0' + m[2]).slice(-2) + '-' + ('0' + m[3]).slice(-2);
  const d = new Date(date + 'T00:00:00Z');
  return isFinite(d.getTime()) && d.toISOString().slice(0, 10) === date ? date : null;
}

function showTypedDay(step) {
  const date = typedDate(dayInput.value);
  if (!date) {
    setStatus('Type a date as year-month-day, e.g. 2026-10-08.', true);
    dayInput.focus();
    return;
  }
  showDay(step ? shiftDate(date, step) : date);
}

dayInput.addEventListener('keydown', function (e) { if (e.key === 'Enter') showTypedDay(0); });
dayInput.addEventListener('change', function () { if (typedDate(dayInput.value)) showTypedDay(0); });
dayPrevBtn.addEventListener('click', function () { showTypedDay(-1); });
dayNextBtn.addEventListener('click', function () { showTypedDay(1); });
dayShowBtn.addEventListener('click', function () { showTypedDay(0); });

function dayCell(date, text) {
  const link = h('span', { class: 'dev-link', role: 'button', tabindex: '0', title: 'Every point of ' + date }, text);
  link.addEventListener('click', function () { showDay(date); });
  return h('td', null, link);
}

function showDay(date) {
  if (!worker || !lastResult) {
    setStatus('Read a timeline file first, then pick a date.', true);
    return;
  }
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    setStatus('Not a date: ' + date, true);
    return;
  }
  shownDay = date;
  dayInput.value = date;
  const id = 'day-' + (++daySeq);
  clear(dayView);
  dayView.appendChild(h('p', { class: 'dev-note' }, 'Looking at ' + date + '…'));
  document.querySelector('.dev-side').scrollTop = 0;
  worker.postMessage({ id: id, type: 'day', date: date });
}

function onDayMessage(msg) {
  if (msg.id !== 'day-' + daySeq) return; // superseded by a later pick
  clear(dayView);
  if (msg.type === 'error') {
    dayView.appendChild(h('p', { class: 'dev-status is-error' }, 'Error (' + msg.code + '): ' + msg.message));
    setStatus('Could not show ' + shownDay + ': ' + msg.message, true);
    return;
  }
  try {
    renderDay(msg.day);
    setStatus(msg.day.date + ': ' + msg.day.points.length + ' points (dots on the map).');
  } catch (err) {
    // Show the failure instead of an empty panel.
    if (window.console) console.error(err);
    clear(dayView);
    dayView.appendChild(h('p', { class: 'dev-status is-error' }, 'Could not draw ' + msg.day.date + ': ' + String((err && err.message) || err)));
    setStatus('Could not draw ' + msg.day.date + ': ' + String((err && err.message) || err), true);
  }
}

/** Why this day is, or is not, part of a trip, in a few lines. */
function dayVerdict(day, r) {
  const s = day.summary;
  const awayKm = Math.round(r.rules.awayM / 1000);
  const lines = [];
  if (!day.points.length) return ['No data on this day.'];
  s.trips.forEach(function (id) {
    const t = r.trips[tripIndex(id)];
    lines.push('Part of the trip ' + fmtDates(t) + ' (' + fmtHours(t.awayHours) + ' away, up to ' + Math.round(t.farthestKm) + ' km).');
  });
  s.dropped.forEach(function (i) {
    const d = r.dropped[i];
    lines.push('Beyond ' + awayKm + ' km from ' + localParts(d.startMs, d.offsetHours).time + ' to ' + localParts(d.endMs, d.offsetHours).time +
      ' (' + fmtDuration(d.endMs - d.startMs) + ', up to ' + Math.round(d.farthestKm) + ' km): under ' + r.rules.minHours +
      ' h and no night away, so dropped as a short outing.');
  });
  if (s.everydayFar) {
    lines.push('Beyond ' + awayKm + ' km from home, but within ' + Math.round(r.rules.routineClearM / 1000) + ' km of an everyday place (' +
      s.everydayFar.source + ', ' + coords(s.everydayFar) + '), and points there never count as away.');
  }
  if (day.counts.away) lines.push(day.counts.away + ' away points belong to no trip and no dropped outing. Worth a closer look.');
  if (!lines.length) {
    lines.push(s.maxHomeKm < r.rules.awayM / 1000
      ? 'Never beyond ' + awayKm + ' km from home: at most ' + s.maxHomeKm.toFixed(1) + ' km.'
      : 'Beyond ' + awayKm + ' km, but nothing counted as away.');
  }
  const noise = (day.counts.spike || 0) + (day.counts.flight || 0);
  if (noise) lines.push(noise + ' points removed as GPS spikes or in flight do not count.');
  return lines;
}

function dayPointLabel(p, rules) {
  const st = dayStatus(p.status, rules);
  const lines = [st.label + (p.status === 'trip' || p.status === 'trip_trimmed' ? ' (' + fmtDates(lastResult.result.trips[tripIndex(p.tripId)]) + ')' : ''),
    fmtSeconds(p.ms, p.offsetHours) + ' (' + fmtOffset(p.offsetHours) + ')' + (p.end && p.end > p.ms ? ', stayed ' + fmtDuration(p.end - p.ms) : '') +
      ' · ' + (p.kind === 'visit' ? (p.place_name || 'stop') : 'GPS point')];
  if (p.homeKm !== null) lines.push(p.homeKm.toFixed(1) + ' km from home' + (p.everydayKm !== null && p.everydayKm < p.homeKm ? ', ' + p.everydayKm.toFixed(1) + ' km from an everyday place (' + p.everydaySource + ')' : ''));
  if (p.activity) lines.push('Google: ' + p.activity);
  lines.push(coords(p));
  return lines;
}

const TIMELINE_GAP_MS = 30 * 60000; // no data this long gets its own row in the timeline

/** From the previous point to p: distance, time (from the end of a stop) and speed. */
function stepFrom(prev, p) {
  if (!prev) return null;
  const left = prev.kind === 'visit' && prev.end ? Math.max(prev.ms, Math.min(prev.end, p.ms)) : prev.ms;
  const d = map.distance([prev.lat, prev.lng], [p.lat, p.lng]);
  const dt = p.ms - left;
  return { d: d, dt: dt, kmh: dt > 0 ? d / (dt / 1000) * 3.6 : null, quietMs: p.ms - Math.max(prev.ms, prev.end || prev.ms) };
}

function fmtStep(step) {
  if (!step) return '';
  const time = step.dt < 60000 ? Math.round(step.dt / 1000) + ' s' : fmtDuration(step.dt);
  return fmtMeters(step.d) + ', ' + time + (step.kmh !== null ? ', ' + step.kmh.toFixed(step.kmh < 10 ? 1 : 0) + ' km/h' : '');
}

/** Short words for the timeline ("IN_TRAIN" -> "train"); the tooltip keeps Google's own. */
function pointWhat(p) {
  if (p.kind === 'visit') return 'Stop' + (p.place_name ? ' · ' + p.place_name : '') + (p.end && p.end > p.ms ? ', ' + fmtDuration(p.end - p.ms) : '');
  return 'GPS' + (p.activity ? ' · ' + p.activity.replace(/^IN_/, '').replace(/_/g, ' ').toLowerCase() : '');
}

/** One day as tab-separated text, for a spreadsheet: the timeline, oldest first. */
function dayAsTsv(day, rules) {
  const head = ['local time', 'until', 'utc offset', 'kind', 'google activity', 'm from previous', 'seconds from previous', 'km/h',
    'km from home', 'km from everyday place', 'everyday place', 'finder verdict', 'trip', 'lat', 'lng'];
  const rows = day.points.map(function (p, i) {
    const step = stepFrom(day.points[i - 1], p);
    const trip = p.tripId ? fmtDates(lastResult.result.trips[tripIndex(p.tripId)]) : '';
    return [fmtSeconds(p.ms, p.offsetHours), p.end && p.end > p.ms ? fmtSeconds(p.end, p.offsetHours) : '', fmtOffset(p.offsetHours),
      p.kind === 'visit' ? (p.place_name || 'stop') : 'GPS point', p.activity || '',
      step ? Math.round(step.d) : '', step ? Math.round(step.dt / 1000) : '', step && step.kmh !== null ? step.kmh.toFixed(1) : '',
      p.homeKm === null ? '' : p.homeKm.toFixed(2), p.everydayKm === null ? '' : p.everydayKm.toFixed(2), p.everydaySource || '',
      dayStatus(p.status, rules).short, trip, p.lat, p.lng].join('\t');
  });
  return [head.join('\t')].concat(rows).join('\n');
}

function pointDot(p, rules) {
  if (dayColour === 'time') {
    const c = hourColor(localHour(p));
    return h('i', { class: 'dev-dot', style: 'border-color:' + c + ';background:' + c });
  }
  const color = statusColor(p, rules);
  return h('i', { class: 'dev-dot', style: 'border-color:' + color + (dayStatus(p.status, rules).fill ? ';background:' + color : '') });
}

/** The last moment the day has data for (a stop can outlast the points after it). */
function dayLastMs(day) {
  let last = 0;
  day.points.forEach(function (p) { last = Math.max(last, p.ms, p.end || 0); });
  return last;
}

/** The day from morning to night: every point, with gaps in the data as their own rows. */
function dayTimeline(day, rules) {
  const rows = [];
  const gapRow = function (text) {
    return h('tr', { class: 'dev-gap' }, h('td', null, ''), h('td', { colspan: '3' }, text));
  };
  const first = day.points[0];
  const last = day.points[day.points.length - 1];
  const dayStart = Date.parse(day.date + 'T00:00:00Z') - first.offsetHours * 3600000;
  if (first.ms - dayStart >= TIMELINE_GAP_MS) rows.push(gapRow('no data from 00:00 (' + fmtDuration(first.ms - dayStart) + ')'));
  day.points.forEach(function (p, i) {
    const prev = day.points[i - 1];
    const step = stepFrom(prev, p);
    if (step && step.quietMs >= TIMELINE_GAP_MS) {
      rows.push(gapRow('no data for ' + fmtDuration(step.quietMs)));
    }
    const lp = localParts(p.ms, p.offsetHours);
    let time = fmtSeconds(p.ms, p.offsetHours).slice(11);
    if (p.end && p.end > p.ms) {
      const le = localParts(p.end, p.offsetHours);
      time = lp.time + '–' + (le.date === lp.date ? '' : le.date.slice(5) + ' ') + le.time;
    }
    const row = h('tr', { class: 'dev-stop' + (p.kind === 'visit' ? ' is-visit' : ''), title: dayPointLabel(p, rules).join('\n') },
      h('td', null, h('span', { class: 'dev-st' }, pointDot(p, rules), lp.date === day.date ? time : lp.date.slice(5) + ' ' + time)),
      h('td', null, pointWhat(p)),
      h('td', null, fmtStep(step)),
      h('td', null, p.homeKm === null ? '' : p.homeKm.toFixed(1) + ' km'));
    row.addEventListener('click', function () { focusPoint(p, dayPointLabel(p, rules).join(' · ')); });
    rows.push(row);
  });
  const lastEnd = dayLastMs(day);
  const dayEnd = Date.parse(day.date + 'T00:00:00Z') + 86400000 - last.offsetHours * 3600000;
  if (dayEnd - lastEnd >= TIMELINE_GAP_MS) {
    rows.push(gapRow('no data after ' + localParts(lastEnd, last.offsetHours).time + ' until the end of the day (' + fmtDuration(dayEnd - lastEnd) + ')'));
  }
  return h('table', { class: 'dev-table dev-timeline' },
    h('thead', null, h('tr', null, h('th', null, 'Local time'), h('th', null, 'Point'), h('th', null, 'From previous'), h('th', null, 'Home'))),
    h('tbody', null, rows));
}

function renderDay(day) {
  const r = lastResult.result;
  const rules = r.rules;
  const wd = WEEKDAYS[new Date(day.date + 'T12:00:00Z').getUTCDay()];

  const copyBtn = h('button', { type: 'button', class: 'dev-small' }, 'Copy as table');
  copyBtn.addEventListener('click', function () {
    const text = dayAsTsv(day, rules);
    const done = function () { copyBtn.textContent = 'Copied ✓'; setTimeout(function () { copyBtn.textContent = 'Copy as table'; }, 1500); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () { dayShowText(text); });
    } else {
      dayShowText(text);
    }
  });
  const mapBtn = h('button', { type: 'button', class: 'dev-small' }, 'Map');
  mapBtn.addEventListener('click', function () { drawDay(day); });
  const colourSel = h('select', { 'aria-label': 'Colour the points by' },
    h('option', { value: 'time' }, 'Colour by time of day'),
    h('option', { value: 'verdict' }, 'Colour by the finder\'s verdict'));
  colourSel.value = dayColour;
  colourSel.addEventListener('change', function () {
    dayColour = colourSel.value;
    clear(dayView);
    renderDay(day);
  });
  const closeBtn = h('button', { type: 'button', class: 'dev-small', 'aria-label': 'Close the day' }, '✕');
  closeBtn.addEventListener('click', function () {
    shownDay = null;
    daySeq++;
    clear(dayView);
    dayLayer.clearLayers();
  });

  const counts = DAY_ORDER.filter(function (st) { return day.counts[st]; }).map(function (st) {
    const style = dayStatus(st, rules);
    const color = st === 'trip' ? colorOf(tripIndex(day.summary.trips[0])) : style.color;
    return h('span', { title: style.label },
      h('i', { class: 'dev-dot', style: 'border-color:' + color + (style.fill ? ';background:' + color : '') }),
      style.short + ' ' + day.counts[st]);
  });

  const pts = day.points;
  const when = function (ms, off) {
    const lp = localParts(ms, off);
    return (lp.date === day.date ? '' : lp.date.slice(5) + ' ') + lp.time;
  };
  const span = pts.length ? when(pts[0].ms, pts[0].offsetHours) + ' → ' + when(dayLastMs(day), pts[pts.length - 1].offsetHours) : '';
  const verdict = h('details', { class: 'dev-verdict-box' },
    h('summary', null, 'What the finder made of this day'),
    h('ul', { class: 'dev-verdict' }, dayVerdict(day, r).map(function (line) { return h('li', null, line); })),
    h('div', { class: 'dev-counts' }, counts));

  const listBox = h('div', null);
  const tabBtns = {};
  const fillList = function () {
    clear(listBox);
    Object.keys(tabBtns).forEach(function (k) { tabBtns[k].setAttribute('aria-selected', k === dayTab ? 'true' : 'false'); });
    if (dayTab === 'raw') {
      listBox.appendChild(rawSection(day));
      return;
    }
    rawSeq++; // a raw list still loading is no longer wanted
    listBox.appendChild(pts.length ? h('h3', { class: 'dev-timeline-head' }, 'Timeline · ' + span, h('span', { class: 'dev-note' }, ' · click a row to find it on the map')) : null);
    listBox.appendChild(pts.length ? dayTimeline(day, rules) : h('p', { class: 'dev-note' }, 'No data on this day.'));
    listBox.appendChild(h('p', { class: 'dev-note' }, 'Each point in its own local time (UTC + round(lng / 15) h). A stop that began the day before shows its date.'));
  };
  [['timeline', 'Timeline'], ['raw', 'Raw data']].forEach(function (t) {
    const btn = h('button', { type: 'button', role: 'tab', class: 'dev-tab' }, t[1]);
    btn.addEventListener('click', function () { dayTab = t[0]; fillList(); });
    tabBtns[t[0]] = btn;
  });

  dayView.appendChild(h('section', { class: 'dev-dayview' },
    h('h2', { class: 'dev-h2-row' }, wd + ' ' + day.date + ' · ' + pts.length + ' points', h('span', { class: 'dev-actions' }, copyBtn, mapBtn, closeBtn)),
    h('div', { class: 'dev-daybar' }, colourSel, h('span', { class: 'dev-note' }, 'Points per hour (local time):')),
    hourBars(day),
    verdict,
    h('div', { class: 'dev-tabs', role: 'tablist' }, tabBtns.timeline, tabBtns.raw),
    listBox));
  fillList();
  drawDay(day);
}

function dayShowText(text) {
  const area = h('textarea', { class: 'dev-copy', rows: 8, readonly: 'readonly' });
  area.value = text;
  const box = dayView.querySelector('.dev-dayview');
  box.insertBefore(area, box.children[1] || null);
  area.select();
}

/** Local hour of a point as a fraction (13.5 = 13:30), in its own place-local time. */
function localHour(p) {
  const d = new Date(p.ms + p.offsetHours * 3600000);
  return d.getUTCHours() + d.getUTCMinutes() / 60;
}

/** Night blue (00:00) → green (noon) → red (23:59). */
function hourColor(hour) {
  return 'hsl(' + Math.round(230 - 230 * (hour / 24)) + ', 75%, 45%)';
}

/** Every point of the day as a plain dot (no lines, no judging), coloured by the hour
 *  or by the finder's verdict. Hover for details. */
function drawDay(day) {
  const rules = lastResult.result.rules;
  if (selected) select(selected); // a selected trip would hide the day
  pointLayer.clearLayers();
  dayLayer.clearLayers();
  day.points.forEach(function (p) {
    const visit = p.kind === 'visit';
    let color;
    let fill;
    if (dayColour === 'time') {
      color = hourColor(localHour(p));
      fill = true;
    } else {
      color = statusColor(p, rules);
      fill = dayStatus(p.status, rules).fill || visit;
    }
    L.circleMarker([p.lat, p.lng], {
      renderer: pointRenderer, radius: visit ? 6 : 3.5, weight: visit ? 2 : 1, color: visit ? '#1e293b' : color,
      fillColor: fill ? color : '#ffffff', fillOpacity: 0.85,
    }).bindTooltip(labelNode(dayPointLabel(p, rules))).addTo(dayLayer);
  });
  const pts = day.points.map(function (p) { return [p.lat, p.lng]; });
  if (pts.length) map.fitBounds(L.latLngBounds(pts).pad(0.15), { animate: false, maxZoom: 16 });
}

/** Points per local hour, as 24 small bars. */
function hourBars(day) {
  const n = [];
  for (let i = 0; i < 24; i++) n.push(0);
  day.points.forEach(function (p) {
    if (localParts(p.ms, p.offsetHours).date === day.date) n[Math.floor(localHour(p))] += 1;
  });
  const max = Math.max.apply(null, n) || 1;
  const bars = n.map(function (count, hour) {
    const pad = hour < 10 ? '0' : '';
    return h('span', { class: 'dev-bar', title: pad + hour + ':00–' + pad + hour + ':59 · ' + count + ' points' },
      h('i', { style: 'height:' + Math.round(count / max * 100) + '%;background:' + hourColor(hour + 0.5) }));
  });
  return h('div', { class: 'dev-hours' },
    h('div', { class: 'dev-bars' }, bars),
    h('div', { class: 'dev-bar-axis' }, h('span', null, '00'), h('span', null, '06'), h('span', null, '12'), h('span', null, '18'), h('span', null, '24')));
}

// ---- raw data: the file's own records for one day, as written -----------------------
const RAW_SHOWN = 300; // records drawn at once; "Copy" always takes them all

function loadRawIndex() {
  if (rawIndex && rawIndex.file === timeline) return rawIndex.promise;
  const file = timeline;
  const promise = file.text().then(function (text) {
    return new Promise(function (resolve, reject) {
      setTimeout(function () { // let "Reading…" paint before a long parse
        try { resolve(indexRawRecords(text)); } catch (e) { reject(e); }
      }, 30);
    });
  });
  rawIndex = { file: file, promise: promise };
  promise.catch(function () { if (rawIndex && rawIndex.file === file) rawIndex = null; });
  return promise;
}

/** The local day as a UTC window, in the offset most of the day's points use. */
function dayWindow(day) {
  const tally = {};
  day.points.forEach(function (p) { tally[p.offsetHours] = (tally[p.offsetHours] || 0) + 1; });
  let off = null;
  Object.keys(tally).forEach(function (k) { if (off === null || tally[k] > tally[off]) off = k; });
  if (off === null) {
    const homes = lastResult.result.anchors.homes;
    off = homes.length ? Math.round(homes[0].lng / 15) : 0;
  }
  off = Number(off);
  const start = Date.parse(day.date + 'T00:00:00Z') - off * 3600000;
  return { start: start, end: start + 86400000, offsetHours: off };
}

function rawText(r) {
  return typeof r.value === 'string' ? r.value : JSON.stringify(r.value, null, 2);
}

function rawRecordNode(r, off) {
  const when = fmtLocal(r.startMs, off) + (r.endMs > r.startMs ? ' → ' + fmtLocal(r.endMs, off) : '');
  return h('div', { class: 'dev-raw-rec' },
    h('div', { class: 'dev-raw-head' }, h('strong', null, r.kind), ' · ' + when + ' · ', h('code', null, r.where)),
    h('pre', null, rawText(r)));
}

function rawSection(day) {
  const box = h('div', { class: 'dev-raw' }, h('p', { class: 'dev-note' }, 'Reading the file…'));
  const seq = ++rawSeq;
  loadRawIndex().then(function (index) {
    if (seq !== rawSeq) return;
    const w = dayWindow(day);
    const recs = recordsBetween(index, w.start, w.end);
    clear(box);
    const copyBtn = h('button', { type: 'button', class: 'dev-small' }, 'Copy raw');
    copyBtn.addEventListener('click', function () {
      const text = index.format === 'gpx' ? recs.map(rawText).join('\n')
        : JSON.stringify(recs.map(function (r) { return r.value; }), null, 2);
      const done = function () { copyBtn.textContent = 'Copied ✓'; setTimeout(function () { copyBtn.textContent = 'Copy raw'; }, 1500); };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, function () { dayShowText(text); });
      else dayShowText(text);
    });
    box.appendChild(h('h3', { class: 'dev-timeline-head dev-h2-row' },
      recs.length + (recs.length === 1 ? ' record' : ' records') + ' in the file touch this day', copyBtn));
    box.appendChild(h('p', { class: 'dev-note' }, 'Exactly as written in the file (' + index.format + '), oldest first, including records that began the day before ' +
      'or run into the next. The grey line above each one is the day in ' + fmtOffset(w.offsetHours) + ' and where the record sits in the file.' +
      (index.untimed ? ' ' + index.untimed + ' records in the file have no time and are never listed.' : '')));
    if (!recs.length) {
      box.appendChild(h('p', { class: 'dev-note' }, 'The file has nothing for this day.'));
      return;
    }
    recs.slice(0, RAW_SHOWN).forEach(function (r) { box.appendChild(rawRecordNode(r, w.offsetHours)); });
    if (recs.length > RAW_SHOWN) {
      box.appendChild(h('p', { class: 'dev-note' }, (recs.length - RAW_SHOWN) + ' more records not drawn here; "Copy raw" includes them.'));
    }
  }, function (err) {
    if (seq !== rawSeq) return;
    clear(box);
    box.appendChild(h('p', { class: 'dev-status is-error' }, 'Could not read the raw records: ' + String((err && err.message) || err)));
  });
  return box;
}

// ---- home: where the finder put it, and every source it could have come from ----------
const HOME_SOURCES = {
  profile: { color: '#16a34a', name: 'Stratum profile (the box above)' },
  export_home: { color: '#2563eb', name: 'HOME label in the export' },
  nights: { color: '#d97706', name: 'where nights (03:00) are spent, 5 of any 8 weeks' },
  most_nights: { color: '#db2777', name: 'the ~1.5 km cell with the most nights' },
};

function homeSourceName(source) {
  return (HOME_SOURCES[source] || { name: source }).name;
}

function homeCandidateText(c) {
  return homeSourceName(c.source) + (c.nights ? ' · ' + c.nights + ' nights' : '') + (c.count > 1 ? ' · ' + c.count + ' times' : '');
}

/** Pins for the home(s) in use and dots for every candidate (dev page, never uploaded). */
function drawHomeMarkers(r) {
  (r.anchors.homeCandidates || []).forEach(function (c) {
    const style = HOME_SOURCES[c.source] || { color: '#64748b' };
    L.circleMarker([c.lat, c.lng], { radius: 6, weight: 2, color: '#ffffff', fillColor: style.color, fillOpacity: 1, pane: 'markerPane' })
      .bindTooltip(labelNode(['Home candidate', homeCandidateText(c), coords(c)])).addTo(anchorLayer);
  });
  r.anchors.homes.forEach(function (a) {
    L.marker([a.lat, a.lng], {
      icon: L.divIcon({ className: 'dev-home-pin', html: '<span>HOME</span>', iconSize: [0, 0], iconAnchor: [0, 0] }),
      title: 'Home used: ' + homeSourceName(a.source), zIndexOffset: 1000,
    }).bindTooltip(labelNode(['Home used by the finder', homeSourceName(a.source), coords(a)]), { offset: [0, -24] }).addTo(anchorLayer);
  });
}

function zoomToHome(r) {
  const pts = r.anchors.homes.concat(r.anchors.homeCandidates || []).map(function (a) { return [a.lat, a.lng]; });
  if (!pts.length) return;
  map.fitBounds(L.latLngBounds(pts).pad(0.5), { animate: false, maxZoom: 17 });
}

function homeSection(r) {
  const used = r.anchors.homes[0] || null;
  const zoomBtn = h('button', { type: 'button', class: 'dev-small' }, 'Zoom to home');
  zoomBtn.addEventListener('click', function () { zoomToHome(r); });
  const rows = (r.anchors.homeCandidates || []).map(function (c) {
    const style = HOME_SOURCES[c.source] || { color: '#64748b' };
    const off = used ? map.distance([used.lat, used.lng], [c.lat, c.lng]) : null;
    const row = h('tr', { class: 'dev-stop', title: 'Show on the map' },
      h('td', null, h('i', { class: 'dev-dot', style: 'border-color:' + style.color + ';background:' + style.color })),
      h('td', null, homeCandidateText(c), h('div', { class: 'dev-note' }, coords(c))),
      h('td', null, off === null ? '' : off < 1 ? 'in use' : fmtMeters(off) + ' away'));
    row.addEventListener('click', function () {
      map.setView([c.lat, c.lng], 17, { animate: false });
    });
    return row;
  });
  return h('div', null,
    h('h2', { class: 'dev-h2-row' }, 'Home', zoomBtn),
    h('p', { class: 'dev-note' }, used ? 'The HOME pin is the one the finder uses (' + homeSourceName(used.source) + '). Each dot is a place home could have come from; ' +
      'the distances say how far each is from the pin. Zoom in to check it against the buildings.' : 'No home found.'),
    rows.length ? h('table', { class: 'dev-table' }, h('tbody', null, rows)) : null);
}
