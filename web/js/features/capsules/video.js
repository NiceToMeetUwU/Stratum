// features/capsules/video.js — turn a picked video into the capsule photo, on the device.
// Two results: one still frame as a JPEG (default), or a short looping GIF (opt-in, gif.js).
// Privacy: only pixels drawn onto a canvas leave this module, so the video file's own
// metadata (an iPhone .mov carries the GPS position where it was shot) is never uploaded.

import { buildPalette, createGifWriter, diffFrame, mapPixels } from './gif.js';

const LOAD_TIMEOUT_MS = 15000;
const SEEK_TIMEOUT_MS = 8000;
const PALETTE_SAMPLES = 200000; // pixels sampled across all frames for the palette

/** Error with a code: 'unreadable' (the browser can't decode it), 'tooLarge' or 'cancelled'. */
export function mediaError(code) {
  const err = new Error('video: ' + code);
  err.code = code;
  return err;
}

function wait(ms) {
  return new Promise(function (resolve) { window.setTimeout(resolve, ms); });
}

/** Resolve once the page is visible: right after the photo picker closes (iOS) it may still be
 *  hidden, and a hidden page decodes no video frames. */
function whenVisible() {
  if (!document.hidden) return Promise.resolve();
  return new Promise(function (resolve) {
    function onChange() {
      if (document.hidden) return;
      document.removeEventListener('visibilitychange', onChange);
      resolve();
    }
    document.addEventListener('visibilitychange', onChange);
  });
}

/**
 * Load `file` in a muted, inline <video>; resolve {video, duration, release} once a frame can be drawn.
 * iOS Safari is the picky one: it ignores preload (no frame data until playback or a seek starts)
 * and pauses or refuses muted playback of a video that is not visible in the viewport. So the
 * element sits inside the viewport (2 px in a corner, all but transparent, behind everything),
 * and loading is nudged with play() and a tiny seek as soon as the metadata is in.
 */
async function loadVideo(file) {
  await whenVisible();
  return new Promise(function (resolve, reject) {
    const url = URL.createObjectURL(file);
    const video = document.createElement('video');
    video.muted = true;
    video.defaultMuted = true;
    video.setAttribute('muted', '');
    video.playsInline = true;
    video.setAttribute('playsinline', '');
    video.setAttribute('webkit-playsinline', '');
    video.preload = 'auto';
    video.setAttribute('aria-hidden', 'true');
    video.style.cssText = 'position:fixed;left:0;bottom:0;width:2px;height:2px;opacity:0.01;' +
      'pointer-events:none;z-index:-1';
    document.body.appendChild(video);
    let done = false;
    const timer = window.setTimeout(fail, LOAD_TIMEOUT_MS);

    function release() {
      video.pause();
      video.removeAttribute('src');
      video.load();
      video.remove();
      URL.revokeObjectURL(url);
    }
    function fail() {
      if (done) return;
      done = true;
      window.clearTimeout(timer);
      release();
      reject(mediaError('unreadable'));
    }
    video.addEventListener('error', fail);
    video.addEventListener('loadedmetadata', function () {
      if (done || video.readyState >= 2) return;
      // iOS only fetches frame data once playback or a seek starts: nudge both ways at once.
      try {
        const p = video.play();
        if (p && p.then) p.then(function () { video.pause(); }, function () { /* the seek may still do it */ });
      } catch (err) { /* old browsers throw instead of rejecting */ }
      if (video.currentTime === 0) video.currentTime = 0.001;
    });
    video.addEventListener('loadeddata', function () {
      if (done) return;
      // e.g. HEVC on a desktop browser without the codec: metadata loads, but no picture.
      if (!video.videoWidth || !video.videoHeight) return fail();
      done = true;
      window.clearTimeout(timer);
      video.pause();
      const d = video.duration;
      resolve({ video: video, duration: isFinite(d) && d > 0 ? d : 0, release: release });
    });
    video.src = url;
    video.load();
  });
}

