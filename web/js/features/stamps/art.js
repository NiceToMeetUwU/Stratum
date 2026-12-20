// features/stamps/art.js — the artwork of a collected stamp, drawn as inline SVG: a
// station-style rubber stamp (like the ekisutanpu at Japanese stations) in the ink of its
// stamp area, with the place name around the top, the collection date at the bottom, a
// picture for the place's category in the middle and one of four frames. A complete area
// gets a gold seal. Pure builders (no state, no requests). Nodes are built with
// createElementNS; place and area names go in as text nodes only (never innerHTML).
//
// A stamp's tilt and ink grain come from a hash of its place id; its frame too, except
// that within an area two places of the same category never share a frame (frameChoices).
// SVG ids (text paths, ink filters) must be unique in the page: a counter.

const SVG_NS = 'http://www.w3.org/2000/svg';
const XLINK_NS = 'http://www.w3.org/1999/xlink';
const DEG = Math.PI / 180;

let uid = 0;

function svg(tag, attrs, children) {
  const el = document.createElementNS(SVG_NS, tag);
  Object.keys(attrs || {}).forEach(function (k) {
    if (attrs[k] !== null && attrs[k] !== undefined) el.setAttribute(k, String(attrs[k]));
  });
  (children || []).forEach(function (c) {
    if (c === null || c === undefined) return;
    el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
  });
  return el;
}

