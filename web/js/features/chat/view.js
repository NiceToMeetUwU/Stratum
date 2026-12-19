// features/chat/view.js — DOM for the chat panel: status row, role filter,
// message list (auto-scroll + "new messages" pill) and the composer.
// Pure view: it never calls the API; index.js passes data in and handles actions.
//
//   const view = createChatView(ctx, { initialFilter, maxChars, quickPrompts, onSend(text) → Promise, onFilter(f), onRetry(),
//                                      onlineKey?, credit? (default true), headExtra? (element), emptyKey? })
//   view.el · view.setOnline(n) · view.setStatus(status, info) · view.setRole(me, context)
//   view.setBlocked(text|null)   disable the composer with a reason (e.g. too far from a pop-up chat)
//   view.renderMessages({ messages, total, myId, filter, loadState, roomLabel, forceScroll })

const FILTERS = ['all', 'local', 'traveler'];
const NEAR_BOTTOM_PX = 80;
const COUNTER_FROM = 0.8; // show the character counter from 80% of the limit
const MAX_INPUT_PX = 120;

export function createChatView(ctx, opts) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;
  let filter = opts.initialFilter || 'all'; // mirrors index.js state.filter across reopenings
  let sending = false;
  let lastIds = [];
  let blocked = null; // reason the composer is disabled (pop-up chats: too far), or null
  let signedIn = false;

  // ---- status row + filters ---------------------------------------------------
  const onlineEl = h('span', { class: 'chat-online', hidden: true });
  const statusEl = h('span', { class: 'chat-status', 'aria-live': 'polite' });
  const filterButtons = FILTERS.map(function (f) {
    return h('button', {
      type: 'button',
      class: 'segmented-btn chat-filter-btn',
      dataset: { filter: f },
      'on:click': function () { setFilter(f); },
    }, t('chat.filter.' + f));
  });
  const head = h('div', { class: 'chat-head' },
    h('div', { class: 'chat-status-row' }, onlineEl, statusEl),
    h('div', { class: 'segmented chat-filters', role: 'group', 'aria-label': t('chat.filter.label') }, filterButtons),
    opts.headExtra || null
  );

  // ---- message list -----------------------------------------------------------
  const listEl = h('ol', { class: 'chat-list', 'aria-label': t('chat.title') });
  const scroller = h('div', { class: 'chat-scroller', tabindex: '0', 'on:scroll': onScroll }, listEl);
  const newPill = h('button', { type: 'button', class: 'chat-new-pill', hidden: true, 'on:click': function () { scrollToBottom(true); } }, t('chat.newMessages'));
  const listWrap = h('div', { class: 'chat-list-wrap' }, scroller, newPill);

  // ---- composer ---------------------------------------------------------------
  const roleLine = h('div', { class: 'chat-speaking-as' });
  const blockedLine = h('div', { class: 'chat-blocked', hidden: true });
  const quickChips = (opts.quickPrompts || []).map(function (text) {
    return h('button', { type: 'button', class: 'chat-quick-chip', 'on:click': function () { submit(text); } }, text);
  });
  const quickBar = h('div', { class: 'chat-quick', role: 'group', 'aria-label': t('chat.quickLabel') }, quickChips);
  const input = h('textarea', {
    class: 'chat-input',
    rows: '1',
    maxlength: String(opts.maxChars),
    placeholder: t('chat.placeholder'),
    'aria-label': t('chat.inputLabel'),
    'on:input': onInput,
    'on:keydown': onKeyDown,
  });
  const counter = h('span', { class: 'chat-counter', hidden: true, 'aria-live': 'polite' });
  const sendBtn = h('button', { type: 'submit', class: 'btn btn--primary chat-send', disabled: true }, t('chat.send'));
  const form = h('form', { class: 'chat-form', 'on:submit': function (e) { e.preventDefault(); submit(input.value); } },
    input, sendBtn);
  const composer = h('div', { class: 'chat-composer' }, blockedLine, roleLine, quickBar, form, counter);

  // CC BY 4.0 credit for the area boundaries the area rooms are cut from.
  const credit = opts.credit === false ? null : h('p', { class: 'chat-credit' }, t('chat.credit'));
  const el = h('div', { class: 'chat-panel' }, head, listWrap, composer, credit);
  updateFilterButtons();

  // ---- filter -------------------------------------------------------------------
  function setFilter(f) {
    if (f === filter) return;
    filter = f;
    updateFilterButtons();
    opts.onFilter(f);
  }

  function updateFilterButtons() {
    filterButtons.forEach(function (btn) {
      const active = btn.dataset.filter === filter;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
  }

  // ---- scrolling ------------------------------------------------------------------
  function isNearBottom() {
    return scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < NEAR_BOTTOM_PX;
  }

  function scrollToBottom(smooth) {
    newPill.hidden = true;
    if (smooth && typeof scroller.scrollTo === 'function') {
      scroller.scrollTo({ top: scroller.scrollHeight, behavior: 'smooth' });
    } else {
      scroller.scrollTop = scroller.scrollHeight;
    }
  }

  function onScroll() {
    if (isNearBottom()) newPill.hidden = true;
  }

  // ---- composer behaviour ---------------------------------------------------------
  function onInput() {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, MAX_INPUT_PX) + 'px';
    const n = input.value.length;
    counter.hidden = n < opts.maxChars * COUNTER_FROM;
    counter.textContent = t('chat.counter', { n: n, max: opts.maxChars });
    counter.classList.toggle('is-limit', n >= opts.maxChars);
    updateSendButton();
  }

  function onKeyDown(e) {
    // Enter sends, Shift+Enter = newline. Never send while an IME (Zhuyin, Cangjie, kana...) is composing.
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    submit(input.value);
  }

  function updateSendButton() {
    sendBtn.disabled = sending || input.disabled || !input.value.trim();
    quickChips.forEach(function (chip) { chip.disabled = sending || input.disabled; });
  }

  function submit(text) {
    const body = String(text || '').trim();
    if (!body || sending || input.disabled) return;
    if (body.length > opts.maxChars) {
      ui.toast(t('chat.tooLong', { max: opts.maxChars }), { type: 'warning' });
      return;
    }
    const fromInput = body === input.value.trim();
    sending = true;
    sendBtn.textContent = t('chat.sending');
    updateSendButton();
    Promise.resolve(opts.onSend(body)).then(function () {
      if (fromInput) {
        input.value = '';
        onInput();
      }
    }).catch(function () {
      /* index.js already toasted; keep the text so the user can retry */
    }).then(function () {
      sending = false;
      sendBtn.textContent = t('chat.send');
      updateSendButton();
      // Re-focus only after typing (on phones, focusing after a quick chip would pop the keyboard).
      if (fromInput && !input.disabled) input.focus({ preventScroll: true });
    });
  }

  // ---- public setters ---------------------------------------------------------------
  function setOnline(n) {
    const known = typeof n === 'number' && n >= 0;
    onlineEl.hidden = !known;
    onlineEl.textContent = known ? t(opts.onlineKey || 'chat.online', { n: n }) : '';
  }

  function setStatus(status, info) {
    statusEl.className = 'chat-status chat-status--' + status;
    let text = '';
    if (status === 'connecting') text = t('chat.status.connecting');
    else if (status === 'live') text = t('chat.status.live');
    else if (status === 'unauthorized') text = t('chat.status.unauthorized');
    else if (status === 'offline') text = t('chat.status.offline', { s: Math.max(1, Math.round(((info && info.retryInMs) || 0) / 1000)) });
    statusEl.textContent = text;
    statusEl.hidden = !text;
  }

  /** "You are speaking as [badge]"; the badge element is spliced into the translated sentence. */
  function setRole(me, context) {
    ctx.dom.clear(roleLine);
    signedIn = !!me;
    input.disabled = !signedIn || !!blocked;
    updateSendButton();
    if (!me) {
      roleLine.appendChild(h('span', { class: 'muted' }, t('chat.loginToChat')));
      return;
    }
    const role = context ? context.role : me.account_type === 'merchant' ? 'merchant' : null;
    if (!role) {
      roleLine.appendChild(h('span', { class: 'muted' }, t('chat.speakingAsLoading')));
      return;
    }
    const parts = t('chat.speakingAs').split('{role}');
    roleLine.appendChild(document.createTextNode(parts[0] || ''));
    roleLine.appendChild(ui.roleBadge(role));
    roleLine.appendChild(document.createTextNode(parts.slice(1).join('')));
  }

  function renderMessages(data) {
    const stick = data.forceScroll || isNearBottom();
    const prevTop = scroller.scrollTop;
    const visible = data.messages;
    const seen = new Set(lastIds); // animate only messages that were not shown before
    const animate = lastIds.length > 0;
    ctx.dom.clear(listEl);
    el.dataset.state = data.loadState;

    if (!visible.length) {
      listEl.appendChild(emptyItem(data));
    } else {
      visible.forEach(function (m) { listEl.appendChild(messageItem(m, data.myId, animate && !seen.has(m.id))); });
    }

    const ids = visible.map(function (m) { return m.id; });
    const grew = ids.length && ids[ids.length - 1] !== lastIds[lastIds.length - 1];
    lastIds = ids;
    if (stick) {
      scrollToBottom(false);
    } else {
      scroller.scrollTop = prevTop;
      if (grew) newPill.hidden = false;
    }
  }

  function emptyItem(data) {
    if (data.loadState === 'loading') {
      return h('li', { class: 'chat-placeholder' }, h('span', { class: 'spinner', 'aria-hidden': 'true' }), h('span', null, t('chat.loading')));
    }
    if (data.loadState === 'error') {
      return h('li', { class: 'chat-placeholder' },
        h('span', null, t('chat.loadFailed')),
        h('button', { type: 'button', class: 'btn btn--sm', 'on:click': opts.onRetry }, t('core.retry')));
    }
    const key = data.filter && data.filter !== 'all' && data.total ? 'chat.emptyFiltered' : opts.emptyKey || 'chat.empty';
    return h('li', { class: 'chat-placeholder empty-state' }, h('span', { class: 'chat-placeholder-icon', 'aria-hidden': 'true' }, '💬'), h('span', null, t(key, { room: data.roomLabel })));
  }

  function messageItem(m, myId, isNew) {
    const user = m.user || {};
    const mine = !!myId && user.id === myId;
    const meta = [
      h('span', { class: 'chat-msg-name' }, mine ? t('chat.you') : user.display_name || '?'),
      ui.roleBadge(m.author_role),
    ];
    if (!mine && typeof m.distance_m === 'number') {
      meta.push(h('span', { class: 'chat-msg-dist' }, t('chat.distance', { dist: ctx.geo.formatDistance(m.distance_m) })));
    }
    meta.push(h('time', { class: 'chat-msg-time', datetime: m.created_at, title: ui.formatDate(m.created_at, { dateStyle: 'medium', timeStyle: 'short' }) }, ui.timeAgo(m.created_at)));
    return h('li', { class: 'chat-msg' + (mine ? ' is-mine' : '') + (isNew ? ' is-new' : ''), dataset: { id: m.id, role: m.author_role } },
      mine ? null : ui.avatar(user, 34),
      h('div', { class: 'chat-msg-main' },
        h('div', { class: 'chat-msg-meta' }, meta),
        h('div', { class: 'chat-msg-bubble' }, m.body) // text node: user content is never parsed as HTML
      )
    );
  }

  function setBlocked(text) {
    blocked = text || null;
    blockedLine.hidden = !blocked;
    blockedLine.textContent = blocked || '';
    input.disabled = !signedIn || !!blocked;
    updateSendButton();
  }

  return {
    el: el,
    setBlocked: setBlocked,
    setOnline: setOnline,
    setStatus: setStatus,
    setRole: setRole,
    renderMessages: renderMessages,
  };
}
