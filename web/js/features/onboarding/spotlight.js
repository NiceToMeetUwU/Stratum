// features/onboarding/spotlight.js — puts the eye on the real UI a card or tip talks
// about: a soft ring (slow pulse) around each target, and a light dim over everything
// else. The dim is one full-screen SVG with a mask; each target and each "exempt"
// element (the tip card itself) is a hole in it. pointer-events: none everywhere, so
// the map and the highlighted controls keep working.
//
// It sits just below panels (the welcome sheet is never dimmed) and above the top bar,
// FABs and the location simulator. While active, a requestAnimationFrame loop follows
// the targets (the map pans, panels open, FABs appear); a target that is hidden or
// covered (checked with elementFromPoint) is left out, and with no target in view
// nothing is dimmed at all.

const SVG_NS = 'http://www.w3.org/2000/svg';
const PAD = 6;    // px between a target and its ring
const MIN_RX = 10; // corner radius of a hole around a square target

/** Is `el` on screen and on top at its centre (not under a panel or another layer)?
 *  data-spotlight-trust skips the on-top test (a non-interactive element of our own). */
function visibleRect(el) {
  if (!el || !el.getClientRects().length) return null;
  const r = el.getBoundingClientRect();
  if (r.width < 2 || r.height < 2) return null;
  const cx = r.left + r.width / 2;
  const cy = r.top + r.height / 2;
  if (cx < 0 || cy < 0 || cx > window.innerWidth || cy > window.innerHeight) return null;
  if (el.dataset && el.dataset.spotlightTrust) return r;
  const hit = document.elementFromPoint(cx, cy);
  if (!hit || !(el === hit || el.contains(hit))) return null;
  return r;
}

/** The hole / ring box around `el`: its rect plus PAD, with the element's own corner
 *  radius grown by PAD (a round FAB gets a round ring, a pill a pill). */
function box(el, r) {
  const w = Math.round(r.width + PAD * 2);
  const hgt = Math.round(r.height + PAD * 2);
  const raw = window.getComputedStyle(el).borderTopLeftRadius || '0';
  const radius = raw.indexOf('%') > 0 ? Math.min(r.width, r.height) * parseFloat(raw) / 100 : parseFloat(raw) || 0;
  const rx = Math.min(Math.round(Math.min(w, hgt) / 2), Math.max(MIN_RX, Math.round(radius + PAD)));
  return { x: Math.round(r.left - PAD), y: Math.round(r.top - PAD), w: w, h: hgt, rx: rx };
}

function svgEl(tag, attrs) {
  const el = document.createElementNS(SVG_NS, tag);
  Object.keys(attrs).forEach(function (k) { el.setAttribute(k, String(attrs[k])); });
  return el;
}

/** → {set({targets() → Element[], exempt?() → Element[]}), clear()} */
export function createSpotlight(ctx) {
  const h = ctx.dom.h;
  const holes = svgEl('g', {});
  const mask = svgEl('mask', { id: 'onboarding-dim-mask', maskUnits: 'userSpaceOnUse' });
  mask.appendChild(svgEl('rect', { x: 0, y: 0, width: '100%', height: '100%', fill: '#fff' }));
  mask.appendChild(holes);
  const defs = svgEl('defs', {});
  defs.appendChild(mask);
  const svg = svgEl('svg', { class: 'onboarding-dim', 'aria-hidden': 'true', focusable: 'false' });
  svg.appendChild(defs);
  svg.appendChild(svgEl('rect', { class: 'onboarding-dim-fill', x: 0, y: 0, width: '100%', height: '100%', mask: 'url(#onboarding-dim-mask)' }));
  const rings = h('div', { class: 'onboarding-rings', 'aria-hidden': 'true' });
  const root = h('div', { class: 'onboarding-spotlight', hidden: true }, svg, rings);
  (ctx.dom.qs('#app') || document.body).appendChild(root);

  let spec = null;   // {targets, exempt}
  let frame = 0;
  let lastKey = '';

  function collect(fn) {
    let list = [];
    try { list = fn ? fn() || [] : []; } catch (err) { list = []; }
    const boxes = [];
    list.forEach(function (el) {
      const r = visibleRect(el);
      if (r) boxes.push(box(el, r));
    });
    return boxes;
  }

  function draw(targets, exempt) {
    ctx.dom.clear(holes);
    ctx.dom.clear(rings);
    targets.concat(exempt).forEach(function (b) {
      holes.appendChild(svgEl('rect', { x: b.x, y: b.y, width: b.w, height: b.h, rx: b.rx, fill: '#000' }));
    });
    targets.forEach(function (b) {
      rings.appendChild(h('div', {
        class: 'onboarding-ring',
        style: { left: b.x + 'px', top: b.y + 'px', width: b.w + 'px', height: b.h + 'px', borderRadius: b.rx + 'px' },
      }));
    });
  }

  function tick() {
    frame = 0;
    if (!spec) return;
    const targets = collect(spec.targets);
    const exempt = targets.length ? collect(spec.exempt) : [];
    const key = JSON.stringify([targets, exempt]);
    if (key !== lastKey) {
      lastKey = key;
      root.hidden = !targets.length;
      if (targets.length) draw(targets, exempt);
    }
    frame = window.requestAnimationFrame(tick);
  }

  function set(next) {
    spec = next;
    lastKey = '';
    if (!frame) frame = window.requestAnimationFrame(tick);
  }

  function clear() {
    spec = null;
    if (frame) window.cancelAnimationFrame(frame);
    frame = 0;
    lastKey = '';
    root.hidden = true;
  }

  return { set: set, clear: clear };
}
