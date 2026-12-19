// features/capsules/detail.js — the capsule panel (GET /capsules/{id}).
//   locked   → friendly lock message, "show on map", on-site explanation
//   approx   → someone else's capsule before the user reaches it: "somewhere around here",
//              the author's place label as a hint, "walk into the circle to open it"
//   unlocked → letter body, reactions bar, comments + composer
//   author   → delete button
// All user text goes through h()/textContent.
// Loads are sequence-guarded: a response for an older position / capsule / panel is dropped.

import {
  EMOJI, PANEL_IDS, capsuleStatus, formatAway, formatOpenAt, isApprox, isDesktop, reactionTotal,
  statusChip, visibilityChip,
} from './util.js';

const COMMENT_MAX = 500;

export function createDetail(feature) {
  const ctx = feature.ctx;
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;

  // The open panel: {id, panel, capsule, loading, reactionsHost, commentsHost}; null when closed.
  let current = null;
  let loadSeq = 0;

  function isCurrent(id) {
    return !!current && current.id === id;
  }

  function capsulePath(id, suffix) {
    return '/capsules/' + encodeURIComponent(id) + (suffix || '');
  }

  // ---- open / load -------------------------------------------------------

  function open(id) {
    // New comments and reactions by others show up while the capsule is open.
    const offLive = ctx.live.subscribe('capsule:' + id, function (event) {
      if (event.kind === 'comments_changed' || event.kind === 'resync') liveRefresh(id);
    });
    const panel = ui.openPanel({
      id: PANEL_IDS.detail,
      title: t('capsules.detail.title'),
      content: loadingView(),
      onClose: function () {
        offLive();
        if (current && current.panel === panel) current = null;
      },
    });
    current = { id: id, panel: panel, capsule: null };
    return load(id);
  }

  /**
   * Refetch after a live event. When the capsule was and still is open (unlocked), only
   * the reactions and comments are redrawn, so a comment draft survives; otherwise the
   * whole view. Its own sequence number: a live refresh never cancels a full load.
   */
  let liveSeq = 0;
  async function liveRefresh(id) {
    const pos = feature.position();
    if (!pos || !isCurrent(id) || current.loading || !current.capsule) return;
    const seq = ++liveSeq;
    let res;
    try {
      res = await ctx.api.get(capsulePath(id), { lat: pos.lat, lng: pos.lng });
    } catch (err) {
      return; // the next event or a manual reopen will catch up
    }
    if (seq !== liveSeq || !isCurrent(id) || current.loading) return;
    const before = current.capsule;
    current.capsule = res.capsule;
    if (before.is_unlocked && res.capsule.is_unlocked && current.commentsHost) {
      renderReactions();
      renderComments();
    } else {
      render();
    }
    feature.patchSummary(id, { comment_count: res.capsule.comment_count, reaction_counts: res.capsule.reaction_counts });
  }

  async function load(id) {
    const pos = feature.position();
    if (!pos || !isCurrent(id)) return;
    const seq = ++loadSeq;
    current.loading = true;
    try {
      const res = await ctx.api.get(capsulePath(id), { lat: pos.lat, lng: pos.lng });
      if (seq !== loadSeq || !isCurrent(id)) return;
      current.loading = false;
      current.capsule = res.capsule;
      render();
    } catch (err) {
      if (seq !== loadSeq || !isCurrent(id)) return;
      current.loading = false;
      ui.toastError(err, err.status === 404 ? t('capsules.detail.loadFailed') : null);
      if (err.status === 404) close();
      else showError(id);
    }
  }

  function close() {
    loadSeq++; // drop an in-flight load for the closed panel
    ui.closePanel(PANEL_IDS.detail);
    current = null;
  }

  /** On a phone the sheet covers the map, so close it first (as Footprints does). */
  function showOnMap(c) {
    if (!isDesktop()) close();
    feature.showOnMap(c);
  }

  /**
   * The position changed. A load still in flight was computed for the old position
   * (its lock state may be wrong now): restart it right away with the new one.
   * A capsule already shown is re-checked by syncWith() after the list reloads.
   */
  function onPositionChanged() {
    if (current && current.loading) load(current.id);
  }

  /** Keep the open panel in sync after the list was re-fetched (position / data changes). */
  function syncWith(list) {
    if (!current) return;
    const fresh = list.filter(function (c) { return c.id === current.id; })[0];
    if (!fresh) return close(); // deleted or no longer visible
    if (!current.capsule) {
      if (!current.loading) load(current.id); // the first load failed: try again with fresh data
      return;
    }
    const shown = current.capsule;
    const lockChanged = fresh.is_unlocked !== shown.is_unlocked || fresh.lock_reason !== shown.lock_reason;
    const distanceChanged = !fresh.is_unlocked && fresh.distance_m !== shown.distance_m;
    const spotChanged = isApprox(fresh) !== isApprox(shown); // exact spot revealed (or hidden again)
    if (lockChanged || distanceChanged || spotChanged) load(current.id);
  }

  // ---- views -------------------------------------------------------------

  function loadingView() {
    return h('div', { class: 'capsule-loading' }, h('span', { class: 'spinner', 'aria-hidden': 'true' }), t('capsules.detail.loading'));
  }

  function showError(id) {
    replaceBody(h('div', { class: 'empty-state capsule-error' },
      h('p', null, t('capsules.detail.loadFailed')),
      h('button', { type: 'button', class: 'btn btn--sm', 'on:click': function () { replaceBody(loadingView()); load(id); } }, t('core.retry'))
    ));
  }

  function replaceBody(node) {
    if (!current) return;
    ctx.dom.clear(current.panel.body);
    current.panel.body.appendChild(node);
  }

  function render() {
    const c = current.capsule;
    current.panel.setTitle(c.title);
    const view = h('article', { class: 'capsule-detail capsule-detail--' + capsuleStatus(c) },
      headView(c),
      c.is_unlocked ? unlockedView(c) : lockedView(c),
      c.is_mine ? deleteButton(c) : null
    );
    replaceBody(view);
  }

  function headView(c) {
    const meta = t('capsules.detail.meta', {
      place: c.place_label || '',
      date: ui.formatDate(c.created_at),
      ago: ui.timeAgo(c.created_at),
    });
    return h('header', { class: 'capsule-head' },
      ui.avatar(c.user, 40),
      h('div', { class: 'capsule-head-text' },
        h('div', { class: 'capsule-head-author' }, t('capsules.detail.byline', { name: c.user.display_name })),
        h('div', { class: 'capsule-head-meta' }, meta),
        h('div', { class: 'capsule-head-chips' },
          visibilityChip(ctx, c),
          statusChip(ctx, c),
          c.is_mine ? h('span', { class: 'chip chip--accent' }, t('capsules.mine')) : null)
      )
    );
  }

  function lockedView(c) {
    const notYet = c.lock_reason === 'not_yet';
    const openDate = c.open_at ? formatOpenAt(ctx, c.open_at) : '';
    const opensLater = c.open_at && new Date(c.open_at).getTime() > Date.now();
    const lines = [];
    if (isApprox(c)) {
      lines.push(h('p', { class: 'capsule-locked-msg' }, t('capsules.approx.where', { away: formatAway(ctx, c) })));
      if (c.place_label) {
        lines.push(h('p', { class: 'capsule-approx-hint' },
          t('capsules.approx.hint', { name: c.user.display_name, place: c.place_label })));
      }
      lines.push(h('p', { class: 'capsule-locked-sub' },
        t('capsules.approx.getCloser')));
      if (opensLater) lines.push(h('p', { class: 'capsule-locked-sub' }, t('capsules.locked.alsoNotYet', { date: openDate })));
    } else if (notYet) {
      lines.push(h('p', { class: 'capsule-locked-msg' }, t('capsules.locked.notYet', { date: openDate })));
      lines.push(h('p', { class: 'capsule-locked-countdown' },
        h('time', { datetime: c.open_at }, t('capsules.locked.countdown', { relative: ui.timeAgo(c.open_at) }))));
      lines.push(h('p', { class: 'capsule-locked-sub' }, t('capsules.locked.notYetHint')));
    } else {
      const remaining = Math.max(1, c.distance_m - c.unlock_radius_m);
      lines.push(h('p', { class: 'capsule-locked-msg' }, t('capsules.locked.tooFar', {
        distance: ctx.geo.formatDistance(remaining),
        radius: c.unlock_radius_m,
      })));
      if (opensLater) lines.push(h('p', { class: 'capsule-locked-sub' }, t('capsules.locked.alsoNotYet', { date: openDate })));
    }
    if (c.has_photo) lines.push(h('p', { class: 'capsule-locked-sub' }, t('capsules.locked.hasPhoto')));
    const reactions = reactionTotal(c.reaction_counts);
    if (c.comment_count || reactions) {
      lines.push(h('p', { class: 'capsule-locked-waiting' }, t('capsules.locked.waiting', { comments: c.comment_count, reactions: reactions })));
    }
    return h('section', { class: 'capsule-locked' },
      h('div', { class: 'capsule-locked-icon', 'aria-hidden': 'true' }, isApprox(c) ? '🧭' : (notYet ? '⏳' : '🔒')),
      lines,
      h('button', { type: 'button', class: 'btn btn--primary', 'on:click': function () { showOnMap(c); } }, t('capsules.locked.showOnMap')),
      h('p', { class: 'capsule-locked-explain' }, t('capsules.locked.explain'))
    );
  }

  function unlockedView(c) {
    // Hosts are re-rendered in place so a comment draft survives reaction toggles.
    current.reactionsHost = h('div', { class: 'capsule-reactions', role: 'group', 'aria-label': t('capsules.reactions.label') });
    current.commentsTitle = h('h3', { class: 'section-title' });
    current.commentsHost = h('div', { class: 'capsule-comments-list' });
    renderReactions();
    renderComments();
    // photo_url is a signed link that expires after an hour: hide the picture if it fails.
    const photo = c.photo_url
      ? h('figure', { class: 'capsule-photo' },
        h('img', {
          src: c.photo_url,
          alt: t('capsules.detail.photoAlt', { title: c.title }),
          loading: 'lazy',
          decoding: 'async',
          'on:error': function (e) { e.target.parentNode.hidden = true; },
        }))
      : null;
    return h('div', { class: 'capsule-open' },
      photo,
      h('div', { class: 'capsule-letter' }, c.body || ''),
      current.reactionsHost,
      h('section', { class: 'capsule-comments' }, current.commentsTitle, current.commentsHost, composer(c))
    );
  }

  // ---- reactions -----------------------------------------------------------

  function renderReactions() {
    const c = current.capsule;
    const host = current.reactionsHost;
    ctx.dom.clear(host);
    EMOJI.forEach(function (emoji) {
      const n = c.reaction_counts[emoji] || 0;
      const mine = c.my_reactions.indexOf(emoji) >= 0;
      host.appendChild(h('button', {
        type: 'button',
        class: 'capsule-reaction' + (mine ? ' is-mine' : ''),
        'aria-pressed': mine ? 'true' : 'false',
        'on:click': function () { toggleReaction(emoji); },
      },
      h('span', { class: 'capsule-reaction-emoji', 'aria-hidden': 'true' }, emoji),
      h('span', { class: 'capsule-reaction-count' }, n ? String(n) : ''),
      h('span', { class: 'sr-only' }, emoji + ' ' + n)));
    });
  }

  /** Localized 403 text (server details are English only; the reload shows the exact reason). */
  function lockedMessage() {
    const c = current && current.capsule;
    return t('capsules.lockedAction', { radius: c ? c.unlock_radius_m : '' });
  }

  async function toggleReaction(emoji) {
    const id = current.id;
    const pos = feature.position();
    setDisabled(current.reactionsHost, true);
    try {
      const res = await ctx.api.post(capsulePath(id, '/reactions'), { emoji: emoji, lat: pos.lat, lng: pos.lng });
      if (!isCurrent(id) || !current.reactionsHost) return;
      current.capsule.reaction_counts = res.reaction_counts;
      current.capsule.my_reactions = res.my_reactions;
      renderReactions();
      feature.patchSummary(id, { reaction_counts: res.reaction_counts });
    } catch (err) {
      ui.toastError(err, err.status === 403 ? lockedMessage() : t('capsules.reactionFailed'));
      if (!isCurrent(id)) return;
      // 403 = no longer unlocked here, 404 = gone: reload to show the real state.
      if (err.status === 403 || err.status === 404) load(id);
      else setDisabled(current.reactionsHost, false);
    }
  }

  // ---- comments ------------------------------------------------------------

  function renderComments() {
    const c = current.capsule;
    const host = current.commentsHost;
    ctx.dom.clear(host);
    current.commentsTitle.textContent = t('capsules.comments.title', { n: c.comments.length });
    if (!c.comments.length) {
      host.appendChild(h('p', { class: 'capsule-comments-empty' }, t('capsules.comments.empty')));
      return;
    }
    c.comments.forEach(function (cm) {
      host.appendChild(h('div', { class: 'capsule-comment' },
        ui.avatar(cm.user, 28),
        h('div', { class: 'capsule-comment-main' },
          h('div', { class: 'capsule-comment-head' },
            h('span', { class: 'capsule-comment-name' }, cm.user.display_name),
            h('time', { class: 'capsule-comment-time', datetime: cm.created_at, title: ui.formatDate(cm.created_at) }, ui.timeAgo(cm.created_at))),
          h('p', { class: 'capsule-comment-body' }, cm.body))));
    });
  }

  function composer(c) {
    const input = h('textarea', {
      class: 'textarea capsule-composer-input',
      rows: 2,
      maxlength: COMMENT_MAX,
      placeholder: t('capsules.comments.placeholder'),
      'aria-label': t('capsules.comments.placeholder'),
    });
    const send = h('button', { type: 'submit', class: 'btn btn--primary btn--sm' }, t('capsules.comments.send'));
    const form = h('form', { class: 'capsule-composer' }, input, send);
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      submitComment(c.id, input, send);
    });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        submitComment(c.id, input, send);
      }
    });
    return form;
  }

  async function submitComment(id, input, send) {
    const body = input.value.trim();
    if (!body || send.disabled) return;
    const pos = feature.position();
    send.disabled = true;
    try {
      const res = await ctx.api.post(capsulePath(id, '/comments'), { body: body, lat: pos.lat, lng: pos.lng });
      input.value = '';
      if (!isCurrent(id) || !current.commentsHost) return;
      current.capsule.comments.push(res.comment);
      current.capsule.comment_count = current.capsule.comments.length;
      renderComments();
      feature.patchSummary(id, { comment_count: current.capsule.comment_count });
      ui.toast(t('capsules.comments.sent'), { type: 'success' });
    } catch (err) {
      ui.toastError(err, err.status === 403 ? lockedMessage() : t('capsules.comments.failed'));
      if (err.status === 403 && isCurrent(id)) load(id);
    } finally {
      send.disabled = false;
    }
  }

  // ---- delete --------------------------------------------------------------

  function deleteButton(c) {
    return h('div', { class: 'capsule-danger' },
      h('button', { type: 'button', class: 'btn btn--ghost btn--sm capsule-delete', 'on:click': function () { removeCapsule(c); } }, t('capsules.delete')));
  }

  async function removeCapsule(c) {
    const ok = await ui.confirm(t('capsules.deleteConfirm', { title: c.title }), { danger: true, okLabel: t('core.delete') });
    if (!ok) return;
    try {
      await ctx.api.del(capsulePath(c.id));
      if (isCurrent(c.id)) close();
      ui.toast(t('capsules.deleted'), { type: 'success' });
      feature.notifyChanged();
    } catch (err) {
      ui.toastError(err, t('capsules.deleteFailed'));
    }
  }

  function setDisabled(host, disabled) {
    if (!host) return;
    Array.prototype.forEach.call(host.querySelectorAll('button'), function (b) { b.disabled = disabled; });
  }

  return {
    open: open,
    close: close,
    syncWith: syncWith,
    onPositionChanged: onPositionChanged,
  };
}
