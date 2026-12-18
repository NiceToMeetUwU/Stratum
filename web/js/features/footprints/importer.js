// features/footprints/importer.js — "⬆ Import footprints" modal.
//
// Default flow (docs/design/trip-import.md "User flow"): the user picks a whole
// Timeline export, trip-worker.js finds its trips ON THE DEVICE, the user ticks the
// trips to keep, and each one is sent as its own import in the API's points mode
// (docs/API.md POST /footprints/import). Home, commutes and everyday places never
// leave the device.
//
// Fallback, "Import a date range instead": the file's raw text is sent as `data`
// with an optional date range (the server parses it). Used for files the finder
// finds nothing in (a short GPX hike, a file holding part of one trip) and for
// browsers without module workers.
//
// Size limits: files over MAX_MB are refused here; the server rejects request
// bodies over 100 MB with 413 (JSON-escaping the text adds some overhead).

import { formatRange } from './format.js';

const MAX_MB = 60;
const WORKER_URL = '/js/features/footprints/trip-worker.js';

/** The file's text (UTF-8). file.text() where available, FileReader otherwise. */
function readText(file) {
  if (typeof file.text === 'function') return file.text();
  return new Promise(function (resolve, reject) {
    const reader = new FileReader();
    reader.onload = function () { resolve(String(reader.result || '')); };
    reader.onerror = function () { reject(reader.error || new Error('read failed')); };
    reader.readAsText(file);
  });
}

function isoOf(ms) {
  return new Date(ms).toISOString();
}

/** A trip's points as the API's points mode takes them. */
function apiPoints(trip) {
  return trip.points.map(function (p) {
    const out = { lat: p.lat, lng: p.lng, t: p.t, kind: p.kind };
    if (p.kind === 'visit' && p.place_name) out.place_name = p.place_name;
    return out;
  });
}

const SAME_TRIP_EXTRA_MS = 2 * 86400000;

/**
 * Is the trip probably imported already? One of my imports covers at least half of
 * the shorter of the two time spans, and is not much longer than the trip (a long
 * "everyday" import spanning months is a different thing, not this trip).
 */
function alreadyImported(trip, imports) {
  return imports.some(function (imp) {
    const a = Date.parse(imp.started_at);
    const b = Date.parse(imp.ended_at);
    if (!isFinite(a) || !isFinite(b)) return false;
    const overlap = Math.min(b, trip.endMs) - Math.max(a, trip.startMs);
    const tripSpan = trip.endMs - trip.startMs;
    const shorter = Math.min(b - a, tripSpan);
    return overlap >= 0 && overlap >= shorter / 2 && b - a <= tripSpan + SAME_TRIP_EXTRA_MS;
  });
}

