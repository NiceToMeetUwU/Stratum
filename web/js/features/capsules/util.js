// features/capsules/util.js — small helpers shared by the capsule modules.

// Allowed reactions, same order as the backend (docs/API.md).
export const EMOJI = ['❤️', '🥹', '😂', '🙌', '🌸'];

// Map glyph per display status.
export const GLYPHS = { unlocked: '💌', locked: '🔒', notyet: '⏳' };

export const PANEL_IDS = { detail: 'capsule-detail', list: 'capsule-list', create: 'capsule-create' };

/** 'unlocked' | 'locked' (too far) | 'notyet' (on site, but before open_at). */
export function capsuleStatus(c) {
  if (c.is_unlocked) return 'unlocked';
  return c.lock_reason === 'not_yet' ? 'notyet' : 'locked';
}

/** Chip "👥 好友可見" / "🔒 只有我". */
export function visibilityChip(ctx, c) {
  return ctx.dom.h(
    'span',
    { class: 'chip capsule-vis capsule-vis--' + c.visibility },
    ctx.t('capsules.visibility.' + c.visibility)
  );
}

/** Chip with the lock status (已解鎖 / 未解鎖 / 尚未到開啟時間). */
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

/** "YYYY-MM-DD" (local) → ISO string at local midnight; '' → null. */
export function localDateToIso(value) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '');
  if (!m) return null;
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])).toISOString();
}

/** Today's local date as "YYYY-MM-DD" (for <input type="date" min>). */
export function todayLocal() {
  const d = new Date();
  const pad = function (n) { return (n < 10 ? '0' : '') + n; };
  return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
}

export function isDesktop() {
  return !!(window.matchMedia && window.matchMedia('(min-width: 900px)').matches);
}