/** Seek and wait until the frame at `time` can be drawn. */
function seekTo(video, time) {
  return new Promise(function (resolve, reject) {
    // Setting currentTime to its current value fires no 'seeked' event.
    if (Math.abs(video.currentTime - time) < 0.001 && video.readyState >= 2) return resolve();
    const timer = window.setTimeout(function () { finish(mediaError('unreadable')); }, SEEK_TIMEOUT_MS);
    function finish(err) {
      window.clearTimeout(timer);
      video.removeEventListener('seeked', onSeeked);
      video.removeEventListener('error', onError);
      if (err) reject(err);
      else resolve();
    }
    function onSeeked() { finish(null); }
    function onError() { finish(mediaError('unreadable')); }
    video.addEventListener('seeked', onSeeked);
    video.addEventListener('error', onError);
    video.currentTime = time;
  });
}

function fit(video, maxSide) {
  const w0 = video.videoWidth;
  const h0 = video.videoHeight;
  const scale = Math.min(1, maxSide / Math.max(w0, h0));
  return { w: Math.max(1, Math.round(w0 * scale)), h: Math.max(1, Math.round(h0 * scale)) };
}

/** One still frame (the middle one) as a JPEG data: URL. */
export async function videoStill(file, maxSide, quality) {
  const loaded = await loadVideo(file);
  try {
    await seekTo(loaded.video, loaded.duration / 2);
    const size = fit(loaded.video, maxSide);
    const canvas = document.createElement('canvas');
    canvas.width = size.w;
    canvas.height = size.h;
    canvas.getContext('2d').drawImage(loaded.video, 0, 0, size.w, size.h);
    return canvas.toDataURL('image/jpeg', quality);
  } finally {
    loaded.release();
  }
}

/**
 * Encode the start of the video as a looping GIF; resolves a Uint8Array.
 * attempts: [{maxSide, fps}, ...] tried in order while the result is over opts.maxBytes.
 * onProgress(fraction 0..1, attemptIndex); isCancelled() is checked between frames.
 */
export async function videoToGif(file, opts, onProgress, isCancelled) {
  const loaded = await loadVideo(file);
  try {
    for (let a = 0; a < opts.attempts.length; a++) {
      try {
        return await encodeAttempt(loaded, opts.attempts[a], opts, function (f) { onProgress(f, a); }, isCancelled);
      } catch (err) {
        if (err.code !== 'tooLarge' || a === opts.attempts.length - 1) throw err;
      }
    }
    throw mediaError('tooLarge');
  } finally {
    loaded.release();
  }
}

async function encodeAttempt(loaded, attempt, opts, onProgress, isCancelled) {
  const video = loaded.video;
  const span = Math.min(loaded.duration || opts.maxSeconds, opts.maxSeconds);
  const count = Math.max(1, Math.floor(span * attempt.fps));
  const size = fit(video, attempt.maxSide);
  const canvas = document.createElement('canvas');
  canvas.width = size.w;
  canvas.height = size.h;
  const g = canvas.getContext('2d', { willReadFrequently: true });

  // 1) Grab the frames (first half of the progress bar).
  const frames = [];
  for (let i = 0; i < count; i++) {
    if (isCancelled()) throw mediaError('cancelled');
    await seekTo(video, i / attempt.fps);
    g.drawImage(video, 0, 0, size.w, size.h);
    frames.push(g.getImageData(0, 0, size.w, size.h).data);
    onProgress(0.5 * (i + 1) / count);
  }

  // 2) One palette for all frames (255 colours + 1 transparent for "unchanged" pixels), then encode.
  const step = Math.max(1, Math.floor(count * size.w * size.h / PALETTE_SAMPLES));
  const palette = buildPalette(frames, 255, step);
  const transparent = palette.colors.length;
  const writer = createGifWriter(size.w, size.h, palette.colors, { transparent: transparent });
  let prev = null;
  for (let i = 0; i < count; i++) {
    if (isCancelled()) throw mediaError('cancelled');
    const indices = mapPixels(frames[i], palette);
    frames[i] = null; // free the RGBA copy
    // Delays in 1/100 s, rounded so that they add up to the real duration.
    const delay = Math.round(100 * (i + 1) / attempt.fps) - Math.round(100 * i / attempt.fps);
    writer.addFrame(prev ? diffFrame(prev, indices, transparent) : indices, delay);
    prev = indices;
    if (writer.size() > opts.maxBytes) throw mediaError('tooLarge');
    onProgress(0.5 + 0.5 * (i + 1) / count);
    await wait(0); // let the page breathe between frames
  }
  return writer.finish();
}
