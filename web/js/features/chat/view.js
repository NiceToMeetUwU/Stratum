// features/chat/view.js — DOM for the chat panel: status row,
// message list (auto-scroll + "new messages" pill) and the composer.
// Pure view: it never calls the API; index.js passes data in and handles actions.
//
//   const view = createChatView(ctx, { maxChars, quickPrompts, onSend(text, photo) → Promise, onRetry(),
//                                      onlineKey?, credit? (default true), headExtra? (element), emptyKey?,
//                                      photos? (default false: a 📷 button; onSend then gets the JPEG
//                                      data: URL as `photo`, or null, and text may be '') })
//   view.el · view.setOnline(n) · view.setStatus(status, info) · view.setRole(me, context)
//   view.setBlocked(text|null)   disable the composer with a reason (e.g. too far from a pop-up chat)
//   view.renderMessages({ messages, myId, loadState, roomLabel, forceScroll })
//
// Every message is shown: there is no role filter (locals, shops and travelers talk in one thread).
// A message with photo_url shows the picture (a link to the full image) above its text.

import { photoToJpeg } from './photo.js';

const NEAR_BOTTOM_PX = 80;
const COUNTER_FROM = 0.8; // show the character counter from 80% of the limit
const MAX_INPUT_PX = 120;

export function createChatView(ctx, opts) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const ui = ctx.ui;
  let sending = false;
  let lastIds = [];
  let blocked = null; // reason the composer is disabled (pop-up chats: too far), or null
  let signedIn = false;
  let photo = null; // JPEG data: URL waiting to be sent (photos: true), or null
  let photoSeq = 0; // a newer pick or a removal wins over a slower decode
  let stuck = true; // the list is scrolled to the bottom: late-loading pictures keep it there

  // ---- status row ---------------------------------------------------------------
  const onlineEl = h('span', { class: 'chat-online', hidden: true });
  const statusEl = h('span', { class: 'chat-status', 'aria-live': 'polite' });
  const head = h('div', { class: 'chat-head' },
    h('div', { class: 'chat-status-row' }, onlineEl, statusEl),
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
  const photoInput = opts.photos ? h('input', { type: 'file', accept: 'image/*', class: 'chat-photo-input', 'on:change': onPhotoPicked }) : null;
  const photoBtn = opts.photos ? h('button', {
    type: 'button',
    class: 'btn btn--ghost chat-photo-btn',
    title: t('chat.photo.add'),
    'aria-label': t('chat.photo.add'),
    'on:click': function () { photoInput.click(); },
  }, '📷') : null;
  const photoImg = h('img', { class: 'chat-photo-preview-img', alt: '' });
  const photoStatus = h('span', { class: 'chat-photo-status', 'aria-live': 'polite' });
  const photoRemove = h('button', {
    type: 'button',
    class: 'btn btn--ghost btn--sm chat-photo-remove',
    'aria-label': t('chat.photo.remove'),
    title: t('chat.photo.remove'),
    'on:click': clearPhoto,
  }, '✕');
  const photoPreview = h('div', { class: 'chat-photo-preview', hidden: true }, photoImg, photoStatus, photoRemove);
  const form = h('form', { class: 'chat-form', 'on:submit': function (e) { e.preventDefault(); submit(input.value); } },
    photoBtn, photoInput, input, sendBtn);
  const composer = h('div', { class: 'chat-composer' }, blockedLine, roleLine, quickBar, photoPreview, form, counter);

  // CC BY 4.0 credit for the area boundaries the area rooms are cut from.
  const credit = opts.credit === false ? null : h('p', { class: 'chat-credit' }, t('chat.credit'));
  const el = h('div', { class: 'chat-panel' }, head, listWrap, composer, credit);

  // ---- scrolling ------------------------------------------------------------------
  function isNearBottom() {
    return scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < NEAR_BOTTOM_PX;
  }

  function scrollToBottom(smooth) {
    newPill.hidden = true;
    stuck = true;
    if (smooth && typeof scroller.scrollTo === 'function') {
      scroller.scrollTo({ top: scroller.scrollHeight, behavior: 'smooth' });
    } else {
      scroller.scrollTop = scroller.scrollHeight;
    }
  }

  function onScroll() {
    stuck = isNearBottom();
    if (stuck) newPill.hidden = true;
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
    sendBtn.disabled = sending || input.disabled || (!input.value.trim() && !photo);
    quickChips.forEach(function (chip) { chip.disabled = sending || input.disabled; });
    if (photoBtn) photoBtn.disabled = sending || input.disabled;
  }

  // ---- photo (photos: true) -------------------------------------------------------
  function clearPhoto() {
    photoSeq += 1;
    photo = null;
    if (photoInput) photoInput.value = '';
    photoPreview.hidden = true;
    photoImg.removeAttribute('src');
    photoStatus.textContent = '';
    updateSendButton();
  }

  function onPhotoPicked() {
    const file = photoInput.files && photoInput.files[0];
    if (!file) return;
    const mySeq = ++photoSeq;
    photo = null;
    photoImg.removeAttribute('src');
    photoImg.hidden = true;
    photoStatus.textContent = t('chat.photo.preparing');
    photoPreview.hidden = false;
    updateSendButton();
    photoToJpeg(file).then(function (dataUrl) {
      if (mySeq !== photoSeq) return;
      photo = dataUrl;
      photoImg.src = dataUrl;
      photoImg.hidden = false;
      photoStatus.textContent = '';
      updateSendButton();
    }, function () {
      if (mySeq !== photoSeq) return;
      clearPhoto();
      ui.toast(t('chat.photo.unreadable'), { type: 'warning' });
    });
  }

  function submit(text) {
    const body = String(text || '').trim();
    const fromInput = body === input.value.trim();
    const sendPhoto = fromInput ? photo : null; // a quick chip sends its text only
    if ((!body && !sendPhoto) || sending || input.disabled) return;
    if (body.length > opts.maxChars) {
      ui.toast(t('chat.tooLong', { max: opts.maxChars }), { type: 'warning' });
      return;
    }
    sending = true;
    sendBtn.textContent = t('chat.sending');
    updateSendButton();
    Promise.resolve(opts.onSend(body, sendPhoto)).then(function () {
      if (fromInput) {
        input.value = '';
        if (sendPhoto && photo === sendPhoto) clearPhoto();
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
    const key = opts.emptyKey || 'chat.empty';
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
    const picture = m.photo_url ? h('a', {
      class: 'chat-msg-photo',
      href: m.photo_url,
      target: '_blank',
      rel: 'noopener noreferrer',
      title: t('chat.photo.open'),
    }, h('img', {
      src: m.photo_url,
      alt: t('chat.photo.alt', { name: mine ? t('chat.you') : user.display_name || '?' }),
      loading: 'lazy',
      'on:load': function () { if (stuck) scrollToBottom(false); },
    })) : null;
    return h('li', { class: 'chat-msg' + (mine ? ' is-mine' : '') + (isNew ? ' is-new' : ''), dataset: { id: m.id, role: m.author_role } },
      mine ? null : ui.avatar(user, 34),
      h('div', { class: 'chat-msg-main' },
        h('div', { class: 'chat-msg-meta' }, meta),
        h('div', { class: 'chat-msg-bubble' + (picture ? ' has-photo' : '') },
          picture,
          m.body ? h('span', { class: 'chat-msg-text' }, m.body) : null) // text node: user content is never parsed as HTML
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
