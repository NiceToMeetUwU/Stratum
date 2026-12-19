// features/discover/shared.js — constants and small view helpers shared by the
// discover modules (markers, panels, console). No state lives here.

export const RADIUS_M = 20000; // places search radius (the server's default, about the size of Tokyo)
export const RELOAD_DISTANCE_M = 1000; // reload places after moving this far
// Unlock on site (ARCHITECTURE §1): hidden gems reveal within GEM_REVEAL_M of the
// real spot, which is up to 300 m from the approximate centre the client sees.
// While a locked gem's centre is within LOCKED_WATCH_M, reload after a shorter move
// so walking up to it reveals it.
export const GEM_REVEAL_M = 500;
export const LOCKED_WATCH_M = 1500;
export const LOCKED_RELOAD_M = 200;

// Category order = chip order (every category, including `other`, gets a chip).
export const CATEGORIES = [
  { id: 'food', emoji: '🍜' },
  { id: 'cafe', emoji: '☕' },
  { id: 'nature', emoji: '🌿' },
  { id: 'culture', emoji: '⛩️' },
  { id: 'shop', emoji: '🛍️' },
  { id: 'nightlife', emoji: '🏮' },
  { id: 'stay', emoji: '🛏️' },
  { id: 'other', emoji: '📍' },
];

export function categoryEmoji(id) {
  for (let i = 0; i < CATEGORIES.length; i++) {
    if (CATEGORIES[i].id === id) return CATEGORIES[i].emoji;
  }
  return '📍';
}

/** Localized category name; merchant categories outside the list fall back to the raw value. */
export function categoryLabel(t, id) {
  const key = 'discover.cat.' + id;
  const label = t(key);
  return label === key ? String(id || '') : label;
}

/** 4.666 → "4.7"; null → null. */
export function formatAvg(avg) {
  if (avg === null || avg === undefined) return null;
  return (Math.round(avg * 10) / 10).toFixed(1);
}

export function directionsUrl(place) {
  return 'https://www.google.com/maps/dir/?api=1&destination=' + place.lat + ',' + place.lng;
}

/** A hidden gem the viewer has not revealed yet (no name, approximate lat/lng). */
export function isLocked(place) {
  return !!(place && place.locked);
}

/** The place's name, or the "undiscovered hidden gem" label while it is locked. */
export function placeName(t, place) {
  return isLocked(place) ? t('discover.locked.name') : place.name;
}

/** "1.2 km away" / "about 1.2 km away" (locked gems: distance to the approximate centre). */
export function awayLabel(ctx, place, d) {
  const dist = ctx.geo.formatDistance(d);
  return ctx.t(isLocked(place) ? 'discover.locked.away' : 'discover.place.away', { dist: dist });
}

/** Live distance from the user's current position (falls back to the API value). */
export function distanceFromMe(ctx, place) {
  const pos = ctx.store.get().position;
  if (pos) return ctx.geo.distanceM(pos, place);
  return place.distance_m;
}

/**
 * Parse "early morning, free, family" → ['early morning', 'free', 'family'].
 * Also splits on the full-width comma (U+FF0C) and the ideographic comma (U+3001)
 * that zh-TW keyboards produce.
 */
export function parseTags(text) {
  const seen = {};
  return String(text || '')
    .split(/[,\uFF0C\u3001]/)
    .map(function (s) { return s.trim(); })
    .filter(function (s) {
      if (!s || seen[s]) return false;
      seen[s] = true;
      return true;
    });
}

/** Emoji in a category-coloured circle (cards and headers); "?" for a locked hidden gem. */
export function categoryIcon(ctx, category, size, locked) {
  return ctx.dom.h(
    'span',
    {
      class: 'discover-cat-icon' + (locked ? ' discover-cat-icon--locked' : '') + ' discover-cat--' + category +
        (size ? ' discover-cat-icon--' + size : ''),
      'aria-hidden': 'true',
    },
    locked ? '?' : categoryEmoji(category)
  );
}

/**
 * Decorative <img> for a place's photo_url, or null when there is none (locked hidden
 * gems always come back with photo_url = null). Empty alt + aria-hidden: the place name
 * is always shown next to it. onError runs if the image fails to load.
 */
function placeImg(ctx, place, onError) {
  if (!place || isLocked(place) || !place.photo_url) return null;
  return ctx.dom.h('img', {
    'on:error': onError,
    src: place.photo_url,
    alt: '',
    'aria-hidden': 'true',
    loading: 'lazy',
    decoding: 'async',
  });
}

/** 16:10 hero image for the place detail panel; removes itself if the image fails. */
export function placeHero(ctx, place) {
  let wrap = null;
  const img = placeImg(ctx, place, function () {
    if (wrap && wrap.parentNode) wrap.parentNode.removeChild(wrap);
  });
  if (!img) return null;
  wrap = ctx.dom.h('div', { class: 'discover-hero', 'aria-hidden': 'true' }, img);
  return wrap;
}

/**
 * Card leading visual: a rounded thumbnail with a small category badge when the place
 * has a photo, otherwise (or if the image fails) the usual category icon. Locked gems
 * keep the locked icon.
 */