/** Stable 32-bit hash (FNV-1a) of a string. */
function hashOf(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function round2(n) {
  return Math.round(n * 100) / 100;
}

function onCircle(r, deg) {
  return [round2(50 + r * Math.cos(deg * DEG)), round2(50 + r * Math.sin(deg * DEG))];
}

// ---- inks: one per stamp area (ids of backend/app/features/stamps/areas.py) ---------------
const AREA_INK = {
  ookayama_jiyugaoka: '#29497d', // indigo
  central_tokyo: '#b5392a',      // vermilion
  funabashi: '#2b6a4b',          // pine green
};
// An area added later gets one of these, always the same for the same id.
const SPARE_INKS = ['#5b3d7d', '#7c5121', '#29497d', '#b5392a', '#2b6a4b'];
const NO_AREA_INK = '#3f4752';
const GOLD = '#a8770f';
const GOLD_PAPER = '#fdf3d7';

/** The ink colour of a stamp area (a neutral grey-blue without one). */
export function inkOf(areaId) {
  if (!areaId) return NO_AREA_INK;
  return AREA_INK[areaId] || SPARE_INKS[hashOf(String(areaId)) % SPARE_INKS.length];
}

/**
 * 'YYYY.MM.DD' of an ISO time, the same in every UI language (a postmark). The device's own
 * date, like ui.formatDate in the caption under the stamp, so the two always agree.
 */
export function dateLabel(iso) {
  const t = Date.parse(iso);
  if (isNaN(t)) return '';
  const d = new Date(t);
  const pad = function (n) { return (n < 10 ? '0' : '') + n; };
  return d.getFullYear() + '.' + pad(d.getMonth() + 1) + '.' + pad(d.getDate());
}

// ---- the picture in the middle, one per category (drawn in a 100 x 100 box) ----------------
// Each part is [shape, geometry, filled?]: lines are stroked with the ink, FILL parts filled.
const FILL = true;
const ART = {
  food: [ // a bowl with steam
    ['path', 'M31 51 H69 C69 62 60 69 50 69 C40 69 31 62 31 51 Z'],
    ['path', 'M44 72 H56'],
    ['path', 'M42 45 C39 41 45 39 42 34 M50 45 C47 41 53 39 50 33 M58 45 C55 41 61 39 58 34'],
  ],
  cafe: [ // a cup on a saucer
    ['path', 'M35 44 H61 V55 C61 62 56 67 48 67 C40 67 35 62 35 55 Z'],
    ['path', 'M61 48 H64 C68 48 68 56 64 56 H61'],
    ['path', 'M31 71 H67'],
    ['path', 'M44 38 C42 35 46 34 44 30 M52 38 C50 35 54 34 52 30'],
  ],
  nature: [ // a mountain with a snow cap, and the sun
    ['path', 'M28 68 L45 41 L50 46 L55 41 L72 68 Z'],
    ['path', 'M39 51 L45 41 L50 46 L55 41 L61 51 L55 48 L50 52 L45 48 Z', FILL],
    ['circle', [66, 34, 4.5]],
  ],
  culture: [ // a torii gate
    ['path', 'M29 35 Q50 31 71 35 L70 40 Q50 37 30 40 Z', FILL],
    ['path', 'M34 47 H66'],
    ['path', 'M39 39 V70 M61 39 V70'],
    ['path', 'M50 39 V47'],
  ],
  shop: [ // a shop front with an awning
    ['path', 'M30 43 L34 33 H66 L70 43 Z'],
    ['path', 'M30 43 C30 47 37 47 37 43 C37 47 43 47 43 43 C43 47 50 47 50 43 C50 47 57 47 57 43 C57 47 63 47 63 43 C63 47 70 47 70 43'],
    ['path', 'M33 47 V69 H67 V47'],
    ['path', 'M45 69 V56 H55 V69'],
  ],
  nightlife: [ // a paper lantern (chochin)
    ['path', 'M50 26 V30'],
    ['path', 'M42 30 H58 V35 H42 Z', FILL],
    ['path', 'M42 65 H58 V70 H42 Z', FILL],
    ['path', 'M43 35 C29 41 29 59 43 65 H57 C71 59 71 41 57 35 Z'],
    ['path', 'M37 43 Q50 46 63 43 M35.5 50 Q50 53 64.5 50 M37 57 Q50 60 63 57'],
    ['path', 'M50 70 V75'],
  ],
  stay: [ // a house under a crescent moon
    ['path', 'M29 52 L50 36 L71 52'],
    ['path', 'M35 48 V69 H65 V48'],
    ['path', 'M46 69 V58 H54 V69'],
    ['path', 'M66 27 A6 6 0 1 0 72 35 A5 5 0 1 1 66 27 Z', FILL],
  ],
  other: [ // a four-point star with two sparkles
    ['path', 'M50 30 L54 46 L70 50 L54 54 L50 70 L46 54 L30 50 L46 46 Z', FILL],
    ['circle', [67, 34, 2.2], FILL],
    ['circle', [33, 66, 2.2], FILL],
  ],
};

function picture(category, ink) {
  const parts = ART[category] || ART.other;
  return svg('g', {
    transform: 'translate(50 50) scale(0.74) translate(-50 -50)',
    fill: 'none', stroke: ink, 'stroke-width': 4, 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
  }, parts.map(function (p) {
    const filled = p[2] === FILL ? { fill: ink, stroke: 'none' } : {};
    if (p[0] === 'circle') return svg('circle', Object.assign({ cx: p[1][0], cy: p[1][1], r: p[1][2] }, filled));
    return svg('path', Object.assign({ d: p[1] }, filled));
  }));
}

// ---- frames: the outer edge; the parent <g> sets the stroke -----------------------------------
function polygonPoints(n, r, rotDeg) {
  const pts = [];
  for (let i = 0; i < n; i++) pts.push(onCircle(r, rotDeg + (i * 360) / n).join(','));
  return pts.join(' ');
}

function scallopPath(n, r, bump) {
  let d = '';
  for (let i = 0; i < n; i++) {
    const a = onCircle(r, (i * 360) / n);
    const b = onCircle(r, ((i + 1) * 360) / n);
    if (i === 0) d += 'M' + a[0] + ' ' + a[1];
    d += ' A' + bump + ' ' + bump + ' 0 0 1 ' + b[0] + ' ' + b[1];
  }
  return d + ' Z';
}

const FRAMES = [
  function ring() {
    return [svg('circle', { cx: 50, cy: 50, r: 46.5, 'stroke-width': 3.4 }), svg('circle', { cx: 50, cy: 50, r: 42, 'stroke-width': 1.1 })];
  },
  function scallop() {
    return [svg('path', { d: scallopPath(22, 45, 6.8), 'stroke-width': 2.6 }), svg('circle', { cx: 50, cy: 50, r: 41.5, 'stroke-width': 1.1 })];
  },
  function octagon() {
    return [svg('polygon', { points: polygonPoints(8, 48, 22.5), 'stroke-width': 3 }), svg('circle', { cx: 50, cy: 50, r: 41.5, 'stroke-width': 1.1 })];
  },
  function beads(ink) {
    const parts = [svg('circle', { cx: 50, cy: 50, r: 47, 'stroke-width': 2.2 })];
    for (let i = 0; i < 40; i++) {
      const p = onCircle(43.6, (i * 360) / 40);
      parts.push(svg('circle', { cx: p[0], cy: p[1], r: 1.15, fill: ink, stroke: 'none' }));
    }
    return parts;
  },
];

/**
 * The frame of each collected stamp of an area: {place_id: frame index}. Each place starts
 * from its hash; a place whose category already uses that frame takes the next free one.
 * Stamps are taken oldest first (as GET /stamps lists them; ties by place id), so a stamp
 * collected later never changes the frame of an earlier one. An area has at most 2 stamps
 * per category (scoring.MAX_PER_CATEGORY) and there are 4 frames, so twins always differ.
 */
export function frameChoices(stamps) {
  const sorted = (stamps || []).slice().sort(function (a, b) {
    const ta = String(a.collected_at || '');
    const tb = String(b.collected_at || '');
    if (ta !== tb) return ta < tb ? -1 : 1;
    const pa = String(a.place_id || '');
    const pb = String(b.place_id || '');
    return pa < pb ? -1 : pa > pb ? 1 : 0;
  });
  const used = {};
  const out = {};
  sorted.forEach(function (stamp) {
    const cat = String(stamp.category || '');
    const taken = used[cat] || (used[cat] = {});
    let frame = hashOf(String(stamp.place_id || stamp.name || '')) % FRAMES.length;
    for (let i = 0; i < FRAMES.length && taken[frame]; i++) frame = (frame + 1) % FRAMES.length;
    taken[frame] = true;
    out[stamp.place_id] = frame;
  });
  return out;
}

// ---- text along an arc -------------------------------------------------------------------
// Over the top: from lower left (150°) clockwise to lower right (30°); the letters stand
// outside the arc. Under the bottom: from lower left anticlockwise to lower right, upright.
const TOP_ARC = 'top';
const BOTTOM_ARC = 'bottom';

function arcD(kind, r) {
  const a = onCircle(r, 150);
  const b = onCircle(r, 30);
  const flags = kind === TOP_ARC ? ' 0 1 1 ' : ' 0 0 0 ';
  return 'M' + a[0] + ' ' + a[1] + ' A' + r + ' ' + r + flags + b[0] + ' ' + b[1];
}

// Full-width characters (Japanese, Chinese, Korean, full-width forms): about 1 em wide.
const WIDE = /[\u1100-\u115F\u2E80-\uA4CF\uAC00-\uD7A3\uF900-\uFAFF\uFE30-\uFE4F\uFF00-\uFF60\uFFE0-\uFFE6]/;

/**
 * A guess of how wide `text` is, in em: about 0.72 em per bold capital on average (W and M
 * are wider, I and spaces narrower), 1 em per full-width character, plus the letter spacing.
 * The fit (125) stays below the arc (about 138), which leaves room for a wider guess.
 */
function textEms(text) {
  let em = 0;
  for (let i = 0; i < text.length; i++) em += WIDE.test(text.charAt(i)) ? 1 : 0.72;
  return em + Math.max(0, text.length - 1) * 0.06; // plus the letter spacing
}

/**
 * Text centred on an arc. A long text gets a smaller font so it stays within `fit` units
 * (no textLength: browsers differ in how they stretch text on a path, and letters past
 * the end of the path are not drawn).
 */
function arcText(defs, kind, r, text, size, fit, ink) {
  const id = 'stamps-arc-' + (++uid);
  defs.appendChild(svg('path', { id: id, d: arcD(kind, r) }));
  const fs = round2(Math.min(size, fit / textEms(text)));
  const path = svg('textPath', { href: '#' + id, startOffset: '50%' }, [text]);
  path.setAttributeNS(XLINK_NS, 'xlink:href', '#' + id); // older Safari reads only xlink:href
  return svg('text', {
    'font-size': fs, 'font-weight': 700, // the heaviest Inter weight index.html loads 'letter-spacing': round2(fs * 0.06),
    'text-anchor': 'middle', fill: ink, stroke: 'none',
  }, [path]);
}

/** A slightly rough, worn ink: wobbly edges and a few thin spots. */
function inkFilter(defs, seed) {
  const id = 'stamps-ink-' + (++uid);
  defs.appendChild(svg('filter', { id: id, x: '-4%', y: '-4%', width: '108%', height: '108%' }, [
    svg('feTurbulence', { type: 'fractalNoise', baseFrequency: 0.85, numOctaves: 2, seed: seed, result: 'noise' }),
    svg('feDisplacementMap', { in: 'SourceGraphic', in2: 'noise', scale: 1.3, xChannelSelector: 'R', yChannelSelector: 'G', result: 'rough' }),
    svg('feColorMatrix', { in: 'noise', type: 'matrix', values: '0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  8 0 0 0 -2.35', result: 'wear' }),
    svg('feComposite', { in: 'rough', in2: 'wear', operator: 'in' }),
  ]));
  return 'url(#' + id + ')';
}

function frameSvg(className, tiltDeg, children) {
  const el = svg('svg', { viewBox: '0 0 100 100', class: className, 'aria-hidden': 'true', focusable: 'false' }, children);
  if (tiltDeg) el.style.setProperty('--stamps-tilt', tiltDeg + 'deg');
  return el;
}

/**
 * A collected stamp: stamp = {place_id, name, category, collected_at} (CollectedStamp),
 * ink = inkOf(area id), frame = its index from frameChoices (else from the hash). Returns
 * an <svg> with a 100 x 100 viewBox; CSS sets its size.
 */
export function stampArt(stamp, ink, frame) {
  const h = hashOf(String(stamp.place_id || stamp.name || ''));
  const frameIndex = typeof frame === 'number' && FRAMES[frame] ? frame : h % FRAMES.length;
  const defs = svg('defs');
  const name = String(stamp.name || '').toUpperCase();
  const date = dateLabel(stamp.collected_at);
  const size = name.length <= 12 ? 9.6 : name.length <= 20 ? 8.6 : 7.6;
  const dot1 = onCircle(36, 142);
  const dot2 = onCircle(36, 38);
  const body = svg('g', { filter: inkFilter(defs, h % 97) }, [
    svg('g', { fill: 'none', stroke: ink }, FRAMES[frameIndex](ink)),
    svg('circle', { cx: 50, cy: 50, r: 27.5, fill: 'none', stroke: ink, 'stroke-width': 1.3 }),
    name ? arcText(defs, TOP_ARC, 33, name, size, 125, ink) : null,
    date ? arcText(defs, BOTTOM_ARC, 38.6, date, 7.4, 70, ink) : null,
    svg('circle', { cx: dot1[0], cy: dot1[1], r: 1.6, fill: ink }),
    svg('circle', { cx: dot2[0], cy: dot2[1], r: 1.6, fill: ink }),
    picture(stamp.category, ink),
  ]);
  const tilt = ((h >>> 8) % 13) - 6; // -6 to +6 degrees, fixed per place
  return frameSvg('stamps-art', tilt, [defs, body]);
}

/**
 * The gold seal of a complete area: sun rays, a star, and (when given) the area name over
 * the top and the date at the bottom. Without them it is the small seal of a list row.
 */
export function goldSeal(areaName, date) {
  const defs = svg('defs');
  const rays = [];
  for (let i = 0; i < 32; i++) {
    const a = onCircle(44, (i * 360) / 32);
    const b = onCircle(48.5, (i * 360) / 32);
    rays.push(svg('path', { d: 'M' + a[0] + ' ' + a[1] + ' L' + b[0] + ' ' + b[1] }));
  }
  const name = String(areaName || '');
  const body = svg('g', { filter: name ? inkFilter(defs, 11) : null }, [
    svg('circle', { cx: 50, cy: 50, r: 43, fill: GOLD_PAPER, stroke: GOLD, 'stroke-width': 2.6 }),
    svg('g', { stroke: GOLD, 'stroke-width': 2, 'stroke-linecap': 'round' }, rays),
    name ? svg('circle', { cx: 50, cy: 50, r: 27, fill: 'none', stroke: GOLD, 'stroke-width': 1.3 }) : null,
    name ? arcText(defs, TOP_ARC, 32.5, name, name.length <= 12 ? 9.4 : 8, 125, GOLD) : null,
    name && date ? arcText(defs, BOTTOM_ARC, 38.4, date, 7.4, 70, GOLD) : null,
    svg('path', {
      d: 'M50 33 L54.9 44.2 L67 45.3 L57.9 53.3 L60.6 65.2 L50 59 L39.4 65.2 L42.1 53.3 L33 45.3 L45.1 44.2 Z',
      fill: GOLD,
      transform: name ? null : 'translate(50 50) scale(1.35) translate(-50 -50)',
    }),
  ]);
  return frameSvg('stamps-art', 0, [defs, body]);
}
