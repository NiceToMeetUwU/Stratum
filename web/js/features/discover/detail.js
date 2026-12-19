// features/discover/detail.js — place detail panel: header, merchant credit,
// insider tip, tags, directions, the local-vs-traveler review summary (our key
// differentiator), the review form and the review list with role tabs. A hero
// image (photo_url) sits on top when the place has one.
//
// The review form previews `viewer_role` from GET /places/{id}: the role the
// signed-in user reviews THIS place with (relative to the place's location, not
// to where they stand). It never uses store.context.role.
//
// A locked hidden gem (place.locked, see ARCHITECTURE §1 "Unlock on site") gets a
// small locked card instead: category, area, rating summary, approximate distance
// and how to reveal it. Its reviews are never requested (the server would 403).
//
// An unverified local spot (place.verified === false: no local has reviewed it yet)
// says "Traveler tip by …" and a short note on how it becomes a local pick.
//
// An event gets a big countdown to its end at the top (countdown.js); its timer is
// stopped whenever the body is replaced (setBody) and when the panel closes.

import { createEventCountdown } from './countdown.js';
import { addedByLabel, awayLabel, backLink, categoryIcon, categoryLabel, directionsUrl, distanceFromMe, errorState, formatAvg, GEM_REVEAL_M, isLocked, isUnverified, isWideScreen, loadingState, placeHero, placeName } from './shared.js';

const PLACE_PANEL = 'discover-place';

const LIVE_DEBOUNCE_MS = 250; // a burst of live events (e.g. review + place change) = one reload
const INSIGHT_GAP = 0.3; // min avg difference to call one group "more enthusiastic"
const REVIEW_MAX = 1000;
const ROLE_TABS = ['all', 'local', 'traveler'];

