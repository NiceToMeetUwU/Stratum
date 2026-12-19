// features/stamps/view.js — DOM for the stamp collection: the area card (slots), the
// overview of every area, progress bars, badges and the collect animation.
// Pure builders on top of ctx (no state, no requests). Place names go in as text only.

// Placeholder designs: every collected stamp is a round ink stamp with its category's
// emoji until each stamp gets its own artwork.
const CATEGORY_EMOJI = {
  food: '🍜', cafe: '☕', nature: '🌿', culture: '⛩️', shop: '🛍️', nightlife: '🏮', stay: '🛏️', other: '📍',
};
const CELEBRATE_MS = 1900; // matches the stamps-thump animation in stamps.css

export function categoryEmoji(category) {
  return CATEGORY_EMOJI[category] || '📍';
}

/** The area's name in the UI language (stamps.area.<id>), else the API's English name. */
export function areaName(t, area) {
  const key = 'stamps.area.' + area.id;
  const name = t(key);
  return name === key ? area.name : name;
}

export function percentOf(area) {
  return area.total ? Math.round((100 * area.collected_count) / area.total) : 0;
}

/** The stamp symbol (an empty stamp ring) or, for a complete area, the gold badge. */
export function badgeIcon(ctx, complete, extraClass) {
  return ctx.dom.h(
    'span',
    { class: ['stamps-icon', complete ? 'stamps-icon--gold' : null, extraClass || null], 'aria-hidden': 'true' },
    '★'
  );
}

export function progressBar(ctx, area, label) {
  const h = ctx.dom.h;
  const percent = percentOf(area);
  return h(
    'div',
    {
      class: ['stamps-bar', area.complete ? 'stamps-bar--gold' : null],
      role: 'progressbar',
      'aria-valuemin': 0,
      'aria-valuemax': 100,
      'aria-valuenow': percent,
      'aria-label': label || null,
    },
    h('span', { class: 'stamps-bar-fill', style: { width: percent + '%' } })
  );
}

/** One collected stamp: the ink ring with the category emoji. */
function stampMark(ctx, stamp, index) {
  return ctx.dom.h(
    'span',
    { class: 'stamps-mark', style: { '--stamps-tilt': ((index % 3) - 1) * 6 + 'deg' }, 'aria-hidden': 'true' },
    textEl(ctx, 'span', 'stamps-mark-emoji', categoryEmoji(stamp.category))
  );
}

function textEl(ctx, tag, cls, text) {
  return ctx.dom.h(tag, { class: cls }, text);
}

/** total slots: the collected stamps first, then a "?" for every stamp still hidden. */
export function slotGrid(ctx, area) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const slots = [];
  area.stamps.forEach(function (stamp, i) {
    slots.push(h(
      'li',
      { class: 'stamps-slot stamps-slot--found' },
      stampMark(ctx, stamp, i),
      textEl(ctx, 'span', 'stamps-slot-name', stamp.name),
      textEl(ctx, 'span', 'stamps-slot-date', t('stamps.card.collectedOn', { date: ctx.ui.formatDate(stamp.collected_at) }))
    ));
  });
  for (let i = area.stamps.length; i < area.total; i++) {
    slots.push(h(
      'li',
      { class: 'stamps-slot stamps-slot--missing' },
      h('span', { class: 'stamps-mark stamps-mark--missing', 'aria-hidden': 'true' }, '?'),
      textEl(ctx, 'span', 'stamps-slot-name', t('stamps.card.missing'))
    ));
  }
  return h('ol', { class: 'stamps-slots' }, slots);
}

/** The enlarged card of one area: progress, badge and its slots. */
export function areaCard(ctx, area, onAll) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const name = areaName(t, area);
  const head = area.complete
    ? h(
      'div',
      { class: 'stamps-card-badge' },
      badgeIcon(ctx, true, 'stamps-icon--large'),
      h('div', null,
        textEl(ctx, 'strong', 'stamps-card-badge-title', t('stamps.card.badge')),
        area.completed_at ? textEl(ctx, 'span', 'stamps-card-badge-date',
          t('stamps.card.badgeOn', { date: ctx.ui.formatDate(area.completed_at) })) : null)
    )
    : null;
  return h(
    'div',
    { class: 'stamps-card' },
    head,
    h(
      'div',
      { class: 'stamps-card-progress' },
      textEl(ctx, 'span', 'stamps-card-count', t('stamps.card.progress', { n: area.collected_count, total: area.total })),
      textEl(ctx, 'span', 'stamps-card-percent', percentOf(area) + '%')
    ),
    progressBar(ctx, area, name),
    area.total ? slotGrid(ctx, area) : textEl(ctx, 'p', 'stamps-card-empty', t('stamps.card.empty')),
    area.complete ? null : textEl(ctx, 'p', 'stamps-card-hint', t('stamps.card.hint')),
    onAll ? h('button', { type: 'button', class: 'btn btn--ghost stamps-card-all', 'on:click': onAll }, t('stamps.card.all')) : null
  );
}

/** Every area as a row (badge, name, progress); a click opens that area's card. */
export function overviewList(ctx, areas, onOpen) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const badges = areas.filter(function (a) { return a.complete; }).length;
  return h(
    'div',
    { class: 'stamps-overview' },
    textEl(ctx, 'p', 'stamps-overview-intro', t('stamps.overview.intro')),
    textEl(ctx, 'p', 'stamps-overview-badges', t('stamps.overview.badges', { n: badges, total: areas.length })),
    h('ul', { class: 'stamps-overview-list' }, areas.map(function (area) {
      const name = areaName(t, area);
      return h('li', null, h(
        'button',
        { type: 'button', class: ['stamps-row', area.complete ? 'stamps-row--complete' : null], 'on:click': function () { onOpen(area); } },
        badgeIcon(ctx, area.complete),
        h('span', { class: 'stamps-row-main' },
          textEl(ctx, 'span', 'stamps-row-name', name),
          progressBar(ctx, area, name)),
        textEl(ctx, 'span', 'stamps-row-count', t('stamps.overview.count', { n: area.collected_count, total: area.total }))
      ));
    }))
  );
}

function reducedMotion() {
  return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** The "stamp pressed onto the page" animation for a newly collected stamp (none with reduced motion). */
export function celebrate(ctx, stamp) {
  if (reducedMotion()) return;
  const h = ctx.dom.h;
  const el = h(
    'div',
    { class: 'stamps-celebrate', 'aria-hidden': 'true' },
    h('div', { class: 'stamps-celebrate-stamp' },
      textEl(ctx, 'span', 'stamps-celebrate-emoji', categoryEmoji(stamp.category)),
      textEl(ctx, 'span', 'stamps-celebrate-name', stamp.name))
  );
  document.body.appendChild(el);
  window.setTimeout(function () { el.remove(); }, CELEBRATE_MS);
}
