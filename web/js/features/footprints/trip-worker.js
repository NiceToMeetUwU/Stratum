// features/footprints/trip-worker.js — Web Worker (module) that reads a whole
// location-history file and finds its trips, off the main thread. Nothing here
// touches the network: the file stays on the device (docs/design/trip-import.md).
//
//   new Worker('/js/features/footprints/trip-worker.js', { type: 'module' })
//   postMessage({ id, file, home?, rules? })      file: a File / Blob
//   <- { id, type: 'progress', step: 'reading' | 'parsing' | 'finding' }
//   <- { id, type: 'done', format, stats, result }  result: findTrips() output
//   <- { id, type: 'error', code, message }
//
// After 'done' the worker keeps the parsed file, so one day can be explained
// point by point without reading it again (dev page):
//   postMessage({ id, type: 'day', date: '2025-10-25' })
//   <- { id, type: 'day', day }                     day: explainDay() output

import { parseTimeline } from './timeline-parse.js';
import { explainDay, findTrips } from './trip-finder.js';

let last = null; // { parsed, result } of the last file

self.onmessage = async function (event) {
  const msg = event.data || {};
  const id = msg.id;
  function progress(step) {
    self.postMessage({ id: id, type: 'progress', step: step });
  }
  try {
    if (msg.type === 'day') {
      if (!last) throw Object.assign(new Error('No file has been read yet.'), { code: 'no_file' });
      self.postMessage({ id: id, type: 'day', day: explainDay(last.parsed, last.result, msg.date) });
      return;
    }
    last = null;
    progress('reading');
    const text = await msg.file.text();
    progress('parsing');
    const parsed = parseTimeline(text);
    progress('finding');
    const result = findTrips(parsed, { home: msg.home || null, rules: msg.rules || null });
    last = { parsed: parsed, result: result };
    self.postMessage({ id: id, type: 'done', format: parsed.format, stats: parsed.stats, result: result });
  } catch (err) {
    self.postMessage({ id: id, type: 'error', code: (err && err.code) || 'failed', message: String((err && err.message) || err) });
  }
};
