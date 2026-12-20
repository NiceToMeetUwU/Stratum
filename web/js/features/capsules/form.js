// features/capsules/form.js — the "✍️ Leave a capsule" form (POST /capsules).
// Rendered in a panel (not a modal) so the live unlock-radius preview on the map
// stays visible and the map stays clickable for map.startPick().
//
// Open time: quick presets (in 1 hour, tomorrow 9:00, in 1 week / month / year) or a
// custom date & time (datetime-local, min = now). Relative presets are resolved at
// submit time and sent as an ISO UTC string; the server rejects times not in the future.

import {
  OPEN_PRESETS, PANEL_IDS, formatOpenAt, isDesktop, parseLocalInputValue, presetOpenAt, toLocalInputValue,
} from './util.js';
import { pinIcon } from './markers.js';
import { mediaError, videoStill, videoToGif } from './video.js';

const TITLE_MAX = 80;
const BODY_MAX = 2000;
const PLACE_MAX = 80;
const RADIUS = { min: 50, max: 1000, step: 10, initial: 150 };
const PREVIEW_LAYER = 'capsules.preview';

const PHOTO_MAX_SIDE = 1600; // px, longest side after shrinking
const PHOTO_QUALITY = 0.85; // JPEG quality
const PHOTO_MAX_BYTES = 5 * 1024 * 1024; // server limit (CAPSULE_PHOTO_MAX_BYTES)
// Video → GIF ("Make it a GIF"): the first 6 s; a second, smaller try if the first is over 5 MB.
const GIF_OPTIONS = {
  maxSeconds: 6,
  attempts: [{ maxSide: 360, fps: 10 }, { maxSide: 240, fps: 6 }],
  maxBytes: PHOTO_MAX_BYTES,
};

/** Resolve the data: URL of a Blob or File. */
function readAsDataUrl(blob) {
  return new Promise(function (resolve, reject) {
    const reader = new FileReader();
    reader.onload = function () { resolve(reader.result); };
    reader.onerror = function () { reject(reader.error || new Error('unreadable file')); };
    reader.readAsDataURL(blob);
  });
}

const VIDEO_EXT = /\.(mov|mp4|m4v|3gp|3g2|webm|mkv|avi|mts|m2ts|qt)$/i;
const IMAGE_EXT = /\.(jpe?g|png|webp|gif|heic|heif|avif|bmp)$/i;

/** 'video', 'image' or '' for a picked file. Some pickers (Android, Windows) leave file.type
 *  empty, so the extension decides then; `videoOnly` inputs (accept="video/*") always give a video. */
