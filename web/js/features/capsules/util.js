// features/capsules/util.js — small helpers shared by the capsule modules.

// Allowed reactions, same order as the backend (docs/API.md).
export const EMOJI = ['❤️', '🥹', '😂', '🙌', '🌸'];

// Map glyph per display status (+ 'approx': someone else's capsule whose exact spot is still hidden).
export const GLYPHS = { unlocked: '💌', locked: '🔒', notyet: '⏳', approx: '✉️' };

export const PANEL_IDS = { detail: 'capsule-detail', list: 'capsule-list', create: 'capsule-create' };
// Shared store key (ARCHITECTURE §5), set by the Footprints bar: 'all' | 'friends' | 'me'.
export const SCOPE_KEY = 'peopleScope';

/** The people scope in store state `s` ('all' for a missing or unknown value). */
export function scopeOf(s) {
  const v = s[SCOPE_KEY];
  return v === 'friends' || v === 'me' ? v : 'all';
}

/** Does capsule `c` belong in `scope`? 'all' also holds strangers' public capsules (include_public). */
export function inScope(c, scope) {
  if (scope === 'friends') return c.relation === 'friend';
  if (scope === 'me') return c.relation === 'mine';
  return true;
}

/** 'unlocked' | 'locked' (too far) | 'notyet' (on site, but before open_at). */
export function capsuleStatus(c) {
  if (c.is_unlocked) return 'unlocked';
  return c.lock_reason === 'not_yet' ? 'notyet' : 'locked';
}

/** True while the server only gives an approximate circle (lat/lng = its centre). */
export function isApprox(c) {
  return c.approx_radius_m !== null && c.approx_radius_m !== undefined;
}

/** "about 2.3 km away" for approximate capsules, "2.3 km away" otherwise. */
export function formatAway(ctx, c) {
  const distance = ctx.geo.formatDistance(c.distance_m);
  return ctx.t(isApprox(c) ? 'capsules.approx.away' : 'capsules.list.away', { distance: distance });
}

/** Visibility chip: "👥 Friends" / "🔒 Only me". */
export function visibilityChip(ctx, c) {
  return ctx.dom.h(
    'span',
    { class: 'chip capsule-vis capsule-vis--' + c.visibility },
    ctx.t('capsules.visibility.' + c.visibility)
  );
}

/** Lock status chip: Unlocked / Locked / Not open yet. */
export function statusChip(ctx, c) {
  const status = capsuleStatus(c);
  const key = c.is_unlocked ? 'capsules.status.unlocked' : 'capsules.status.' + (c.lock_reason || 'too_far');
  return ctx.dom.h(
    'span',
    { class: 'chip capsule-status capsule-status--' + status },
    glyphSpan(ctx, status),
    ctx.t(key)
  );
}

function glyphSpan(ctx, status) {
  return ctx.dom.h('span', { 'aria-hidden': 'true' }, GLYPHS[status]);
}

/** Total number of reactions in a reaction_counts object. */
export function reactionTotal(counts) {
  return Object.keys(counts || {}).reduce(function (sum, k) { return sum + (counts[k] || 0); }, 0);
}

// ---- open time (open_at) ---------------------------------------------------

/** Quick presets for "when can it be opened?", in display order. */
export const OPEN_PRESETS = ['none', 'hour', 'morning', 'week', 'month', 'year', 'custom'];

/** Hour (local time) used by the "Tomorrow morning" preset. */
const MORNING_HOUR = 9;

function pad2(n) {
  return (n < 10 ? '0' : '') + n;
}

/** Add calendar months, clamping the day (Jan 31 + 1 month = Feb 28/29, not Mar 3). */
function addMonths(date, months) {
  const d = new Date(date.getTime());
  const day = d.getDate();
  d.setDate(1);
  d.setMonth(d.getMonth() + months);
  const lastDay = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
  d.setDate(Math.min(day, lastDay));
  return d;
}

/**
 * Resolve a preset to the moment the capsule opens (a Date, in the future),
 * relative to `now`. 'none' and 'custom' return null (no time lock / caller reads the input).
 */
export function presetOpenAt(preset, now) {
  const base = now || new Date();
  switch (preset) {
    case 'hour': return new Date(base.getTime() + 3600 * 1000);
    case 'morning': return new Date(base.getFullYear(), base.getMonth(), base.getDate() + 1, MORNING_HOUR, 0, 0, 0);
    case 'week': return new Date(base.getTime() + 7 * 86400 * 1000);
    case 'month': return addMonths(base, 1);
    case 'year': return addMonths(base, 12);
    default: return null;
  }
}

/** Date -> "YYYY-MM-DDTHH:MM" in local time (value / min of <input type="datetime-local">). */
export function toLocalInputValue(date) {
  return date.getFullYear() + '-' + pad2(date.getMonth() + 1) + '-' + pad2(date.getDate()) +
    'T' + pad2(date.getHours()) + ':' + pad2(date.getMinutes());
}

/** "YYYY-MM-DDTHH:MM[:SS]" (local time, as datetime-local gives it) -> Date; anything else -> null. */
export function parseLocalInputValue(value) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?/.exec(value || '');
  if (!m) return null;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5]), Number(m[6] || 0));
  return isNaN(d.getTime()) ? null : d;
}

/** Localized date + time for an open_at, e.g. "Mar 14, 2027, 8:00 PM". */
export function formatOpenAt(ctx, iso) {
  return ctx.ui.formatDate(iso, { year: 'numeric', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

export function isDesktop() {
  return !!(window.matchMedia && window.matchMedia('(min-width: 900px)').matches);
}