function cardMedia(ctx, place) {
  if (isLocked(place)) return categoryIcon(ctx, place.category, null, true);
  let wrap = null;
  const img = placeImg(ctx, place, function () {
    if (wrap && wrap.parentNode) wrap.parentNode.replaceChild(categoryIcon(ctx, place.category), wrap);
  });
  if (!img) return categoryIcon(ctx, place.category);
  wrap = ctx.dom.h(
    'span',
    { class: 'discover-card-thumb discover-cat--' + place.category, 'aria-hidden': 'true' },
    img,
    ctx.dom.h('span', { class: 'discover-card-thumb-cat' }, categoryEmoji(place.category))
  );
  return wrap;
}

/** Small "← back" link shown at the top of a panel opened from another one. */
export function backLink(ctx, back) {
  if (!back) return null;
  return ctx.dom.h(
    'button',
    { type: 'button', class: 'discover-back', 'on:click': back.fn },
    ctx.t('discover.back', { label: back.label })
  );
}

/** Replace a panel's body; toTop also scrolls it back to the top (a new view). */
export function setPanelBody(ctx, panel, node, toTop) {
  ctx.dom.clear(panel.body);
  panel.body.appendChild(node);
  if (toTop) panel.body.scrollTop = 0;
}

/** A labelled form field (label `for` = the control's id), with an optional hint below. */
export function field(ctx, id, label, control, hint) {
  const h = ctx.dom.h;
  return h('label', { class: 'field', for: id },
    h('span', { class: 'field-label' }, label),
    control,
    hint ? h('span', { class: 'field-hint muted' }, hint) : null);
}

/** Wide screens show panels beside the map; narrower ones a bottom sheet over it (shell.css, 900px). */
export function isWideScreen() {
  return !!(window.matchMedia && window.matchMedia('(min-width: 900px)').matches);
}

/**
 * Focus a form's first field only with a mouse: on a touch screen, focusing it when
 * the form opens pops the keyboard up over the form before it has been read. On touch,
 * `fallback` (optional) gets the focus instead, so a screen reader keeps its place.
 */
export function focusIfMouse(el, fallback) {
  if (window.matchMedia && window.matchMedia('(pointer: fine)').matches) el.focus();
  else if (fallback) fallback.focus();
}

/** The category <select> of the place forms. */
export function categorySelect(ctx, id, selected) {
  const h = ctx.dom.h;
  return h('select', { class: 'select', id: id }, CATEGORIES.map(function (c) {
    return h('option', { value: c.id, selected: c.id === selected }, c.emoji + ' ' + categoryLabel(ctx.t, c.id));
  }));
}

export function loadingState(ctx) {
  const h = ctx.dom.h;
  return h('div', { class: 'discover-loading', role: 'status' }, h('span', { class: 'spinner', 'aria-hidden': 'true' }), h('span', null, ctx.t('core.loading')));
}

/** Error block with a retry button. */
export function errorState(ctx, message, onRetry) {
  const h = ctx.dom.h;
  return h(
    'div',
    { class: 'discover-error empty-state', role: 'alert' },
    h('p', null, message),
    onRetry ? h('button', { type: 'button', class: 'btn btn--sm', 'on:click': onRetry }, ctx.t('core.retry')) : null
  );
}

/**
 * Clickable place card: thumbnail (or category emoji), name (+ gem), merchant · distance, local avg.
 * A locked hidden gem shows the locked label, no merchant and an approximate distance.
 * opts: { onClick, showMerchant=true, showDistance=true, actions?: Node[] }
 */
export function placeCard(ctx, place, opts) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const options = opts || {};
  const summary = place.review_summary || {};
  const localAvg = formatAvg(summary.local_avg);

  const locked = isLocked(place);
  const meta = [];
  if (locked) meta.push(place.area_label);
  else if (options.showMerchant !== false && place.merchant) meta.push(place.merchant.name);
  else if (place.added_by) meta.push(ctx.t('discover.place.localPickBy', { name: place.added_by.display_name }));
  if (options.showDistance !== false) {
    const d = distanceFromMe(ctx, place);
    if (d !== null && d !== undefined) meta.push(locked ? awayLabel(ctx, place, d) : ctx.geo.formatDistance(d));
  }
  if (options.showDistance === false && place.area_label && !locked) meta.push(place.area_label);

  const main = h(
    'button',
    { type: 'button', class: 'discover-card-main', 'on:click': function () { if (options.onClick) options.onClick(place); } },
    cardMedia(ctx, place),
    h(
      'span',
      { class: 'discover-card-body' },
      h('span', { class: 'discover-card-name' },
        h('span', { class: 'discover-card-title' }, placeName(t, place)),
        place.hidden_gem && !locked ? h('span', { class: 'discover-gem-dot', title: t('discover.gem.badge') }, '✨') : null
      ),
      h('span', { class: 'discover-card-meta' }, meta.join(' · ')),
      h(
        'span',
        { class: 'discover-card-rating' },
        localAvg
          ? h('span', { class: 'discover-card-local' }, '🏠 ' + t('discover.card.localAvg', { avg: localAvg }))
          : h('span', { class: 'discover-card-nolocal' }, t('discover.card.noLocal')),
        summary.count ? h('span', { class: 'discover-card-count' }, t('discover.card.reviews', { n: summary.count })) : null
      )
    )
  );
  return h('li', { class: 'discover-card' + (locked ? ' is-locked' : ''), dataset: { placeId: place.id } }, main, options.actions ? h('div', { class: 'discover-card-actions' }, options.actions) : null);
}
