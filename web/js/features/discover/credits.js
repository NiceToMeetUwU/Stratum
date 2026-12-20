// features/discover/credits.js — the credit line under a place photo. The curated places'
// photos are freely licensed (CC BY / BY-SA / CC0 / public domain) and must name their
// author and licence: web/assets/places/credits.json holds { place_id: {author, license,
// source_page} }. It is loaded once, on first use; places without an entry get no line.

const CREDITS_URL = '/assets/places/credits.json';
let creditsPromise = null;

function loadCredits() {
  if (!creditsPromise) {
    creditsPromise = fetch(CREDITS_URL, { credentials: 'same-origin' })
      .then(function (res) { return res.ok ? res.json() : {}; })
      .catch(function () { return {}; });
  }
  return creditsPromise;
}

/**
 * "Photo: author (licence)" linking to the photo's source page, as a hidden <p> that is
 * filled in when the credits arrive. A one-time static load: a panel re-rendered in the
 * meantime just drops its old, detached element, so there is nothing to guard.
 */
export function photoCredit(ctx, place) {
  const h = ctx.dom.h;
  const el = h('p', { class: 'discover-hero-credit', hidden: true });
  loadCredits().then(function (credits) {
    const credit = credits && credits[place.id];
    if (!credit) return;
    el.appendChild(h(
      'a',
      { href: credit.source_page, target: '_blank', rel: 'noopener noreferrer' },
      ctx.t('discover.photoCredit', { author: credit.author, license: credit.license })
    ));
    el.hidden = false;
  });
  return el;
}
