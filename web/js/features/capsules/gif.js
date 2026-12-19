// features/capsules/gif.js — a small animated GIF (GIF89a) encoder, written for this app.
// Pure functions only (no DOM, no globals), so it also runs outside a browser for tests:
//   buildPalette(frames, maxColors, step)  median cut over a 15-bit RGB histogram of sampled pixels
//   mapPixels(rgba, palette)               RGBA pixels → palette indices (nearest colour, cached per 15-bit RGB)
//   diffFrame(prev, cur, transparent)      pixels unchanged since the previous frame become transparent
//   lzwEncode(indices, minCodeSize)        GIF-flavoured LZW (variable code width up to 12 bits)
//   createGifWriter(w, h, colors, opts)    header, global colour table, NETSCAPE2.0 loop, frames, trailer
// No dithering: it makes LZW output much larger. The video → frames part is in video.js.

const MAX_CODE = 4096; // 12-bit LZW codes

function key15(r, g, b) {
  return ((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3);
}

/**
 * Median-cut palette of at most maxColors colours from RGBA frames (arrays of
 * Uint8ClampedArray/Uint8Array), reading every `step`-th pixel.
 * Returns {colors: [[r, g, b], ...], cache: Int16Array} for mapPixels.
 */
export function buildPalette(frames, maxColors, step) {
  const stride = 4 * Math.max(1, step || 1);
  const counts = new Uint32Array(32768);
  const sums = new Float64Array(32768 * 3);
  frames.forEach(function (px) {
    for (let i = 0; i + 2 < px.length; i += stride) {
      const k = key15(px[i], px[i + 1], px[i + 2]);
      counts[k] += 1;
      sums[k * 3] += px[i];
      sums[k * 3 + 1] += px[i + 1];
      sums[k * 3 + 2] += px[i + 2];
    }
  });
  const keys = [];
  for (let k = 0; k < 32768; k++) if (counts[k]) keys.push(k);
  if (!keys.length) keys.push(0);

  // A box is a run keys[start, end) plus its pixel count and channel ranges (5-bit units).
  function makeBox(start, end) {
    const box = { start: start, end: end, count: 0, lo: [31, 31, 31], hi: [0, 0, 0] };
    for (let i = start; i < end; i++) {
      const k = keys[i];
      const c = [k >> 10, (k >> 5) & 31, k & 31];
      box.count += counts[k];
      for (let j = 0; j < 3; j++) {
        if (c[j] < box.lo[j]) box.lo[j] = c[j];
        if (c[j] > box.hi[j]) box.hi[j] = c[j];
      }
    }
    box.axis = 0;
    for (let j = 1; j < 3; j++) if (box.hi[j] - box.lo[j] > box.hi[box.axis] - box.lo[box.axis]) box.axis = j;
    box.score = box.end - box.start > 1 ? box.count * (box.hi[box.axis] - box.lo[box.axis] + 1) : 0;
    return box;
  }

  const boxes = [makeBox(0, keys.length)];
  while (boxes.length < maxColors) {
    let best = 0;
    for (let i = 1; i < boxes.length; i++) if (boxes[i].score > boxes[best].score) best = i;
    const box = boxes[best];
    if (!box.score) break; // every box is a single colour
    const shift = [10, 5, 0][box.axis];
    const part = keys.slice(box.start, box.end).sort(function (a, b) {
      return ((a >> shift) & 31) - ((b >> shift) & 31);
    });
    for (let i = 0; i < part.length; i++) keys[box.start + i] = part[i];
    // Weighted median, keeping at least one key on each side.
    let seen = 0;
    let cut = box.start + 1;
    for (let i = box.start; i < box.end - 1; i++) {
      seen += counts[keys[i]];
      cut = i + 1;
      if (seen * 2 >= box.count) break;
    }
    boxes.splice(best, 1, makeBox(box.start, cut), makeBox(cut, box.end));
  }

  const colors = boxes.map(function (box) {
    let n = 0;
    let r = 0;
    let g = 0;
    let b = 0;
    for (let i = box.start; i < box.end; i++) {
      const k = keys[i];
      n += counts[k];
      r += sums[k * 3];
      g += sums[k * 3 + 1];
      b += sums[k * 3 + 2];
    }
    return n ? [Math.round(r / n), Math.round(g / n), Math.round(b / n)] : [0, 0, 0];
  });
  return { colors: colors, cache: new Int16Array(32768).fill(-1) };
}

function nearest(colors, r, g, b) {
  let best = 0;
  let bestD = Infinity;
  for (let i = 0; i < colors.length; i++) {
    const c = colors[i];
    const dr = c[0] - r;
    const dg = c[1] - g;
    const db = c[2] - b;
    const d = 2 * dr * dr + 4 * dg * dg + 3 * db * db; // rough perceptual weights
    if (d < bestD) {
      bestD = d;
      best = i;
    }
  }
  return best;
}

/** Palette index of every pixel of an RGBA array (alpha is ignored). */
export function mapPixels(rgba, palette) {
  const n = rgba.length >> 2;
  const out = new Uint8Array(n);
  const cache = palette.cache;
  for (let p = 0, i = 0; p < n; p++, i += 4) {
    const r = rgba[i];
    const g = rgba[i + 1];
    const b = rgba[i + 2];
    const k = key15(r, g, b);
    let idx = cache[k];
    if (idx < 0) {
      // The centre of the 15-bit cell, so the cached answer does not depend on which pixel came first.
      idx = nearest(palette.colors, (r & 0xf8) | 4, (g & 0xf8) | 4, (b & 0xf8) | 4);
      cache[k] = idx;
    }
    out[p] = idx;
  }
  return out;
}

/** Copy of `cur` where pixels equal to `prev` are `transparent` (the frame below shows through). */
export function diffFrame(prev, cur, transparent) {
  const out = new Uint8Array(cur.length);
  for (let i = 0; i < cur.length; i++) out[i] = cur[i] === prev[i] ? transparent : cur[i];
  return out;
}

let lzwTable = null; // (prefix code << minCodeSize | index) → code; 0 = empty. Reused between calls.

/** LZW-compress palette indices as GIF image data (before splitting into sub-blocks). */
export function lzwEncode(indices, minCodeSize) {
  const clearCode = 1 << minCodeSize;
  const eoiCode = clearCode + 1;
  const tableSize = MAX_CODE << minCodeSize;
  if (!lzwTable || lzwTable.length < tableSize) lzwTable = new Int16Array(tableSize);
  const table = lzwTable;
  const used = new Int32Array(MAX_CODE); // keys set since the last clear, to reset them cheaply
  let usedCount = 0;
  // Every code is at most 12 bits; there are at most indices.length + 3 of them (plus clears).
  const out = new Uint8Array(Math.ceil((indices.length + 3) * 1.5 * 1.01) + 16);
  let pos = 0;
  let acc = 0;
  let bits = 0;
  let codeSize = minCodeSize + 1;
  let nextCode = eoiCode + 1;

  function emit(code) {
    acc |= code << bits;
    bits += codeSize;
    while (bits >= 8) {
      out[pos++] = acc & 0xff;
      acc >>>= 8;
      bits -= 8;
    }
  }
  function resetTable() {
    for (let i = 0; i < usedCount; i++) table[used[i]] = 0;
    usedCount = 0;
  }

  emit(clearCode);
  if (indices.length) {
    let prefix = indices[0];
    for (let i = 1; i < indices.length; i++) {
      const k = indices[i];
      const key = (prefix << minCodeSize) | k;
      const code = table[key];
      if (code) {
        prefix = code;
        continue;
      }
      emit(prefix);
      if (nextCode === MAX_CODE) {
        emit(clearCode);
        resetTable();
        nextCode = eoiCode + 1;
        codeSize = minCodeSize + 1;
      } else {
        if (nextCode >= 1 << codeSize) codeSize += 1;
        table[key] = nextCode++;
        used[usedCount++] = key;
      }
      prefix = k;
    }
    emit(prefix);
  }
  emit(eoiCode);
  if (bits > 0) out[pos++] = acc & 0xff;
  resetTable();
  return out.subarray(0, pos);
}

/** A growable byte buffer. */
function byteBuffer() {
  let buf = new Uint8Array(1 << 16);
  let len = 0;
  function ensure(n) {
    if (len + n <= buf.length) return;
    let size = buf.length * 2;
    while (size < len + n) size *= 2;
    const next = new Uint8Array(size);
    next.set(buf.subarray(0, len));
    buf = next;
  }
  return {
    byte: function (b) { ensure(1); buf[len++] = b & 0xff; },
    u16: function (v) { ensure(2); buf[len++] = v & 0xff; buf[len++] = (v >> 8) & 0xff; },
    bytes: function (arr) { ensure(arr.length); buf.set(arr, len); len += arr.length; },
    ascii: function (s) { ensure(s.length); for (let i = 0; i < s.length; i++) buf[len++] = s.charCodeAt(i) & 0xff; },
    size: function () { return len; },
    result: function () { return buf.slice(0, len); },
  };
}

/**
 * GIF89a writer with one global colour table and an infinite loop.
 * colors: [[r, g, b], ...] (at most 256 including `opts.transparent`, if given).
 * opts.transparent: palette index used for "unchanged" pixels (frames are then not disposed).
 * addFrame(indices, delayCs) takes a full-size frame; finish() returns the file as a Uint8Array.
 */
export function createGifWriter(width, height, colors, opts) {
  const options = opts || {};
  const transparent = typeof options.transparent === 'number' ? options.transparent : -1;
  const needed = Math.max(colors.length, transparent + 1, 2);
  let tableBits = 1;
  while ((1 << tableBits) < needed) tableBits += 1;
  if (tableBits > 8) throw new Error('too many colours');
  const minCodeSize = Math.max(2, tableBits);
  const out = byteBuffer();

  out.ascii('GIF89a');
  out.u16(width);
  out.u16(height);
  out.byte(0x80 | ((tableBits - 1) << 4) | (tableBits - 1)); // global table, colour resolution, size
  out.byte(0); // background colour index
  out.byte(0); // pixel aspect ratio
  for (let i = 0; i < 1 << tableBits; i++) {
    const c = colors[i] || [0, 0, 0];
    out.byte(c[0]);
    out.byte(c[1]);
    out.byte(c[2]);
  }
  out.bytes([0x21, 0xff, 0x0b]); // application extension: loop forever
  out.ascii('NETSCAPE2.0');
  out.bytes([0x03, 0x01, 0x00, 0x00, 0x00]);

  return {
    addFrame: function (indices, delayCs) {
      // Graphic control: disposal 1 (keep) when frames are diffs, delay, transparency.
      out.bytes([0x21, 0xf9, 0x04, transparent >= 0 ? 0x05 : 0x00]);
      out.u16(Math.max(0, Math.round(delayCs)));
      out.byte(transparent >= 0 ? transparent : 0);
      out.byte(0);
      out.byte(0x2c); // image descriptor: full frame, no local table, not interlaced
      out.u16(0);
      out.u16(0);
      out.u16(width);
      out.u16(height);
      out.byte(0);
      out.byte(minCodeSize);
      const data = lzwEncode(indices, minCodeSize);
      for (let i = 0; i < data.length; i += 255) {
        const n = Math.min(255, data.length - i);
        out.byte(n);
        out.bytes(data.subarray(i, i + n));
      }
      out.byte(0);
    },
    size: out.size,
    finish: function () {
      out.byte(0x3b);
      return out.result();
    },
  };
}
