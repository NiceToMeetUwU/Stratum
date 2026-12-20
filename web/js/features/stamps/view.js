// features/stamps/view.js — DOM for the stamp collection: the area card (slots), the
// overview of every area, progress bars, badges and the collect animation.
// Pure builders on top of ctx (no state, no requests). Place names go in as text only.
// The stamps themselves are drawn by art.js, each area in its own ink (--stamps-ink).

import { dateLabel, frameChoices, goldSeal, inkOf, stampArt } from './art.js';

const CELEBRATE_MS = 1900; // matches the stamps-thump animation in stamps.css

/** The area's name in the UI language (stamps.area.<id>), else the API's English name. */
export function areaName(t, area) {
  const key = 'stamps.area.' + area.id;
  const name = t(key);
  return name === key ? area.name : name;
}

export function percentOf(area) {
  return area.total ? Math.round((100 * area.collected_count) / area.total) : 0;
}

/** The stamp symbol of an area not complete yet: an empty stamp ring in the area's ink. */
export function badgeIcon(ctx) {
  return ctx.dom.h('span', { class: 'stamps-icon', 'aria-hidden': 'true' }, '★');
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

/** The area's ink as the --stamps-ink of a card or row (progress bar, stamp symbol). */
function inkStyle(area) {
  return { '--stamps-ink': inkOf(area.id) };
}

/** One collected stamp: its artwork in the area's ink, with its frame from frameChoices. */
function stampMark(ctx, stamp, area, frame) {
  return ctx.dom.h('span', { class: 'stamps-mark', 'aria-hidden': 'true' }, stampArt(stamp, inkOf(area.id), frame));
}

function textEl(ctx, tag, cls, text) {
  return ctx.dom.h(tag, { class: cls }, text);
}

/** total slots: the collected stamps first, then a "?" for every stamp still hidden. */
export function slotGrid(ctx, area) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const slots = [];
  const frames = frameChoices(area.stamps);
  area.stamps.forEach(function (stamp) {
    slots.push(h(
      'li',
      { class: 'stamps-slot stamps-slot--found' },
      stampMark(ctx, stamp, area, frames[stamp.place_id]),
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
      h('span', { class: 'stamps-seal', 'aria-hidden': 'true' }, goldSeal(name, dateLabel(area.completed_at))),
      h('div', null,
        textEl(ctx, 'strong', 'stamps-card-badge-title', t('stamps.card.badge')),
        area.completed_at ? textEl(ctx, 'span', 'stamps-card-badge-date',
          t('stamps.card.badgeOn', { date: ctx.ui.formatDate(area.completed_at) })) : null)
    )
    : null;
  return h(
    'div',
    { class: 'stamps-card', style: inkStyle(area) },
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
        {
          type: 'button', class: ['stamps-row', area.complete ? 'stamps-row--complete' : null], style: inkStyle(area),
          'on:click': function () { onOpen(area); },
        },
        area.complete ? h('span', { class: 'stamps-seal stamps-seal--small', 'aria-hidden': 'true' }, goldSeal()) : badgeIcon(ctx),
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

/**
 * The "stamp pressed onto the page" animation for a newly collected stamp (none with
 * reduced motion). area: the StampArea of the check that collected it (its ink), or null.
 */
export function celebrate(ctx, stamp, area) {
  if (reducedMotion()) return;
  const h = ctx.dom.h;
  const el = h(
    'div',
    { class: 'stamps-celebrate', 'aria-hidden': 'true' },
    h('div', { class: 'stamps-celebrate-stamp' },
      stampArt(stamp, inkOf(area ? area.id : null), area ? frameChoices(area.stamps)[stamp.place_id] : null))
  );
  document.body.appendChild(el);
  window.setTimeout(function () { el.remove(); }, CELEBRATE_MS);
}