/** deps: { onImported(importObj, stats) } */
export function openImportModal(ctx, deps) {
  const h = ctx.dom.h;
  const t = ctx.t;

  let worker = null;
  let runSeq = 0; // bumped whenever a search is started, cancelled or the modal closes
  let closed = false;

  const modal = ctx.ui.openModal({
    title: t('footprints.import.title'),
    content: h('div', null),
    onClose: function () {
      closed = true;
      stopWorker();
    },
  });

  function stopWorker() {
    runSeq++;
    if (worker) worker.terminate();
    worker = null;
  }

  function show(node) {
    ctx.dom.clear(modal.body);
    modal.body.appendChild(node);
    const first = node.querySelector('input:not([disabled]), select, button.btn--primary');
    if (first) {
      try { first.focus({ preventScroll: true }); } catch (err) { /* ignore */ }
    }
  }

  function errorBox() {
    return h('p', { class: 'fp-import-error', role: 'alert', hidden: true });
  }

  function showError(el, msg) {
    el.textContent = msg;
    el.hidden = false;
    ctx.ui.toast(msg, { type: 'error' });
  }

  function guide() {
    return h(
      'details',
      { class: 'fp-import-guide' },
      h('summary', null, t('footprints.import.guideTitle')),
      h(
        'ol',
        null,
        h('li', null, t('footprints.import.guideAndroid')),
        h('li', null, t('footprints.import.guideIos')),
        h('li', null, t('footprints.import.guideTakeout')),
        h('li', null, t('footprints.import.guideGpx'))
      )
    );
  }

  function cancelButton() {
    return h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { ctx.ui.closeModal(); } }, t('core.cancel'));
  }

  /**
   * The account that started this. The session cookie decides who an upload belongs
   * to, so stop before each upload (and drop answers) once the user switched accounts.
   */
  function sessionGuard() {
    const session = ctx.store.get();
    const accountId = session.me ? session.me.id : null;
    return {
      me: session.me,
      changed: function () {
        const now = ctx.store.get().me;
        return (now ? now.id : null) !== accountId;
      },
    };
  }

  // The server's 400 explanations (parsers.py) are English: show them as-is in
  // English and a translated summary in other languages.
  function importErrorText(err) {
    if (err.status === 0) return t('core.error.network');
    if (err.status === 413) return t('footprints.import.serverTooLarge');
    if (err.status === 400 && ctx.i18n.getLang() !== 'en') return t('footprints.import.rejected');
    return t('footprints.import.failed', { msg: err.detail || err.message });
  }

  // ---- step 1: choose a file ------------------------------------------------------
  function showPick(prevFile) {
    const fileInput = h('input', { type: 'file', class: 'input fp-import-file', accept: '.json,.gpx,application/json,application/gpx+xml', required: true });
    const errorEl = errorBox();
    let file = prevFile || null;
    const chosen = h('p', { class: 'muted fp-import-chosen', hidden: !file }, file ? t('footprints.import.chosen', { name: file.name }) : '');
    fileInput.addEventListener('change', function () {
      file = (fileInput.files && fileInput.files[0]) || null;
      chosen.hidden = true;
      errorEl.hidden = true;
    });

    function checkedFile() {
      if (!file) return showError(errorEl, t('footprints.import.noFile'));
      if (file.size > MAX_MB * 1024 * 1024) return showError(errorEl, t('footprints.import.tooLarge', { mb: MAX_MB }));
      if (file.size === 0) return showError(errorEl, t('footprints.import.emptyFile'));
      return file;
    }

    const rangeLink = h('button', {
      type: 'button',
      class: 'fp-import-link',
      'on:click': function () {
        const f = checkedFile();
        if (f) showRange(f);
      },
    }, t('footprints.import.rangeInstead'));

    const form = h(
      'form',
      { class: 'fp-import', novalidate: true },
      guide(),
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('footprints.import.file')), fileInput),
      chosen,
      h('p', { class: 'muted fp-import-privacy' }, t('footprints.import.onDevice')),
      errorEl,
      h('div', { class: 'fp-import-actions' }, rangeLink, cancelButton(), h('button', { type: 'submit', class: 'btn btn--primary' }, t('footprints.import.findTrips')))
    );
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      const f = checkedFile();
      if (f) findTrips(f);
    });
    show(form);
  }

  // ---- step 2: look for trips on the device -----------------------------------------
  function findTrips(file) {
    stopWorker();
    const seq = ++runSeq;
    const guard = sessionGuard();
    const stepText = h('p', { class: 'muted fp-import-step' }, t('footprints.import.step.reading'));
    show(h(
      'div',
      { class: 'fp-import-finding', 'aria-live': 'polite' },
      h('div', { class: 'fp-import-spinner', 'aria-hidden': 'true' }),
      h('p', { class: 'fp-import-finding-title' }, t('footprints.import.finding')),
      stepText,
      h('p', { class: 'muted fp-import-privacy' }, t('footprints.import.findingPrivacy')),
      h('div', { class: 'fp-import-actions' }, h('button', {
        type: 'button',
        class: 'btn btn--ghost',
        'on:click': function () { stopWorker(); showPick(file); },
      }, t('footprints.import.back')))
    ));

    // My imports, to flag trips that are already there (best effort).
    const importsReq = ctx.api.get('/footprints/imports')
      .then(function (res) { return res.imports || []; }, function () { return []; });

    function failed(msg) {
      if (seq !== runSeq) return;
      stopWorker();
      const errorEl = errorBox();
      show(h(
        'div',
        null,
        errorEl,
        h('div', { class: 'fp-import-actions' },
          h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { showPick(file); } }, t('footprints.import.back')),
          h('button', { type: 'button', class: 'btn btn--primary', 'on:click': function () { showRange(file); } }, t('footprints.import.rangeInstead')))
      ));
      showError(errorEl, msg);
    }

    try {
      worker = new Worker(WORKER_URL, { type: 'module' });
    } catch (err) {
      failed(t('footprints.import.noWorker'));
      return;
    }
    worker.onerror = function (e) {
      if (e && e.preventDefault) e.preventDefault();
      failed(t('footprints.import.noWorker'));
    };
    worker.onmessage = function (event) {
      const msg = event.data || {};
      if (seq !== runSeq || closed) return;
      if (msg.type === 'progress') {
        stepText.textContent = t('footprints.import.step.' + msg.step);
        return;
      }
      if (msg.type === 'error') {
        failed(msg.code === 'unknown_format' ? t('footprints.import.unknownFormat') : t('footprints.import.findFailed'));
        return;
      }
      if (msg.type !== 'done') return;
      worker.terminate(); // the parsed file is not needed any more
      worker = null;
      importsReq.then(function (imports) {
        if (seq !== runSeq || closed || guard.changed()) return;
        showReview(file, msg.format, msg.result.trips, imports);
      });
    };
    const me = guard.me;
    // The profile home is the finder's first choice of home (design doc, "Anchors").
    const home = me && typeof me.home_lat === 'number' && typeof me.home_lng === 'number'
      ? { lat: me.home_lat, lng: me.home_lng } : null;
    worker.postMessage({ id: seq, file: file, home: home });
  }

  // ---- step 3: pick the trips --------------------------------------------------------
  function tripCard(trip, imported) {
    const checked = !trip.recurring && !imported;
    const box = h('input', { type: 'checkbox', class: 'fp-trip-check', checked: checked, 'aria-label': t('footprints.import.trip.pick') });
    const title = h('input', { type: 'text', class: 'input fp-trip-title', maxlength: 80, placeholder: t('footprints.import.trip.titlePlaceholder'), 'aria-label': t('footprints.import.titleLabel') });
    const vis = h(
      'select',
      { class: 'select fp-trip-vis', 'aria-label': t('footprints.import.visibility') },
      h('option', { value: 'friends', selected: true }, t('footprints.visibility.friends')),
      h('option', { value: 'private' }, t('footprints.visibility.private'))
    );
    let where = null;
    if (trip.names && trip.names.length) where = trip.names.join(' · ');
    // No home known (no profile home, no nights): every point counts as away and the
    // distance is Infinity. Then the card simply has no "where" line.
    else if (isFinite(trip.farthestKm)) where = t('footprints.import.trip.far', { km: Math.round(trip.farthestKm) });
    const length = trip.kind === 'overnight'
      ? t('footprints.import.trip.nights', { n: trip.nights })
      : t('footprints.import.trip.hours', { n: Math.max(1, Math.round(trip.awayHours)) });
    const badges = [h('span', { class: 'chip' + (trip.kind === 'overnight' ? ' chip--accent' : '') }, trip.kind === 'overnight' ? t('footprints.import.badge.overnight') : t('footprints.import.badge.dayTrip'))];
    if (trip.recurring) badges.push(h('span', { class: 'chip chip--soft', title: t('footprints.import.badge.recurringHint') }, t('footprints.import.badge.recurring')));
    if (imported) badges.push(h('span', { class: 'chip', title: t('footprints.import.badge.importedHint') }, t('footprints.import.badge.imported')));

    const card = h(
      'li',
      { class: 'fp-trip' + (checked ? ' is-picked' : '') },
      h('label', { class: 'fp-trip-head' },
        box,
        h('span', { class: 'fp-trip-main' },
          h('strong', { class: 'fp-trip-dates' }, formatRange(isoOf(trip.startMs), isoOf(trip.endMs), trip.offsetHours)),
          where ? h('span', { class: 'fp-trip-where' }, where) : null,
          h('span', { class: 'fp-trip-meta' }, length + ' · ' + t('footprints.import.trip.stops', { n: trip.visits }) + ' · ' + t('footprints.import.trip.points', { n: trip.points.length })),
          h('span', { class: 'fp-trip-badges' }, badges))),
      h('div', { class: 'fp-trip-fields' }, title, vis)
    );
    function sync() {
      card.classList.toggle('is-picked', box.checked);
      title.disabled = !box.checked;
      vis.disabled = !box.checked;
    }
    box.addEventListener('change', sync);
    sync();
    return { trip: trip, el: card, box: box, title: title, vis: vis, sync: sync };
  }

  function showReview(file, format, trips, imports) {
    const ordered = trips.slice().sort(function (a, b) { return b.startMs - a.startMs; });
    if (!ordered.length) {
      show(h(
        'div',
        { class: 'fp-import-none' },
        h('p', { class: 'fp-import-finding-title' }, t('footprints.import.noTrips')),
        h('p', { class: 'muted' }, t('footprints.import.noTripsHint')),
        h('div', { class: 'fp-import-actions' },
          h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { showPick(file); } }, t('footprints.import.back')),
          h('button', { type: 'button', class: 'btn btn--primary', 'on:click': function () { showRange(file); } }, t('footprints.import.wholeFile')))
      ));
      return;
    }
    const cards = ordered.map(function (trip) { return tripCard(trip, alreadyImported(trip, imports)); });
    const errorEl = errorBox();
    const submitBtn = h('button', { type: 'submit', class: 'btn btn--primary' });
    function picked() {
      return cards.filter(function (c) { return c.box.checked; });
    }
    function update() {
      const n = picked().length;
      submitBtn.textContent = t('footprints.import.importN', { n: n });
      submitBtn.disabled = n === 0;
    }
    function setAll(on) {
      cards.forEach(function (c) { c.box.checked = on; c.sync(); });
      update();
    }
    cards.forEach(function (c) { c.box.addEventListener('change', update); });
    update();

    const form = h(
      'form',
      { class: 'fp-import fp-review', novalidate: true },
      h('p', { class: 'fp-review-lead' }, t('footprints.import.found', { n: ordered.length, format: t('footprints.source.' + format) })),
      h('p', { class: 'muted fp-import-privacy' }, t('footprints.import.reviewPrivacy')),
      h('div', { class: 'fp-review-tools' },
        h('button', { type: 'button', class: 'fp-import-link', 'on:click': function () { setAll(true); } }, t('footprints.import.pickAll')),
        h('button', { type: 'button', class: 'fp-import-link', 'on:click': function () { setAll(false); } }, t('footprints.import.pickNone'))),
      h('ol', { class: 'fp-trip-list' }, cards.map(function (c) { return c.el; })),
      errorEl,
      h('div', { class: 'fp-import-actions' },
        h('button', { type: 'button', class: 'fp-import-link', 'on:click': function () { showRange(file); } }, t('footprints.import.rangeInstead')),
        h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { showPick(file); } }, t('footprints.import.back')),
        submitBtn)
    );
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      uploadTrips(format, picked(), cards, form, submitBtn, errorEl);
    });
    show(form);
  }

  // ---- step 4: upload the picked trips, one import each ----------------------------------
  async function uploadTrips(format, chosen, cards, form, submitBtn, errorEl) {
    if (!chosen.length) return;
    errorEl.hidden = true;
    const guard = sessionGuard();
    const controls = form.querySelectorAll('input, select, button');
    controls.forEach(function (el) { el.disabled = true; });
    const done = [];
    for (let i = 0; i < chosen.length; i++) {
      if (closed) break;
      if (guard.changed()) break; // never upload under another account
      submitBtn.textContent = t('footprints.import.uploadingN', { i: i + 1, n: chosen.length });
      const c = chosen[i];
      const body = { points: apiPoints(c.trip), source: format, visibility: c.vis.value };
      if (c.title.value.trim()) body.title = c.title.value.trim();
      try {
        const res = await ctx.api.post('/footprints/import', body);
        done.push(res);
        c.box.checked = false; // imported: not again on retry
        c.el.classList.add('is-done');
      } catch (err) {
        controls.forEach(function (el) { el.disabled = false; });
        cards.forEach(function (c) { c.sync(); }); // unticked trips' fields stay disabled
        submitBtn.textContent = t('footprints.import.importN', { n: chosen.length - done.length });
        if (done.length) ctx.events.emit('data:changed', { kind: 'footprints' });
        showError(errorEl, (done.length ? t('footprints.import.partly', { n: done.length }) + ' ' : '') + importErrorText(err));
        return;
      }
    }
    if (!done.length) return;
    if (closed || guard.changed()) {
      ctx.events.emit('data:changed', { kind: 'footprints' });
      return;
    }
    showDone(done);
    ctx.ui.toast(done.length === 1
      ? t('footprints.import.doneToast', { title: done[0].import.title })
      : t('footprints.import.doneToastN', { n: done.length }), { type: 'success' });
    deps.onImported(done[0].import, done[0].stats); // the newest trip: the map flies there
  }

  function stat(n, label) {
    return h('div', { class: 'fp-import-stat' }, h('strong', null, String(n)), h('span', null, label));
  }

  function showDone(results) {
    const total = { points: 0, visits: 0, paths: 0 };
    results.forEach(function (r) {
      total.points += r.stats.points;
      total.visits += r.stats.visits;
      total.paths += r.stats.paths;
    });
    const single = results.length === 1 ? results[0] : null;
    show(h(
      'div',
      { class: 'fp-import-done' },
      h('h3', { class: 'fp-import-done-title' }, t('footprints.import.doneTitle')),
      single
        ? h('p', { class: 'fp-import-done-name' }, single.import.title)
        : h('ul', { class: 'fp-import-done-list' }, results.map(function (r) { return h('li', null, r.import.title); })),
      h(
        'div',
        { class: 'fp-import-stats' },
        stat(total.points, t('footprints.import.statPoints')),
        stat(total.visits, t('footprints.import.statVisits')),
        stat(total.paths, t('footprints.import.statPaths'))
      ),
      single && single.stats.skipped ? h('p', { class: 'muted' }, t('footprints.import.skipped', { n: single.stats.skipped })) : null,
      single ? h('p', { class: 'muted' }, t('footprints.import.detected', { format: t('footprints.source.' + single.stats.detected_format) })) : null,
      h('div', { class: 'fp-import-actions' }, h('button', { type: 'button', class: 'btn btn--primary', 'on:click': function () { ctx.ui.closeModal(); } }, t('footprints.import.done')))
    ));
  }

  // ---- fallback: the whole file, or a date range, parsed by the server -------------------
  function showRange(file) {
    stopWorker();
    const titleInput = h('input', { type: 'text', class: 'input', maxlength: 80, placeholder: t('footprints.import.titlePlaceholder') });
    const visSelect = h(
      'select',
      { class: 'select' },
      h('option', { value: 'friends', selected: true }, t('footprints.visibility.friends')),
      h('option', { value: 'private' }, t('footprints.visibility.private'))
    );
    const fromInput = h('input', { type: 'date', class: 'input', 'aria-label': t('footprints.import.rangeFrom') });
    const toInput = h('input', { type: 'date', class: 'input', 'aria-label': t('footprints.import.rangeTo') });
    const errorEl = errorBox();
    const backBtn = h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { showPick(file); } }, t('footprints.import.back'));
    const submitBtn = h('button', { type: 'submit', class: 'btn btn--primary' }, t('footprints.import.submit'));

    const form = h(
      'form',
      { class: 'fp-import', novalidate: true },
      h('p', { class: 'fp-import-chosen' }, t('footprints.import.chosen', { name: file.name })),
      h(
        'div',
        { class: 'field fp-import-range' },
        h('span', { class: 'field-label' }, t('footprints.import.range')),
        h('div', { class: 'fp-import-range-row' }, fromInput, h('span', { 'aria-hidden': 'true' }, '–'), toInput),
        h('span', { class: 'muted fp-import-range-hint' }, t('footprints.import.rangeHint'))
      ),
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('footprints.import.titleLabel')), titleInput),
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('footprints.import.visibility')), visSelect),
      h('p', { class: 'muted fp-import-privacy' }, t('footprints.import.privacy')),
      errorEl,
      h('div', { class: 'fp-import-actions' }, backBtn, submitBtn)
    );

    function setBusy(label) {
      submitBtn.disabled = !!label;
      backBtn.disabled = !!label;
      submitBtn.textContent = label || t('footprints.import.submit');
    }

    async function submit(e) {
      e.preventDefault();
      errorEl.hidden = true;
      const guard = sessionGuard();
      // 'YYYY-MM-DD' strings compare chronologically.
      if (fromInput.value && toInput.value && fromInput.value > toInput.value) return showError(errorEl, t('footprints.import.rangeOrder'));
      let data;
      try {
        setBusy(t('footprints.import.reading'));
        data = await readText(file); // raw text: the server parses JSON / GPX itself
      } catch (err) {
        setBusy(null);
        return showError(errorEl, t('footprints.import.readFailed'));
      }
      if (!/\S/.test(data)) {
        setBusy(null);
        return showError(errorEl, t('footprints.import.emptyFile'));
      }
      // Signed in as someone else while the file was being read: never upload one
      // account's location history into another account.
      if (guard.changed() || closed) {
        setBusy(null);
        return;
      }
      setBusy(t('footprints.import.uploading'));
      try {
        const body = { data: data, filename: file.name, visibility: visSelect.value };
        if (titleInput.value.trim()) body.title = titleInput.value.trim();
        if (fromInput.value) body.date_from = fromInput.value;
        if (toInput.value) body.date_to = toInput.value;
        // The session cookie decides the account; the checks below drop the answer
        // if the user switched accounts while the upload ran.
        const res = await ctx.api.post('/footprints/import', body);
        if (guard.changed() || closed) {
          ctx.events.emit('data:changed', { kind: 'footprints' });
          return;
        }
        showDone([res]);
        ctx.ui.toast(t('footprints.import.doneToast', { title: res.import.title }), { type: 'success' });
        deps.onImported(res.import, res.stats);
      } catch (err) {
        setBusy(null);
        showError(errorEl, importErrorText(err));
      }
    }

    form.addEventListener('submit', submit);
    show(form);
  }

  showPick(null);
  return modal;
}