export function createPlaceDetail(app) {
  const ctx = app.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;
  let view = null; // the open panel's state (null when closed)

  // ---- open / load ----------------------------------------------------------
  function open(placeId, opts) {
    const options = opts || {};
    const v = { placeId: placeId, back: options.back || null, tab: 'all', formOpen: false, viewerRole: null, loadSeq: 0,
      livePending: false, liveTimer: null };
    v.panel = ui.openPanel({
      id: PLACE_PANEL,
      title: t('core.loading'),
      content: loadingState(ctx),
      onClose: function () {
        v.offLive();
        clearTimeout(v.liveTimer);
        stopCountdown(v);
        if (view !== v) return;
        view = null;
        app.selectMarker(null);
      },
    });
    view = v;
    // New or edited reviews by anyone show up while the panel is open.
    v.offLive = ctx.live.subscribe('place:' + placeId, function (event) { onLive(v, event); });
    app.selectMarker(placeId);
    load(v, false);
  }

  /**
   * A live event for the open place. While the review form is open a reload would
   * wipe the draft, so it waits until the form closes (submit reloads anyway).
   */
  function onLive(v, event) {
    if (view !== v) return;
    if (event.kind === 'place_deleted') {
      ui.toast(t('discover.live.deleted'), { type: 'warning' });
      v.panel.close();
      return;
    }
    if (event.kind !== 'reviews_changed' && event.kind !== 'place_changed' && event.kind !== 'resync') return;
    if (v.formOpen) {
      v.livePending = true;
      return;
    }
    clearTimeout(v.liveTimer);
    v.liveTimer = setTimeout(function () {
      if (view === v && !v.formOpen) load(v, true);
    }, LIVE_DEBOUNCE_MS);
  }

  /**
   * Fetch place + reviews; keepScroll=true when refreshing after a change.
   * v.loadSeq is bumped on every call (e.g. a session switch triggers refresh()
   * synchronously), so a response for the previous account is dropped.
   *
   * Both requests send the current position (it decides whether a hidden gem is
   * revealed). Reviews are fetched alongside the place only when the cached copy
   * says it is not locked; otherwise only after the place comes back revealed.
   */
  async function load(v, keepScroll) {
    const seq = ++v.loadSeq;
    const pos = ctx.store.get().position;
    const params = pos ? { lat: pos.lat, lng: pos.lng } : null;
    const path = '/places/' + encodeURIComponent(v.placeId);
    const known = app.findPlace(v.placeId) || v.place;
    // Errors are captured so an unused request never becomes an unhandled rejection.
    const early = known && !isLocked(known)
      ? ctx.api.get(path + '/reviews', params).then(function (res) { return { res: res }; }, function (err) { return { err: err }; })
      : null;
    try {
      const detail = await ctx.api.get(path, params);
      if (view !== v || seq !== v.loadSeq) return; // closed, replaced or superseded meanwhile
      let reviews = [];
      if (!isLocked(detail.place)) {
        let got = early ? await early : null;
        // No early request, or it raced a lock change (403): ask again now that it is revealed.
        if (!got || (got.err && got.err.status === 403)) got = { res: await ctx.api.get(path + '/reviews', params) };
        if (got.err) throw got.err;
        if (view !== v || seq !== v.loadSeq) return;
        reviews = got.res.reviews || [];
      }
      v.place = detail.place;
      v.merchant = detail.merchant;
      v.viewerRole = detail.viewer_role || null;
      v.myReview = detail.my_review || null; // one review per person: then the form edits it
      v.reviews = reviews;
      v.livePending = false;
      app.updatePlace(v.place); // keeps the list's review summary (and lock state) fresh
      const scroll = keepScroll ? v.panel.body.scrollTop : 0;
      render(v);
      v.panel.body.scrollTop = scroll;
    } catch (err) {
      if (view !== v || seq !== v.loadSeq) return;
      renderError(v, err);
    }
  }

  function renderError(v, err) {
    const notFound = err && err.status === 404;
    v.panel.setTitle(t(notFound ? 'discover.place.notFound' : 'discover.place.loadFailed'));
    const retry = notFound ? null : function () {
      setBody(v, loadingState(ctx));
      load(v, false);
    };
    setBody(v, h('div', null, backLink(ctx, v.back), errorState(ctx, t(notFound ? 'discover.place.notFound' : 'discover.place.loadFailed'), retry)));
    if (!notFound) ui.toastError(err, t('discover.place.loadFailed'));
  }

  function stopCountdown(v) {
    if (v.countdown) v.countdown.stop();
    v.countdown = null;
  }

  function setBody(v, node) {
    stopCountdown(v); // render() sets the new body's countdown after this
    ctx.dom.clear(v.panel.body);
    v.panel.body.appendChild(node);
  }

  function render(v) {
    if (isLocked(v.place)) {
      renderLocked(v);
      return;
    }
    v.panel.setTitle(v.place.name);
    const countdown = createEventCountdown(ctx, v.place);
    setBody(v, h(
      'article',
      { class: 'discover-detail' },
      backLink(ctx, v.back),
      countdown ? countdown.el : null,
      placeHero(ctx, v.place),
      renderHeader(v.place),
      v.merchant ? renderMerchantLink(v) : renderLocalPick(v.place),
      v.place.description ? renderTip(v.place, v.merchant) : null, // new local spots: the text is their first review
      renderTags(v.place),
      renderActions(v.place),
      renderSummary(v.place.review_summary),
      renderCompose(v),
      renderReviews(v)
    ));
    v.countdown = countdown;
  }

  /** Locked hidden gem: what can be known from afar, and how to reveal the rest. */
  function renderLocked(v) {
    const place = v.place;
    v.panel.setTitle(placeName(t, place));
    const countdown = createEventCountdown(ctx, place);
    setBody(v, h(
      'article',
      { class: 'discover-detail discover-detail--locked' },
      backLink(ctx, v.back),
      countdown ? countdown.el : null,
      renderHeader(place),
      h(
        'section',
        { class: 'discover-locked-card' },
        h('p', { class: 'discover-locked-icon', 'aria-hidden': 'true' }, '🔒'),
        h('p', { class: 'discover-locked-hint' }, t('discover.locked.hint', { dist: ctx.geo.formatDistance(GEM_REVEAL_M) })),
        h('p', { class: 'discover-locked-sub muted' }, t('discover.locked.hidden'))
      ),
      h(
        'div',
        { class: 'discover-actions' },
        h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { showOnMap(place); } }, t('discover.locked.showArea'))
      ),
      renderSummary(place.review_summary)
    ));
    v.countdown = countdown;
  }

  // ---- place info -------------------------------------------------------------

  /**
   * On a phone the sheet covers the map, so close it first (as Footprints does).
   * Not while a review is being written: closing the panel would lose the draft.
   */
  function showOnMap(place) {
    if (!isWideScreen() && !(view && view.formOpen)) {
      ui.closePanel(PLACE_PANEL);
      app.selectMarker(place.id); // closing cleared the highlight: keep the pin easy to spot
    }
    app.focusPlace(place);
  }

  function renderHeader(place) {
    const locked = isLocked(place);
    const d = distanceFromMe(ctx, place);
    const sub = [place.area_label];
    if (d !== null && d !== undefined) sub.push(awayLabel(ctx, place, d));
    return h(
      'header',
      { class: 'discover-detail-head' },
      categoryIcon(ctx, place.category, 'lg', locked),
      h(
        'div',
        { class: 'discover-detail-meta' },
        h(
          'div',
          { class: 'discover-detail-chips' },
          h('span', { class: 'chip discover-cat-chip discover-cat--' + place.category }, categoryLabel(t, place.category)),
          place.hidden_gem ? h('span', { class: 'chip discover-gem-chip' }, '✨ ' + t('discover.gem.badge')) : null,
          locked ? h('span', { class: 'chip discover-locked-chip' }, t('discover.locked.badge')) : null
        ),
        h('p', { class: 'discover-detail-sub' }, sub.filter(Boolean).join(' · '))
      )
    );
  }

  function renderMerchantLink(v) {
    const merchant = v.merchant;
    const place = v.place;
    return h(
      'button',
      {
        type: 'button',
        class: 'discover-merchant-link',
        'on:click': function () {
          app.openMerchant(merchant.id, { back: { label: place.name, fn: function () { open(place.id); } } });
        },
      },
      h('span', { class: 'discover-merchant-link-icon', 'aria-hidden': 'true' }, '🏪'),
      h('span', { class: 'discover-merchant-link-text' }, t('discover.place.recommendedBy', { name: merchant.name })),
      h('span', { class: 'discover-merchant-link-arrow', 'aria-hidden': 'true' }, '›')
    );
  }

  /** A local spot: added by a user, not a shop (no profile page to link to). */
  function renderLocalPick(place) {
    const unverified = isUnverified(place);
    const pick = place.added_by
      ? h('div', { class: 'discover-merchant-link discover-local-pick' + (unverified ? ' is-unverified' : '') },
        ui.avatar(place.added_by, 24),
        h('span', { class: 'discover-merchant-link-text' }, addedByLabel(t, place)))
      : null;
    if (!unverified) return pick;
    return h('div', null, pick, h('p', { class: 'discover-unverified-note' }, '🧳 ' + t('discover.unverified.note')));
  }

  function renderTip(place, merchant) {
    const by = merchant ? merchant.name : (place.added_by ? place.added_by.display_name : '');
    return h(
      'figure',
      { class: 'discover-tip' },
      h('figcaption', { class: 'discover-tip-label' }, '💬 ' + t('discover.place.tipTitle')),
      h('blockquote', { class: 'discover-tip-quote' }, place.description),
      by ? h('p', { class: 'discover-tip-by' }, '— ' + by) : null
    );
  }

  function renderTags(place) {
    if (!place.tags || !place.tags.length) return null;
    return h('ul', { class: 'discover-tags' }, place.tags.map(function (tag) {
      return h('li', { class: 'chip discover-tag' }, '#' + tag);
    }));
  }

  function renderActions(place) {
    return h(
      'div',
      { class: 'discover-actions' },
      h('a', { class: 'btn btn--primary', href: directionsUrl(place), target: '_blank', rel: 'noopener noreferrer' }, t('discover.place.directions')),
      h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { showOnMap(place); } }, t('discover.place.showOnMap')),
      isMySpot(place) ? h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { app.editSpot(place); } }, t('discover.spot.edit')) : null,
      isMySpot(place) ? h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function (e) { deleteSpot(place, e.currentTarget); } }, t('discover.spot.delete')) : null
    );
  }

  /** A local spot the signed-in user added: they may edit or delete it. */
  function isMySpot(place) {
    const me = ctx.store.get().me;
    return !!me && !!place.added_by && place.added_by.id === me.id;
  }

  function deleteSpot(place, button) {
    ui.confirm(t('discover.spot.deleteConfirm', { name: place.name }), { okLabel: t('discover.spot.delete'), danger: true })
      .then(function (ok) {
        if (!ok) return null;
        button.disabled = true;
        return ctx.api.del('/places/' + encodeURIComponent(place.id)).then(function () {
          ui.toast(t('discover.spot.deleted', { name: place.name }), { type: 'success' });
          if (ui.currentPanel() === PLACE_PANEL) ui.closePanel(PLACE_PANEL);
          ctx.events.emit('data:changed', { kind: 'places' });
        });
      })
      .catch(function (err) {
        button.disabled = false;
        ui.toastError(err);
      });
  }

  // ---- review summary: local vs traveler ------------------------------------------
  function renderSummary(s) {
    const head = h(
      'div',
      { class: 'discover-summary-head' },
      h('h3', { class: 'discover-section-title' }, t('discover.summary.title')),
      s.count
        ? h('span', { class: 'discover-summary-overall' }, ui.stars(s.avg_rating), h('strong', null, formatAvg(s.avg_rating)), h('span', { class: 'muted' }, t('discover.summary.overall', { n: s.count })))
        : null
    );
    if (!s.count) {
      return h('section', { class: 'discover-summary' }, head, h('p', { class: 'discover-summary-empty' }, t('discover.summary.noReviews')));
    }
    const insight = summaryInsight(s);
    return h(
      'section',
      { class: 'discover-summary' },
      head,
      h('div', { class: 'discover-summary-split' }, groupScore('local', s.local_avg, s.local_count), groupScore('traveler', s.traveler_avg, s.traveler_count)),
      insight ? h('p', { class: 'discover-summary-insight' }, insight) : null
    );
  }

  /** "🏠 Local  ★4.5 (2)" with a proportional bar. */
  function groupScore(role, avg, count) {
    const hasAvg = count > 0 && avg !== null;
    return h(
      'div',
      { class: 'discover-group discover-group--' + role + (hasAvg ? '' : ' is-empty') },
      ui.roleBadge(role),
      h(
        'div',
        { class: 'discover-group-score' },
        h('span', { class: 'discover-group-avg' }, hasAvg ? '★' + formatAvg(avg) : '—'),
        h('span', { class: 'discover-group-count' }, hasAvg ? '(' + count + ')' : t('discover.summary.noRating'))
      ),
      h('div', { class: 'discover-group-bar', 'aria-hidden': 'true' }, h('span', { style: { width: (hasAvg ? (avg / 5) * 100 : 0) + '%' } }))
    );
  }

  function summaryInsight(s) {
    if (s.local_count && s.traveler_count) {
      const diff = s.local_avg - s.traveler_avg;
      if (diff >= INSIGHT_GAP) return '🏠 ' + t('discover.summary.localsLove');
      if (diff <= -INSIGHT_GAP) return '🧳 ' + t('discover.summary.travelersLove');
      return '🤝 ' + t('discover.summary.agree');
    }
    if (s.local_count) return '💎 ' + t('discover.summary.onlyLocals');
    if (s.traveler_count) return '🧳 ' + t('discover.summary.onlyTravelers');
    return null;
  }

  // ---- review form ----------------------------------------------------------------
  function renderCompose(v) {
    const me = ctx.store.get().me;
    if (!me) return h('p', { class: 'discover-note' }, t('discover.review.loginNote'));
    if (me.account_type === 'merchant') return h('p', { class: 'discover-note discover-note--merchant' }, t('discover.review.merchantNote'));

    const form = buildReviewForm(v);
    const toggle = h('button', { type: 'button', class: 'btn btn--block discover-write-btn', 'on:click': expand },
      t(v.myReview ? 'discover.review.edit' : 'discover.review.write'));
    function expand() {
      v.formOpen = true;
      toggle.hidden = true;
      form.el.hidden = false;
      form.focus();
    }
    form.onCancel = function () {
      v.formOpen = false;
      form.el.hidden = true;
      toggle.hidden = false;
      if (v.livePending) load(v, true); // catch up on what changed while the form was open
    };
    toggle.hidden = v.formOpen;
    form.el.hidden = !v.formOpen;
    return h('section', { class: 'discover-compose' }, toggle, form.el);
  }

  /** The review form: a new review, or (v.myReview set) the viewer's own one to edit. */
  function buildReviewForm(v) {
    const mine = v.myReview;
    const stars = ui.starInput(mine ? mine.rating : 0);
    const counter = h('span', { class: 'discover-counter' }, t('discover.review.counter', { n: mine ? mine.body.length : 0 }));
    const textarea = h('textarea', {
      class: 'textarea discover-review-input',
      rows: 4,
      maxlength: REVIEW_MAX,
      placeholder: t('discover.review.placeholder'),
      'aria-label': t('discover.review.placeholder'),
      value: mine ? mine.body : '',
      'on:input': function () { counter.textContent = t('discover.review.counter', { n: textarea.value.length }); },
    });
    // The role the review will be posted as: the server's viewer_role for this place.
    const roleSlot = h('span', { class: 'discover-role-slot' },
      v.viewerRole ? ui.roleBadge(v.viewerRole) : h('span', { class: 'muted' }, t('discover.review.roleUnknown')));

    const submit = h('button', { type: 'submit', class: 'btn btn--primary' }, t(mine ? 'discover.review.save' : 'discover.review.submit'));
    // Handle returned to renderCompose (which wires expand / cancel).
    const handle = { el: null, onCancel: null, focus: function () { textarea.focus(); } };
    const cancel = h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { if (handle.onCancel) handle.onCancel(); } }, t('core.cancel'));

    async function onSubmit(e) {
      e.preventDefault();
      const body = textarea.value.trim();
      if (!stars.get()) return ui.toast(t('discover.review.needRating'), { type: 'warning' }); // the text is optional
      setBusy(true);
      const path = '/places/' + encodeURIComponent(v.placeId) + '/reviews';
      try {
        // No lat/lng: the server derives author_role from the place's location.
        const res = mine
          ? await ctx.api.patch(path + '/' + encodeURIComponent(mine.id), { rating: stars.get(), body: body })
          : await ctx.api.post(path, { rating: stars.get(), body: body });
        ui.toast(t(mine ? 'discover.review.updated' : 'discover.review.posted', { role: t('core.role.' + res.review.author_role) }), { type: 'success' });
        v.formOpen = false;
        v.tab = 'all';
        ctx.events.emit('data:changed', { kind: 'reviews', placeId: v.placeId });
        load(v, true);
      } catch (err) {
        setBusy(false);
        if (err.status === 403 && !mine) ui.toast(t('discover.review.merchantNote'), { type: 'error' });
        else if (err.status === 409) {
          // Reviewed meanwhile (another tab): reload, so the form edits that review.
          ui.toast(t('discover.review.already'), { type: 'warning' });
          v.formOpen = false;
          load(v, true);
        } else ui.toastError(err);
      }
    }

    function setBusy(busy) {
      submit.disabled = busy;
      submit.textContent = t(busy ? (mine ? 'discover.review.saving' : 'discover.review.posting')
        : (mine ? 'discover.review.save' : 'discover.review.submit'));
    }

    handle.el = h(
      'form',
      { class: 'discover-review-form', 'on:submit': onSubmit },
      stars.el,
      textarea,
      h('div', { class: 'discover-review-form-meta' },
        h('p', { class: 'discover-role-line' }, t('discover.review.asPrefix'), ' ', roleSlot, ' ', t('discover.review.asSuffix')),
        counter
      ),
      h('div', { class: 'discover-form-actions' }, cancel, submit)
    );
    return handle;
  }

  // ---- reviews list -------------------------------------------------------------------
  function renderReviews(v) {
    const counts = { all: v.reviews.length, local: 0, traveler: 0 };
    v.reviews.forEach(function (r) { if (counts[r.author_role] !== undefined) counts[r.author_role] += 1; });

    const list = h('ul', { class: 'discover-reviews' });
    const tabs = ROLE_TABS.map(function (id) {
      return h('button', {
        type: 'button',
        class: 'segmented-btn discover-review-tab',
        dataset: { tab: id },
        'on:click': function () { v.tab = id; sync(); },
      }, t('discover.reviews.tab.' + id, { n: counts[id] }));
    });

    // Filtering is client-side: the list is small and already loaded.
    function sync() {
      tabs.forEach(function (tab) {
        const active = tab.dataset.tab === v.tab;
        tab.classList.toggle('is-active', active);
        tab.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
      ctx.dom.clear(list);
      const shown = v.reviews.filter(function (r) { return v.tab === 'all' || r.author_role === v.tab; });
      if (!shown.length) {
        list.appendChild(h('li', { class: 'empty-state discover-reviews-empty' }, t(v.reviews.length ? 'discover.reviews.emptyGroup' : 'discover.reviews.empty')));
      }
      shown.forEach(function (r) { list.appendChild(reviewItem(r)); });
    }
    sync();

    return h(
      'section',
      { class: 'discover-reviews-section' },
      h('h3', { class: 'discover-section-title' }, t('discover.reviews.title')),
      h('div', { class: 'segmented discover-review-tabs', role: 'group', 'aria-label': t('discover.reviews.title') }, tabs),
      list
    );
  }

  function reviewItem(r) {
    return h(
      'li',
      { class: 'discover-review discover-review--' + r.author_role },
      h(
        'div',
        { class: 'discover-review-head' },
        ui.avatar(r.user, 34),
        h(
          'div',
          { class: 'discover-review-who' },
          h('span', { class: 'discover-review-name' }, h('span', null, r.user.display_name), ui.roleBadge(r.author_role)),
          h('span', { class: 'discover-review-sub' }, ui.stars(r.rating), h('time', { datetime: r.created_at, title: ui.formatDate(r.created_at) }, ui.timeAgo(r.created_at)),
            r.edited_at ? h('span', { class: 'discover-review-edited', title: ui.formatDate(r.edited_at) }, t('discover.review.edited')) : null)
        )
      ),
      r.body ? h('p', { class: 'discover-review-body' }, r.body) : null
    );
  }

  // ---- public ---------------------------------------------------------------------------
  return {
    open: open,
    /** Re-fetch the open panel (e.g. after a session switch or data change). */
    refresh: function () { if (view) load(view, true); },
    /** Id of the place shown in the open panel, or null. */
    currentId: function () { return view ? view.placeId : null; },
  };
}