function mediaKind(file, videoOnly) {
  const type = file.type || '';
  if (/^video\//.test(type)) return 'video';
  if (/^image\//.test(type)) return 'image';
  const name = file.name || '';
  if (videoOnly || VIDEO_EXT.test(name)) return 'video';
  if (IMAGE_EXT.test(name)) return 'image';
  return '';
}

/** Decoded size in bytes of a base64 data: URL. */
function dataUrlBytes(dataUrl) {
  return (dataUrl.length - dataUrl.indexOf(',') - 1) * 0.75;
}

/** Draw `file` scaled to at most maxSide px on a canvas; resolve a JPEG data: URL. */
function shrinkImage(file, maxSide, quality) {
  return new Promise(function (resolve, reject) {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = function () {
      const w0 = img.naturalWidth;
      const h0 = img.naturalHeight;
      const scale = Math.min(1, maxSide / Math.max(w0, h0));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(w0 * scale));
      canvas.height = Math.max(1, Math.round(h0 * scale));
      const g = canvas.getContext('2d');
      g.fillStyle = '#fff'; // transparent PNGs get a white background in JPEG
      g.fillRect(0, 0, canvas.width, canvas.height);
      g.drawImage(img, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      resolve(canvas.toDataURL('image/jpeg', quality));
    };
    img.onerror = function () {
      URL.revokeObjectURL(url);
      reject(new Error('unreadable image'));
    };
    img.src = url;
  });
}

export function createForm(feature) {
  const ctx = feature.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;
  const previewLayer = ctx.map.layer(PREVIEW_LAYER);

  // Draft of the open form: {location, picked, radius, visibility, openPreset, refs}; null when closed.
  let draft = null;

  // ---- map preview -------------------------------------------------------

  function drawPreview() {
    previewLayer.clearLayers();
    if (!draft) return;
    const ll = [draft.location.lat, draft.location.lng];
    L.circle(ll, {
      radius: draft.radius,
      className: 'capsule-radius capsule-radius--preview',
      weight: 2,
      fillOpacity: 0.12,
      interactive: false,
    }).addTo(previewLayer);
    L.marker(ll, {
      icon: pinIcon('capsule-marker--preview', '<span class="capsule-pin-glyph">✍️</span>'),
      interactive: false,
      keyboard: false,
      zIndexOffset: 900,
    }).addTo(previewLayer);
    if (!ctx.map.leaflet.hasLayer(previewLayer)) previewLayer.addTo(ctx.map.leaflet);
  }

  /** Frame the preview circle in the part of the map not covered by the panel. */
  function fitPreview() {
    if (!draft || !ctx.map.leaflet) return;
    const bounds = L.latLng(draft.location.lat, draft.location.lng).toBounds(draft.radius * 2.4);
    const padBottomRight = isDesktop() ? [460, 40] : [20, Math.round(window.innerHeight * 0.6)];
    ctx.map.leaflet.fitBounds(bounds, { paddingTopLeft: [20, 110], paddingBottomRight: padBottomRight, maxZoom: 17 });
  }

  function clearPreview() {
    previewLayer.clearLayers();
    previewLayer.remove();
  }

  // ---- form fields -------------------------------------------------------

  function field(label, control, hint) {
    return h('label', { class: 'field' },
      h('span', { class: 'field-label' }, label),
      control,
      hint ? h('span', { class: 'capsule-form-hint' }, hint) : null);
  }

  function counted(control, max) {
    const counter = h('span', { class: 'capsule-form-counter' }, t('capsules.form.counter', { n: 0, max: max }));
    control.addEventListener('input', function () {
      counter.textContent = t('capsules.form.counter', { n: control.value.length, max: max });
    });
    return h('div', { class: 'capsule-form-counted' }, control, counter);
  }

  function visibilityControl() {
    const options = [
      ['friends', t('capsules.visibility.friends')],
      ['public', t('capsules.visibility.public')],
      ['private', t('capsules.visibility.private')],
    ];
    const hint = h('span', { class: 'capsule-form-hint capsule-form-vis-hint', 'aria-live': 'polite' });
    const buttons = options.map(function (opt) {
      return h('button', {
        type: 'button',
        class: 'segmented-btn',
        role: 'radio',
        dataset: { value: opt[0] },
        'on:click': function () { setVisibility(opt[0]); },
      }, opt[1]);
    });
    function setVisibility(value) {
      if (draft) draft.visibility = value;
      buttons.forEach(function (b) {
        const on = b.dataset.value === value;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-checked', on ? 'true' : 'false');
      });
      hint.textContent = t('capsules.form.visHint.' + value);
    }
    setVisibility('friends');
    return h('div', { class: 'capsule-form-vis-wrap' },
      h('div', { class: 'segmented capsule-form-vis', role: 'radiogroup', 'aria-label': t('capsules.form.fieldVisibility') }, buttons),
      hint);
  }

  function radiusControl() {
    const label = h('span', { class: 'field-label' }, t('capsules.form.fieldRadius', { radius: RADIUS.initial }));
    const input = h('input', {
      type: 'range',
      class: 'capsule-range',
      min: RADIUS.min,
      max: RADIUS.max,
      step: RADIUS.step,
      value: String(RADIUS.initial),
      'aria-label': t('capsules.form.fieldRadius', { radius: RADIUS.initial }),
    });
    input.addEventListener('input', function () {
      const r = Number(input.value);
      label.textContent = t('capsules.form.fieldRadius', { radius: r });
      input.setAttribute('aria-label', label.textContent);
      if (draft) {
        draft.radius = r;
        drawPreview();
      }
    });
    input.addEventListener('change', fitPreview);
    return h('div', { class: 'field' }, label, input, h('span', { class: 'capsule-form-hint' }, t('capsules.form.radiusHint')));
  }

  /** "When can it be opened?": preset chips + a datetime-local for a custom moment. */
  function openAtControl() {
    const custom = h('input', {
      type: 'datetime-local',
      class: 'input capsule-openat-custom',
      'aria-label': t('capsules.form.openAtCustomLabel'),
    });
    custom.hidden = true;
    const preview = h('span', { class: 'capsule-form-hint capsule-openat-preview', 'aria-live': 'polite' });
    const chips = OPEN_PRESETS.map(function (preset) {
      return h('button', {
        type: 'button',
        class: 'capsule-openat-chip',
        role: 'radio',
        dataset: { preset: preset },
        'on:click': function () { select(preset, true); },
      }, t('capsules.form.openAt.' + preset));
    });
    const group = h('div', {
      class: 'capsule-openat-presets',
      role: 'radiogroup',
      'aria-label': t('capsules.form.fieldOpenAt'),
    }, chips);

    function refreshMin() {
      custom.min = toLocalInputValue(new Date());
    }

    function select(preset, byUser) {
      if (draft) draft.openPreset = preset;
      chips.forEach(function (b) {
        const on = b.dataset.preset === preset;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-checked', on ? 'true' : 'false');
        b.tabIndex = on ? 0 : -1;
      });
      custom.hidden = preset !== 'custom';
      if (preset === 'custom') {
        refreshMin();
        if (!custom.value) custom.value = toLocalInputValue(presetOpenAt('morning', new Date()));
        if (byUser) custom.focus();
      }
      renderPreview();
    }

    /** Arrow keys move between chips, like a native radio group. */
    group.addEventListener('keydown', function (e) {
      const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
      if (!step || !draft) return;
      e.preventDefault();
      const i = OPEN_PRESETS.indexOf(draft.openPreset);
      const next = OPEN_PRESETS[(i + step + OPEN_PRESETS.length) % OPEN_PRESETS.length];
      select(next, false);
      chips[OPEN_PRESETS.indexOf(next)].focus();
    });

    function renderPreview() {
      const preset = draft ? draft.openPreset : 'none';
      const at = resolve();
      preview.classList.remove('is-error');
      if (preset === 'none') {
        preview.textContent = t('capsules.form.openAtNone');
      } else if (!at) {
        preview.textContent = t('capsules.form.openAtPick');
      } else if (at.getTime() <= Date.now()) {
        preview.textContent = t('capsules.form.openAtPast');
        preview.classList.add('is-error');
      } else {
        const iso = at.toISOString();
        preview.textContent = t('capsules.form.openAtPreview', { date: formatOpenAt(ctx, iso), relative: ui.timeAgo(iso) });
      }
    }

    /** The chosen opening moment as a Date, or null (no time lock, or custom not filled in). */
    function resolve() {
      const preset = draft ? draft.openPreset : 'none';
      if (preset === 'custom') return parseLocalInputValue(custom.value);
      return presetOpenAt(preset, new Date());
    }

    custom.addEventListener('focus', refreshMin);
    custom.addEventListener('input', renderPreview);
    custom.addEventListener('change', renderPreview);

    const el = h('div', { class: 'field capsule-openat' },
      h('span', { class: 'field-label' }, t('capsules.form.fieldOpenAt')),
      group, custom, preview);
    return {
      el: el,
      init: function () { select('none', false); },
      resolve: resolve,
      renderPreview: renderPreview,
      focusCustom: function () { custom.focus(); },
    };
  }

  /**
   * Optional photo, stored in draft.photo as a data: URL:
   * - a still image is shrunk to PHOTO_MAX_SIDE px JPEG on a canvas, which also drops EXIF (GPS);
   * - an animated GIF is sent as it is, so it keeps moving (the server strips its metadata blocks);
   * - a video gives its middle frame as a JPEG, or with "Make it a GIF" a short GIF (video.js).
   *   Only canvas pixels are used, so the video's metadata (GPS in an iPhone .mov) stays on the device.
   * "GIF from a video" (everyone) picks a video, on a phone from the photo library, and turns it
   * into a GIF straight away; on a touch device, "Record a GIF" opens the camera in video mode
   * (capture) and does the same. Both come with "Make it a GIF" ticked (unticking gives the still).
   */
  function photoControl() {
    const input = h('input', { type: 'file', accept: 'image/*,video/*', class: 'capsule-photo-input' });
    const img = h('img', { class: 'capsule-photo-preview-img', alt: t('capsules.form.photoPreviewAlt') });
    const status = h('span', { class: 'capsule-form-hint', 'aria-live': 'polite' });
    const pickBtn = h('button', { type: 'button', class: 'btn btn--sm', 'on:click': function () { input.click(); } }, t('capsules.form.photoPick'));
    // Camera capture only makes sense on phones and tablets; desktops pick a video and tick the box.
    const canRecord = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
    const recordInput = h('input', { type: 'file', accept: 'video/*', capture: 'environment', class: 'capsule-photo-input' });
    const recordBtn = h('button', { type: 'button', class: 'btn btn--sm capsule-record-btn', 'on:click': function () { recordInput.click(); } }, t('capsules.form.recordGif'));
    recordBtn.hidden = !canRecord;
    // No capture attribute: phones offer the photo library (and the camera) for an existing clip.
    const videoInput = h('input', { type: 'file', accept: 'video/*', class: 'capsule-photo-input' });
    const videoGifBtn = h('button', { type: 'button', class: 'btn btn--sm capsule-video-gif-btn', 'on:click': function () { videoInput.click(); } }, t('capsules.form.videoGif'));
    const removeBtn = h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': clear }, t('capsules.form.photoRemove'));
    const preview = h('div', { class: 'capsule-photo-preview' }, img);
    const gifCheck = h('input', { type: 'checkbox', class: 'capsule-gif-check' });
    const gifToggle = h('label', { class: 'capsule-gif-toggle' }, gifCheck, h('span', null, t('capsules.form.makeGif')));
    let seq = 0; // a newer pick, a toggle, a removal or closing the form wins over a slower decode
    let video = null; // the picked video file, kept so that toggling "Make it a GIF" redoes it

    function show(dataUrl) {
      const has = !!dataUrl;
      if (draft) draft.photo = dataUrl || null;
      preview.hidden = !has;
      removeBtn.hidden = !has;
      if (has) img.src = dataUrl;
      else img.removeAttribute('src');
      pickBtn.textContent = t(has ? 'capsules.form.photoChange' : 'capsules.form.photoPick');
    }

    function setVideo(file) {
      video = file;
      gifToggle.hidden = !file;
      if (!file) gifCheck.checked = false;
    }

    function clear() {
      seq += 1;
      if (draft) draft.photoBusy = false;
      setVideo(null);
      input.value = '';
      recordInput.value = '';
      videoInput.value = '';
      status.textContent = '';
      show(null);
    }

    function errorMessage(err, isVideo) {
      if (err && err.code === 'tooLarge') return t(isVideo ? 'capsules.form.gifTooLarge' : 'capsules.form.photoTooLarge');
      return t(isVideo ? 'capsules.form.videoUnreadable' : 'capsules.form.photoUnreadable');
    }

    async function load(file, videoOnly) {
      const mySeq = ++seq;
      const myDraft = draft;
      function stale() { return mySeq !== seq || draft !== myDraft; }
      if (!myDraft) return;
      myDraft.photoBusy = false; // an older pick still running is cancelled by the seq bump
      const kind = mediaKind(file, videoOnly);
      const isVideo = kind === 'video';
      setVideo(isVideo ? file : null);
      show(null); // the old picture is not what will be sent any more
      if (!kind) {
        status.textContent = t('capsules.form.photoUnreadable');
        return;
      }
      const makeGif = isVideo && gifCheck.checked;
      myDraft.photoBusy = true;
      status.textContent = t(makeGif ? 'capsules.form.gifProgress' : 'capsules.form.photoProcessing', { pct: 0 });
      try {
        let dataUrl;
        if (file.type === 'image/gif' || (!file.type && /\.gif$/i.test(file.name || ''))) {
          if (file.size > PHOTO_MAX_BYTES) throw mediaError('tooLarge');
          dataUrl = await readAsDataUrl(file); // as is, so an animation keeps moving
        } else if (makeGif) {
          const bytes = await videoToGif(file, GIF_OPTIONS, function (fraction, attempt) {
            if (stale()) return;
            const key = attempt ? 'capsules.form.gifRetry' : 'capsules.form.gifProgress';
            status.textContent = t(key, { pct: Math.round(fraction * 100) });
          }, stale);
          dataUrl = await readAsDataUrl(new Blob([bytes], { type: 'image/gif' }));
        } else if (isVideo) {
          dataUrl = await videoStill(file, PHOTO_MAX_SIDE, PHOTO_QUALITY);
        } else {
          dataUrl = await shrinkImage(file, PHOTO_MAX_SIDE, PHOTO_QUALITY);
        }
        if (stale()) return;
        myDraft.photoBusy = false;
        if (dataUrlBytes(dataUrl) > PHOTO_MAX_BYTES) {
          status.textContent = errorMessage(mediaError('tooLarge'), makeGif);
          return;
        }
        status.textContent = '';
        show(dataUrl);
      } catch (err) {
        if (stale()) return;
        myDraft.photoBusy = false;
        status.textContent = errorMessage(err, isVideo);
      }
    }

    input.addEventListener('change', function () {
      const file = input.files && input.files[0];
      if (!file) return;
      gifCheck.checked = false; // "Make it a GIF" starts unticked for every new video
      load(file);
    });
    // A recorded clip, or one picked with "GIF from a video", is meant to be a GIF.
    [recordInput, videoInput].forEach(function (gifInput) {
      gifInput.addEventListener('change', function () {
        const file = gifInput.files && gifInput.files[0];
        if (!file) return;
        gifCheck.checked = true;
        load(file, true);
      });
    });
    gifCheck.addEventListener('change', function () {
      if (video) load(video, true);
    });
    setVideo(null);
    show(null);
    return h('div', { class: 'field capsule-form-photo' },
      h('span', { class: 'field-label' }, t('capsules.form.fieldPhoto')),
      preview,
      h('div', { class: 'capsule-form-photo-actions' }, pickBtn, videoGifBtn, recordBtn, removeBtn, input, videoInput, recordInput),
      gifToggle,
      status,
      h('span', { class: 'capsule-form-hint' }, t(canRecord ? 'capsules.form.photoHintRecord' : 'capsules.form.photoHint')));
  }

  function locationControl() {
    const text = h('span', { class: 'capsule-form-loc-text' });
    const coords = h('span', { class: 'capsule-form-loc-coords' });
    const resetBtn = h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': useCurrentPosition }, t('capsules.form.useCurrent'));
    const pickBtn = h('button', { type: 'button', class: 'btn btn--sm', 'on:click': pickOnMap }, t('capsules.form.pick'));
    const el = h('div', { class: 'field capsule-form-loc' },
      h('span', { class: 'field-label' }, t('capsules.form.fieldLocation')),
      h('div', { class: 'capsule-form-loc-row' }, h('div', { class: 'capsule-form-loc-info' }, text, coords), h('div', { class: 'capsule-form-loc-actions' }, resetBtn, pickBtn)));
    return {
      el: el,
      render: function () {
        text.textContent = t(draft.picked ? 'capsules.form.locPicked' : 'capsules.form.locCurrent');
        coords.textContent = draft.location.lat.toFixed(5) + ', ' + draft.location.lng.toFixed(5);
        resetBtn.hidden = !draft.picked;
      },
    };
  }

  // ---- open / close ------------------------------------------------------

  function open() {
    const s = ctx.store.get();
    if (!s.me) return ui.toast(t('capsules.signInFirst'), { type: 'warning' });
    if (!s.position) return ui.toast(t('capsules.form.noPosition'), { type: 'warning' });

    draft = {
      location: { lat: s.position.lat, lng: s.position.lng },
      picked: false,
      radius: RADIUS.initial,
      visibility: 'friends',
      openPreset: 'none',
      photo: null, // data: URL of the shrunk JPEG or of the GIF, or null
      photoBusy: false, // a photo, GIF or video is still being prepared
    };
    const refs = buildForm(s);
    draft.refs = refs;
    refs.openAt.init();
    const myDraft = draft;
    ui.openPanel({
      id: PANEL_IDS.create,
      title: t('capsules.form.title'),
      content: refs.form,
      onClose: function () {
        // Don't leave map pick mode (banner, pickingLocation) running without a form.
        if (myDraft.picking) ctx.map.cancelPick();
        if (draft === myDraft) draft = null;
        clearPreview();
      },
    });
    refs.location.render();
    drawPreview();
    fitPreview();
    // Only with a mouse: on a touch screen it pops the keyboard up over the form before it has been read.
    if (window.matchMedia && window.matchMedia('(pointer: fine)').matches) {
      window.setTimeout(function () { refs.title.focus({ preventScroll: true }); }, 50);
    }
  }

  function buildForm(s) {
    const refs = {};
    refs.title = h('input', { type: 'text', class: 'input', maxlength: TITLE_MAX, required: true, placeholder: t('capsules.form.titlePlaceholder') });
    refs.body = h('textarea', { class: 'textarea capsule-form-body', maxlength: BODY_MAX, required: true, rows: 6, placeholder: t('capsules.form.bodyPlaceholder') });
    refs.place = h('input', {
      type: 'text', class: 'input', maxlength: PLACE_MAX,
      value: (s.context && s.context.area_label) || '',
      placeholder: t('capsules.form.placePlaceholder'),
    });
    // Once the user types a label, stop auto-filling it from the location.
    refs.place.addEventListener('input', function () { if (draft) draft.placeEdited = true; });
    refs.openAt = openAtControl();
    refs.location = locationControl();
    refs.submit = h('button', { type: 'submit', class: 'btn btn--primary btn--block' }, t('capsules.form.submit'));
    refs.form = h('form', { class: 'capsule-form', novalidate: true },
      h('p', { class: 'capsule-form-intro' }, t('capsules.form.intro')),
      field(t('capsules.form.fieldTitle'), counted(refs.title, TITLE_MAX)),
      field(t('capsules.form.fieldBody'), counted(refs.body, BODY_MAX)),
      field(t('capsules.form.fieldPlace'), refs.place),
      photoControl(),
      refs.location.el,
      radiusControl(),
      h('div', { class: 'field' }, h('span', { class: 'field-label' }, t('capsules.form.fieldVisibility')), visibilityControl()),
      refs.openAt.el,
      refs.submit);
    refs.form.addEventListener('submit', function (e) {
      e.preventDefault();
      submit();
    });
    return refs;
  }

  // ---- location ------------------------------------------------------------

  function setLocation(lat, lng, picked) {
    if (!draft) return;
    draft.location = { lat: lat, lng: lng };
    draft.picked = picked;
    draft.refs.location.render();
    drawPreview();
    refreshPlaceLabel();
  }

  /** Keep the place label in step with the location until the user types their own. */
  function refreshPlaceLabel() {
    const myDraft = draft;
    if (!myDraft || myDraft.placeEdited) return;
    const loc = myDraft.location;
    ctx.api.get('/areas/label', { lat: loc.lat, lng: loc.lng })
      .then(function (res) {
        if (draft === myDraft && !myDraft.placeEdited && myDraft.location === loc) myDraft.refs.place.value = res.area_label;
      })
      .catch(function () { /* label is only a default; the server fills one in if empty */ });
  }

  function useCurrentPosition() {
    const pos = feature.position();
    if (!pos) return;
    setLocation(pos.lat, pos.lng, false);
    fitPreview();
  }

  async function pickOnMap() {
    const myDraft = draft;
    if (!myDraft) return;
    myDraft.picking = true; // lets onClose cancel a pick this form started
    const picked = await ctx.map.startPick(t('capsules.form.pickPrompt'));
    myDraft.picking = false;
    if (!picked || draft !== myDraft) return; // cancelled, or the form was closed meanwhile
    setLocation(picked.lat, picked.lng, true);
    fitPreview();
  }

  /** Follow the user while the form is open, unless a spot was picked on the map. */
  function onPositionChanged(e) {
    if (draft && !draft.picked && e && typeof e.lat === 'number') setLocation(e.lat, e.lng, false);
  }

  // ---- submit --------------------------------------------------------------

  /** Toast text for a failed POST; null keeps the server's own message (422). */
  function submitErrorMessage(err, withPhoto) {
    if (err.status === 422) return null;
    if (withPhoto && err.status === 503) return t('capsules.form.photoUnavailable');
    if (withPhoto && err.status === 502) return t('capsules.form.photoUploadFailed');
    return t('capsules.form.failed');
  }

  async function submit() {
    if (!draft) return;
    const refs = draft.refs;
    const title = refs.title.value.trim();
    const body = refs.body.value.trim();
    if (!title || !body) {
      ui.toast(t('capsules.form.required'), { type: 'warning' });
      (title ? refs.body : refs.title).focus();
      return;
    }
    if (draft.photoBusy) {
      ui.toast(t('capsules.form.photoBusy'), { type: 'warning' });
      return;
    }
    const preset = draft.openPreset;
    const openAt = refs.openAt.resolve();
    if (preset === 'custom' && !openAt) {
      ui.toast(t('capsules.form.openAtPick'), { type: 'warning' });
      refs.openAt.focusCustom();
      return;
    }
    if (openAt && openAt.getTime() <= Date.now()) {
      ui.toast(t('capsules.form.openAtPast'), { type: 'warning' });
      refs.openAt.renderPreview();
      refs.openAt.focusCustom();
      return;
    }
    const payload = {
      title: title,
      body: body,
      lat: draft.location.lat,
      lng: draft.location.lng,
      place_label: refs.place.value.trim() || null,
      unlock_radius_m: draft.radius,
      visibility: draft.visibility,
      open_at: openAt ? openAt.toISOString() : null, // ISO UTC, e.g. "2027-03-14T11:00:00.000Z"
    };
    if (draft.photo) payload.photo = { data: draft.photo }; // data: URL, the server accepts it as is
    // The account and form this submit belongs to. An account switch closes the form
    // (session:changed), and the user may close it or open a new one while the POST runs.
    const myDraft = draft;
    const s = ctx.store.get();
    const accountId = s.me ? s.me.id : null;
    function superseded() {
      const me = ctx.store.get().me;
      return !me || me.id !== accountId;
    }
    refs.submit.disabled = true;
    refs.submit.textContent = t('capsules.form.submitting');
    try {
      const res = await ctx.api.post('/capsules', payload);
      // Signed in as someone else meanwhile: the capsule belongs to the old account, and
      // session:changed already reloaded the new account's capsules. Drop the response.
      if (superseded()) return;
      ui.toast(t('capsules.form.created', { title: res.capsule.title }), { type: 'success', icon: '💌' });
      feature.notifyChanged();
      // Form closed (or replaced by a new draft) meanwhile: leave the current panel alone.
      if (draft !== myDraft) return;
      ui.closePanel(PANEL_IDS.create);
      feature.openCapsule(res.capsule.id);
    } catch (err) {
      if (superseded() || draft !== myDraft) return; // nobody is looking at this form any more
      ui.toastError(err, submitErrorMessage(err, !!payload.photo));
      refs.submit.disabled = false;
      refs.submit.textContent = t('capsules.form.submit');
    }
  }

  return {
    open: open,
    close: function () { ui.closePanel(PANEL_IDS.create); },
    onPositionChanged: onPositionChanged,
  };
}
