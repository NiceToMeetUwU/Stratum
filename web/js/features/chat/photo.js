// features/chat/photo.js — turn a picked image into the JPEG a pop-up chat message carries.
// The image is drawn onto a canvas, so only its pixels leave the device: the file's own
// metadata (EXIF with the GPS position where it was taken) is never uploaded. The server
// strips JPEG metadata again anyway (backend chat/photos.py).

const MAX_BYTES = 3 * 1024 * 1024; // server limit (CHAT_PHOTO_MAX_BYTES)
// Tried in order until the JPEG fits: most phone photos are well under 1 MB at the first.
const ATTEMPTS = [{ maxSide: 1600, quality: 0.85 }, { maxSide: 1200, quality: 0.75 }, { maxSide: 900, quality: 0.7 }];

function loadImage(file) {
  return new Promise(function (resolve, reject) {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = function () {
      URL.revokeObjectURL(url);
      if (!img.naturalWidth || !img.naturalHeight) reject(new Error('unreadable image'));
      else resolve(img);
    };
    img.onerror = function () {
      URL.revokeObjectURL(url);
      reject(new Error('unreadable image'));
    };
    img.src = url;
  });
}

function draw(img, maxSide, quality) {
  const scale = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
  const g = canvas.getContext('2d');
  g.fillStyle = '#fff'; // a transparent PNG gets a white background in JPEG
  g.fillRect(0, 0, canvas.width, canvas.height);
  g.drawImage(img, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL('image/jpeg', quality);
}

function dataUrlBytes(dataUrl) {
  return (dataUrl.length - dataUrl.indexOf(',') - 1) * 0.75;
}

/** Resolve a JPEG data: URL of `file`, shrunk to fit the server limit; rejects if the
 *  browser can't decode the image. */
export async function photoToJpeg(file) {
  const img = await loadImage(file);
  let dataUrl = '';
  for (let i = 0; i < ATTEMPTS.length; i++) {
    dataUrl = draw(img, ATTEMPTS[i].maxSide, ATTEMPTS[i].quality);
    if (dataUrlBytes(dataUrl) <= MAX_BYTES) return dataUrl;
  }
  throw new Error('photo too large');
}
