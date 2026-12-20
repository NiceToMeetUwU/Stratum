// features/discover/photo.js — the optional photo field of "Add local spot" (spot.js).
// A picked image is drawn onto a canvas and sent as a JPEG of at most PHOTO_MAX_SIDE px:
// small enough to upload, and the canvas drops the file's metadata (an iPhone photo's GPS
// position). Photos only: a GIF or a video becomes its first frame as a still JPEG.

const PHOTO_MAX_SIDE = 1600; // px, longest side after shrinking
const PHOTO_QUALITY = 0.85; // JPEG quality
const PHOTO_MAX_BYTES = 5 * 1024 * 1024; // the server's limit (PLACE_PHOTO_MAX_BYTES)

/** Draw `file` scaled to at most maxSide px on a canvas; resolve a JPEG data: URL. */
function shrinkImage(file) {
  return new Promise(function (resolve, reject) {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = function () {
      const scale = Math.min(1, PHOTO_MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
      const g = canvas.getContext('2d');
      g.fillStyle = '#fff'; // transparent PNGs get a white background in JPEG
      g.fillRect(0, 0, canvas.width, canvas.height);
      g.drawImage(img, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      resolve(canvas.toDataURL('image/jpeg', PHOTO_QUALITY));
    };
    img.onerror = function () {
      URL.revokeObjectURL(url);
      reject(new Error('unreadable image'));
    };
    img.src = url;
  });
}

/**
 * The photo field. Returns {el, value(), busy()}: value() is the JPEG data: URL or null;
 * busy() is true while a picked image is still being shrunk.
 */
export function createPhotoField(ctx) {
  const h = ctx.dom.h;
  const t = ctx.t;
  let dataUrl = null;
  let busy = false;
  let seq = 0; // a newer pick or a removal wins over a slower decode

  const input = h('input', { type: 'file', accept: 'image/*', class: 'discover-photo-input' });
  const img = h('img', { class: 'discover-photo-preview', alt: t('discover.spot.photoPreviewAlt') });
  const status = h('span', { class: 'discover-photo-status', 'aria-live': 'polite' });
  const pickBtn = h('button', { type: 'button', class: 'btn btn--sm', 'on:click': function () { input.click(); } }, t('discover.spot.photoPick'));
  const removeBtn = h('button', { type: 'button', class: 'btn btn--ghost btn--sm', 'on:click': clear }, t('discover.spot.photoRemove'));

  function show(url) {
    dataUrl = url;
    img.hidden = !url;
    removeBtn.hidden = !url;
    if (url) img.src = url;
    else img.removeAttribute('src');
    pickBtn.textContent = t(url ? 'discover.spot.photoChange' : 'discover.spot.photoPick');
  }

  function clear() {
    seq += 1;
    busy = false;
    input.value = '';
    status.textContent = '';
    show(null);
  }

  input.addEventListener('change', function () {
    const file = input.files && input.files[0];
    if (!file) return;
    const mySeq = ++seq;
    busy = true;
    status.textContent = t('discover.spot.photoProcessing');
    shrinkImage(file).then(function (url) {
      if (mySeq !== seq) return;
      busy = false;
      if ((url.length - url.indexOf(',') - 1) * 0.75 > PHOTO_MAX_BYTES) {
        status.textContent = t('discover.spot.photoTooLarge');
        return;
      }
      status.textContent = '';
      show(url);
    }).catch(function () {
      if (mySeq !== seq) return;
      busy = false;
      status.textContent = t('discover.spot.photoUnreadable');
    });
  });

  show(null);
  const el = h('div', { class: 'field discover-photo-field' },
    h('span', { class: 'field-label' }, t('discover.spot.photo')),
    img,
    h('div', { class: 'discover-photo-actions' }, pickBtn, removeBtn, input),
    status,
    h('span', { class: 'discover-photo-hint' }, t('discover.spot.photoHint')));
  return {
    el: el,
    value: function () { return dataUrl; },
    busy: function () { return busy; },
  };
}
