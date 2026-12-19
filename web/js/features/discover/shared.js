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
// The 50 m rule (ARCHITECTURE §1 "Local spots"): a member adds (or moves) a spot only
// this close to where they are. The server checks the same (ADD_SPOT_RADIUS_M).
export const ADD_SPOT_RADIUS_M = 50;

// Category order = chip order (every category, including `other`, gets a chip).
export const CATEGORIES = [
  { id: 'food', emoji: '🍜' },
  { id: 'cafe', emoji: '☕' },
  { id: 'nature', emoji: '🌿' },
  { id: 'culture', emoji: '⛩️' },
  { id: 'shop', emoji: '🛍️' },
  { id: 'nightlife', emoji: '🏮' },
  { id: 'stay', emoji: '🛏️' },
  { id: 'event', emoji: '🎉' },
  { id: 'other', emoji: '📍' },
];

// Events (ARCHITECTURE §1 "Events"): a temporary place, on the map 1-7 days
// (expires_at). Its pin is dotted and muted, and highlighted on its last day.
export const EVENT = 'event';
export const MAX_EVENT_DAYS = 7;
const DAY_MS = 24 * 60 * 60 * 1000;

/** null for a normal place; for an event {endsAt (ms), ended, lastDay (its last 24 h)}. */
export function eventTiming(place, now) {
  if (!place || !place.expires_at) return null;
  const endsAt = Date.parse(place.expires_at);
  const at = now === undefined ? Date.now() : now;
  return { endsAt: endsAt, ended: endsAt <= at, lastDay: endsAt - at <= DAY_MS };
}

/** Whether a place is gone from the map (an event that has ended). */
export function hasEnded(place, now) {
  const e = eventTiming(place, now);
  return !!(e && e.ended);
}

/** The next time (ms) one of these events starts its last day or ends, or null. */
export function nextEventChange(places, now) {
  let next = null;
  places.forEach(function (p) {
    const e = eventTiming(p, now);
    if (!e || e.ended) return;
    const at = e.lastDay ? e.endsAt : e.endsAt - DAY_MS;
    if (next === null || at < next) next = at;
  });
  return next;
}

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

/**
 * A local spot no local has reviewed yet (a traveler tip, ARCHITECTURE §1 "Local spots"):
 * drawn small and grey, not counted as a local pick. Strict: an older response
 * without `verified` counts as verified.
 */
export function isUnverified(place) {
  return !!place && place.verified === false;
}

/** "Local pick by An", or "Traveler tip by An" while no local has reviewed the spot. */
export function addedByLabel(t, place) {
  return t(isUnverified(place) ? 'discover.place.travelerTipBy' : 'discover.place.localPickBy',
    { name: place.added_by.display_name });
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
/**
 * events: 'yes' (default) offers every category, 'no' leaves out events (a shop's own
 * category; a place being edited, which cannot become one) and 'only' locks the select
 * on 'event' (an event being edited stays an event).
 */
export function categorySelect(ctx, id, selected, events) {
  const h = ctx.dom.h;
  const options = CATEGORIES.filter(function (c) {
    if (events === 'no') return c.id !== EVENT;
    if (events === 'only') return c.id === EVENT;
    return true;
  });
  return h('select', { class: 'select', id: id, disabled: events === 'only' }, options.map(function (c) {
    return h('option', { value: c.id, selected: c.id === selected }, c.emoji + ' ' + categoryLabel(ctx.t, c.id));
  }));
}

/**
 * The "stays on the map" slider of the place forms, visible while `select` is on
 * 'event'. place: the event being edited (starts at its remaining days), or null.
 * Returns {el, days(): the chosen days or null (not an event, or an unchanged edit)}.
 */
export function eventDurationField(ctx, select, place) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const timing = eventTiming(place);
  const start = timing ? Math.max(1, Math.min(MAX_EVENT_DAYS, Math.ceil((timing.endsAt - Date.now()) / DAY_MS))) : 1;
  let touched = !place; // a new event always sends its days; an edit only once moved
  const label = h('span', { class: 'discover-event-days' });
  const until = h('span', { class: 'discover-event-until muted' });
  const range = h('input', {
    type: 'range', class: 'discover-event-range', id: select.id + '-days',
    min: 1, max: MAX_EVENT_DAYS, step: 1, value: start,
    'on:input': function () { touched = true; show(); },
  });
  const el = h('div', { class: 'field discover-event-field' },
    h('label', { class: 'field-label', for: range.id }, t('discover.event.duration'), ' ', label),
    range, until);

  function show() {
    const n = Number(range.value);
    label.textContent = t('discover.event.days', { n: n });
    // An unchanged edit keeps its end; otherwise the event ends n days from now.
    const end = !touched && place ? place.expires_at : new Date(Date.now() + n * DAY_MS).toISOString();
    until.textContent = t('discover.event.until', { date: formatEnd(ctx, end) });
    el.hidden = select.value !== EVENT;
  }
  select.addEventListener('change', show);
  show();
  return {
    el: el,
    days: function () { return select.value === EVENT && touched ? Number(range.value) : null; },
  };
}

/** "Sat, Dec 21, 7:00 PM" in the UI language. */
export function formatEnd(ctx, iso) {
  return ctx.ui.formatDate(iso, { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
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
  else if (place.added_by) meta.push(addedByLabel(t, place));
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
  return h('li', { class: 'discover-card' + (locked ? ' is-locked' : '') + (isUnverified(place) ? ' is-unverified' : ''), dataset: { placeId: place.id } }, main, options.actions ? h('div', { class: 'discover-card-actions' }, options.actions) : null);
}
