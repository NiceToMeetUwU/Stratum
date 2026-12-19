// features/onboarding/demo.js — welcome card 2's little simulation of "unlock on site",
// played on the visible part of the map: a "you" dot walks into the dashed circle of a
// locked hidden gem, the "?" turns into a revealed pin and "Unlocked!" pops up, then it
// loops. It is one marker on this feature's own layer, animated by CSS only
// (onboarding.css), labelled "Example", and removed as soon as the card changes or the
// sheet closes. Nothing is sent to the server. With prefers-reduced-motion it shows the
// unlocked end state, still.

const LAYER = 'onboarding.demo';
const STAGE_H = 110; // px; keep in step with .onboarding-sim in onboarding.css

/** The middle of the visible map: below the top area, above the sheet (left of it on desktop). */
function visibleCentre(ctx, sheetEl) {
  const leaflet = ctx.map.leaflet;
  const mapRect = leaflet.getContainer().getBoundingClientRect();
  const top = ctx.dom.qs('.shell-top');
  const topY = top ? top.getBoundingClientRect().bottom : mapRect.top;
  let bottomY = mapRect.bottom;
  let rightX = mapRect.right;
  if (sheetEl) {
    const s = sheetEl.getBoundingClientRect();
    if (s.left > mapRect.left + mapRect.width / 3) rightX = s.left; // side panel (desktop)
    else bottomY = Math.min(bottomY, s.top);                       // bottom sheet (phones)
  }
  const x = (mapRect.left + rightX) / 2 - mapRect.left;
  const y = (topY + bottomY) / 2 - mapRect.top;
  return leaflet.containerPointToLatLng([x, Math.max(STAGE_H / 2 + 8, y)]);
}

/** → {show(sheetEl) → the stage element, hide()} */
export function createDemoGem(ctx) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const layer = ctx.map.layer(LAYER);

  function show(sheetEl) {
    hide();
    // Not interactive, so elementFromPoint never finds it: the spotlight trusts it instead.
    const stage = h('div', { class: 'onboarding-sim', dataset: { spotlightTrust: '1' }, 'aria-hidden': 'true' },
      h('span', { class: 'onboarding-sim-tag' }, t('onboarding.card2.example')),
      h('span', { class: 'onboarding-sim-path' }),
      h('span', { class: 'onboarding-sim-area' },
        h('span', { class: 'onboarding-sim-q' }, '?'),
        h('span', { class: 'onboarding-sim-pin' }, '✨')),
      h('span', { class: 'onboarding-sim-you' }),
      h('span', { class: 'onboarding-sim-done' }, t('onboarding.card2.unlocked')));
    L.marker(visibleCentre(ctx, sheetEl), {
      icon: L.divIcon({ className: 'onboarding-sim-wrap', html: stage, iconSize: [0, 0], iconAnchor: [0, 0] }),
      interactive: false,
      keyboard: false,
      zIndexOffset: 2000, // above the real pins it may sit on
    }).addTo(layer);
    if (!ctx.map.leaflet.hasLayer(layer)) layer.addTo(ctx.map.leaflet);
    return stage;
  }

  function hide() {
    layer.clearLayers();
  }

  return { show: show, hide: hide };
}
