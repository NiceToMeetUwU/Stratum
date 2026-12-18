// features/footprints/importer.js — "⬆ Import footprints" modal.
//
// Reads the chosen file as text and sends that raw text as the request's `data`
// string. The browser never JSON.parse's / re-stringifies it (a Records.json can
// be tens of MB), and the server auto-detects the format: Google JSON or GPX
// (docs/API.md POST /footprints/import). An optional date range
// (date_from / date_to) imports just one trip of a long timeline.
//
// Size limits: files over MAX_MB are refused here; the server rejects request
// bodies over 100 MB with 413 (JSON-escaping the text adds some overhead).

const MAX_MB = 60;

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

/** deps: { onImported(importObj, stats) } */
export function openImportModal(ctx, deps) {
  const h = ctx.dom.h;
  const t = ctx.t;

  const fileInput = h('input', { type: 'file', class: 'input fp-import-file', accept: '.json,.gpx,application/json,application/gpx+xml', required: true });
  const titleInput = h('input', { type: 'text', class: 'input', maxlength: 80, placeholder: t('footprints.import.titlePlaceholder') });
  const visSelect = h(
    'select',
    { class: 'select' },
    h('option', { value: 'friends', selected: true }, t('footprints.visibility.friends')),
    h('option', { value: 'private' }, t('footprints.visibility.private'))
  );
  // Optional date range: pick one trip out of a multi-year timeline export.
  const fromInput = h('input', { type: 'date', class: 'input', 'aria-label': t('footprints.import.rangeFrom') });
  const toInput = h('input', { type: 'date', class: 'input', 'aria-label': t('footprints.import.rangeTo') });
  const rangeField = h(
    'div',
    { class: 'field fp-import-range' },
    h('span', { class: 'field-label' }, t('footprints.import.range')),
    h('div', { class: 'fp-import-range-row' }, fromInput, h('span', { 'aria-hidden': 'true' }, '–'), toInput),
    h('span', { class: 'muted fp-import-range-hint' }, t('footprints.import.rangeHint'))
  );
  const errorEl = h('p', { class: 'fp-import-error', role: 'alert', hidden: true });
  const cancelBtn = h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { ctx.ui.closeModal(); } }, t('core.cancel'));
  const submitBtn = h('button', { type: 'submit', class: 'btn btn--primary' }, t('footprints.import.submit'));

  const guide = h(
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

  const form = h(
    'form',
    { class: 'fp-import', novalidate: true },
    guide,
    h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('footprints.import.file')), fileInput),
    rangeField,
    h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('footprints.import.titleLabel')), titleInput),
    h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('footprints.import.visibility')), visSelect),
    h('p', { class: 'muted fp-import-privacy' }, t('footprints.import.privacy')),
    errorEl,
    h('div', { class: 'fp-import-actions' }, cancelBtn, submitBtn)
  );

  const modal = ctx.ui.openModal({ title: t('footprints.import.title'), content: form });

  function showError(msg) {
    errorEl.textContent = msg;
    errorEl.hidden = false;
    ctx.ui.toast(msg, { type: 'error' });
  }

  function setBusy(label) {
    submitBtn.disabled = !!label;
    cancelBtn.disabled = !!label;
    fileInput.disabled = !!label;
    submitBtn.textContent = label || t('footprints.import.submit');
  }

  function stat(n, label) {
    return h('div', { class: 'fp-import-stat' }, h('strong', null, String(n)), h('span', null, label));
  }

  function showDone(imp, stats) {
    ctx.dom.clear(modal.body);
    modal.body.appendChild(h(
      'div',
      { class: 'fp-import-done' },
      h('h3', { class: 'fp-import-done-title' }, t('footprints.import.doneTitle')),
      h('p', { class: 'fp-import-done-name' }, imp.title),
      h(
        'div',
        { class: 'fp-import-stats' },
        stat(stats.points, t('footprints.import.statPoints')),
        stat(stats.visits, t('footprints.import.statVisits')),
        stat(stats.paths, t('footprints.import.statPaths'))
      ),
      stats.skipped ? h('p', { class: 'muted' }, t('footprints.import.skipped', { n: stats.skipped })) : null,
      h('p', { class: 'muted' }, t('footprints.import.detected', { format: t('footprints.source.' + stats.detected_format) })),
      h('div', { class: 'fp-import-actions' }, h('button', { type: 'button', class: 'btn btn--primary', 'on:click': function () { ctx.ui.closeModal(); } }, t('footprints.import.done')))
    ));
  }

  async function submit(e) {
    e.preventDefault();
    errorEl.hidden = true;
    const session = ctx.store.get();
    const accountId = session.me ? session.me.id : null; // the account that pressed Import
    function accountChanged() {
      const now = ctx.store.get().me;
      return (now ? now.id : null) !== accountId;
    }
    const file = fileInput.files && fileInput.files[0];
    if (!file) return showError(t('footprints.import.noFile'));
    if (file.size > MAX_MB * 1024 * 1024) return showError(t('footprints.import.tooLarge', { mb: MAX_MB }));
    // 'YYYY-MM-DD' strings compare chronologically.
    if (fromInput.value && toInput.value && fromInput.value > toInput.value) return showError(t('footprints.import.rangeOrder'));

    // The server's 400 explanations (parsers.py) are English: show them as-is in
    // English and a translated summary in other languages.
    function importErrorText(err) {
      if (err.status === 0) return t('core.error.network');
      if (err.status === 413) return t('footprints.import.serverTooLarge');
      if (err.status === 400 && ctx.i18n.getLang() !== 'en') return t('footprints.import.rejected');
      return t('footprints.import.failed', { msg: err.detail || err.message });
    }

    let data;
    try {
      setBusy(t('footprints.import.reading'));
      data = await readText(file); // raw text: the server parses JSON / GPX itself
    } catch (err) {
      setBusy(null);
      return showError(t('footprints.import.readFailed'));
    }
    if (!/\S/.test(data)) {
      setBusy(null);
      return showError(t('footprints.import.emptyFile'));
    }
    // Signed in as someone else while the file was being read: never upload one
    // account's location history under another account's token.
    if (accountChanged()) {
      setBusy(null);
      return;
    }
    setBusy(t('footprints.import.uploading'));
    try {
      const body = { data: data, filename: file.name, visibility: visSelect.value };
      if (titleInput.value.trim()) body.title = titleInput.value.trim();
      if (fromInput.value) body.date_from = fromInput.value;
      if (toInput.value) body.date_to = toInput.value;
      // The session cookie decides the account; accountChanged() below drops the answer
      // if the user switched accounts while the upload ran.
      const res = await ctx.api.post('/footprints/import', body);
      if (accountChanged()) {
        // Signed in as someone else meanwhile: the import belongs to the old account.
        ctx.events.emit('data:changed', { kind: 'footprints' });
        return;
      }
      showDone(res.import, res.stats);
      ctx.ui.toast(t('footprints.import.doneToast', { title: res.import.title }), { type: 'success' });
      deps.onImported(res.import, res.stats);
    } catch (err) {
      setBusy(null);
      showError(importErrorText(err));
    }
  }

  form.addEventListener('submit', submit);
  return modal;
}
