// features/chat/popup-chat.js — the pop-up chat panel and the "start a pop-up chat" form
// (docs/API.md "Pop-up chats"). Pure chat-feature code: index.js wires it to the socket
// and the map bubbles.
//
//   const popupChat = createPopupChat(ctx, { socket, onEnded(id), onCreated(popup) });
//   popupChat.open(popup)        open its panel (GET /chat/popups/{id}) and join it over the WS
//   popupChat.openForm()         the start form (topic + 15 / 30 / 60 minutes, 2 or 12 hours)
//   popupChat.onFrame(data)      popup_* WebSocket frames
//   popupChat.onPositionChanged()  re-check the 1 km posting rule
//   popupChat.currentId()        the open pop-up's id, or null
//
// Stale responses: each open() bumps state.seq; a response for another pop-up (or after the
// panel closed) is dropped.

import { createMessageList } from './messages.js';
import { timeLeft } from './popups.js';
import { createChatView } from './view.js';

const PANEL_ID = 'chat-popup';
const FORM_PANEL_ID = 'chat-popup-new';
const MAX_CHARS = 500;
const TOPIC_MAX_CHARS = 40;
const POST_RADIUS_M = 1000;
const DURATIONS = [15, 30, 60, 120, 720]; // minutes (docs/API.md: duration_min)
const DEFAULT_DURATION = 30;

export function createPopupChat(ctx, opts) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const messages = createMessageList();
  const state = { popup: null, seq: 0, loadState: 'idle', members: null };
  let view = null;
  let panel = null;
  let tickTimer = null;

  function myId() {
    const me = ctx.store.get().me;
    return me ? me.id : null;
  }

  function title() {
    if (!state.popup) return t('chat.popup.title');
    const left = timeLeft(state.popup.expires_at);
    return state.popup.topic + (left ? ' · ' + t('chat.popup.timeLeft', { t: left }) : '');
  }

  function render(forceScroll) {
    if (!view) return;
    view.renderMessages({
      messages: messages.list(),
      myId: myId(),
      loadState: state.loadState,
      forceScroll: !!forceScroll,
    });
  }

  /** The 1 km rule, checked on the client too (the server has the last word: 403). */
  function updateBlocked() {
    if (!view || !state.popup) return;
    const pos = ctx.store.get().position;
    const near = !!pos && ctx.geo.distanceM(pos, state.popup) <= POST_RADIUS_M;
    view.setBlocked(near ? null : t('chat.popup.tooFar'));
  }

  // ---- panel --------------------------------------------------------------------
  function open(popup) {
    if (!popup || !popup.id) return;
    const seq = ++state.seq;
    messages.clear();
    state.popup = popup;
    state.members = typeof popup.member_count === 'number' ? popup.member_count : null;
    state.loadState = 'loading';
    const mine = popup.creator && popup.creator.id === myId();
    const closeBtn = mine ? h('button', {
      type: 'button',
      class: 'btn btn--sm btn--danger chat-popup-close',
      'on:click': closeMine,
    }, t('chat.popup.close')) : null;
    const eventLabel = popup.is_event ? h('span', { class: 'chat-popup-event-label' }, t('chat.popup.event')) : null;
    const newView = createChatView(ctx, {
      maxChars: MAX_CHARS,
      quickPrompts: [],
      credit: false,
      onlineKey: 'chat.popup.members',
      photos: true, // a message may carry a photo (JPEG, shrunk on the device)
      emptyKey: 'chat.popup.empty',
      headExtra: eventLabel || closeBtn ? h('div', { class: 'chat-popup-head-extra' }, eventLabel, closeBtn) : null,
      onSend: send,
      onRetry: function () { load(state.seq); },
    });
    panel = ctx.ui.openPanel({ id: PANEL_ID, title: title(), content: newView.el, onClose: onPanelClosed });
    view = newView;
    const s = ctx.store.get();
    view.setRole(s.me, s.context);
    view.setOnline(state.members);
    updateBlocked();
    render(true);
    opts.socket.joinPopup(popup.id);
    load(seq);
    window.clearInterval(tickTimer);
    tickTimer = window.setInterval(tick, 1000);
  }

  function load(seq) {
    const popup = state.popup;
    const pos = ctx.store.get().position;
    if (!popup || !pos) return;
    state.loadState = messages.size() ? 'ready' : 'loading';
    render();
    ctx.api.get('/chat/popups/' + encodeURIComponent(popup.id), { lat: pos.lat, lng: pos.lng })
      .then(function (res) {
        if (seq !== state.seq || !view) return;
        state.popup = res.popup;
        messages.reset(res.messages, messages.list()); // keep live ones that raced the fetch
        state.loadState = 'ready';
        if (state.members === null) state.members = res.popup.member_count;
        view.setOnline(state.members);
        panel.setTitle(title());
        updateBlocked();
        render(true);
      })
      .catch(function (err) {
        if (seq !== state.seq || !view) return;
        if (err && err.status === 404) { ended(popup.id, 'expired'); return; }
        state.loadState = messages.size() ? 'ready' : 'error';
        ctx.ui.toastError(err, t('chat.loadFailed'));
        render();
      });
  }

  function tick() {
    if (!view || !state.popup) return;
    if (!timeLeft(state.popup.expires_at)) {
      ended(state.popup.id, 'expired');
      return;
    }
    panel.setTitle(title());
  }

  function onPanelClosed() {
    view = null;
    panel = null;
    state.seq += 1;
    state.popup = null;
    window.clearInterval(tickTimer);
    opts.socket.leavePopup();
  }

  /** The pop-up is over: tell the user, close its panel, drop its bubble. */
  function ended(id, reason) {
    const open = state.popup && state.popup.id === id && view;
    if (open) {
      const mine = state.popup.creator && state.popup.creator.id === myId() && reason === 'closed';
      if (!mine) ctx.ui.toast(t('chat.popup.endedToast'), { type: 'info' });
      ctx.ui.closePanel(PANEL_ID);
    }
    opts.onEnded(id);
  }

  function send(body, photo) {
    const popup = state.popup;
    const pos = ctx.store.get().position;
    if (!popup || !pos) return Promise.reject(new Error('not ready'));
    const seq = state.seq;
    const payload = { body: body, lat: pos.lat, lng: pos.lng };
    if (photo) payload.photo = { data: photo }; // JPEG data: URL; the server strips its metadata
    return ctx.api.post('/chat/popups/' + encodeURIComponent(popup.id) + '/messages', payload)
      .then(function (res) {
        if (seq !== state.seq) return;
        if (messages.add(res.message)) render(true);
      })
      .catch(function (err) {
        if (err && err.status === 404) ended(popup.id, 'expired');
        else if (err && err.status === 403) {
          if (view) view.setBlocked(t('chat.popup.tooFar'));
          ctx.ui.toast(t('chat.popup.tooFar'), { type: 'warning' });
        } else ctx.ui.toastError(err, t(photo ? 'chat.photo.sendFailed' : 'chat.sendFailed'));
        throw err;
      });
  }

  function closeMine() {
    const popup = state.popup;
    if (!popup) return;
    ctx.ui.confirm(t('chat.popup.closeConfirm'), {
      title: t('chat.popup.closeConfirmTitle'),
      okLabel: t('chat.popup.close'),
      danger: true,
    }).then(function (ok) {
      if (!ok) return null;
      return ctx.api.del('/chat/popups/' + encodeURIComponent(popup.id))
        .then(function () { ended(popup.id, 'closed'); })
        .catch(function (err) {
          if (err && err.status === 404) ended(popup.id, 'expired');
          else ctx.ui.toastError(err);
        });
    });
  }

  // ---- WebSocket frames --------------------------------------------------------------
  function onFrame(data) {
    const current = state.popup ? state.popup.id : null;
    if (data.type === 'popup_ended') {
      ended(data.popup_id, data.reason);
      return;
    }
    if (data.type === 'popup_joined' || data.type === 'popup_members') {
      if (opts.onMembers) opts.onMembers(data.popup_id, data.member_count);
      if (data.popup_id !== current) return;
      state.members = data.member_count;
      if (view) view.setOnline(state.members);
      return;
    }
    if (data.type === 'popup_message' && data.message && data.message.popup_id === current) {
      if (!messages.add(data.message)) return;
      if (state.loadState !== 'ready') return; // the fetch in flight merges it
      render(data.message.user && data.message.user.id === myId());
    }
  }

  // ---- start form ----------------------------------------------------------------
  function openForm() {
    let duration = DEFAULT_DURATION;
    let busy = false;
    const topic = h('input', {
      type: 'text',
      class: 'input',
      maxlength: String(TOPIC_MAX_CHARS),
      required: true,
      placeholder: t('chat.popup.topicPlaceholder'),
      'aria-label': t('chat.popup.topic'),
    });
    const durationButtons = DURATIONS.map(function (min) {
      return h('button', {
        type: 'button',
        class: 'segmented-btn',
        dataset: { min: String(min) },
        'on:click': function () {
          duration = min;
          updateDurations();
        },
      }, min > 60 ? t('chat.popup.hours', { n: min / 60 }) : t('chat.popup.minutes', { n: min }));
    });
    function updateDurations() {
      durationButtons.forEach(function (b) {
        const on = Number(b.dataset.min) === duration;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
    }
    updateDurations();
    const submitBtn = h('button', { type: 'submit', class: 'btn btn--primary' }, t('chat.popup.start'));
    const form = h('form', {
      class: 'chat-popup-form',
      'on:submit': function (e) {
        e.preventDefault();
        const text = topic.value.trim();
        const pos = ctx.store.get().position;
        if (!text || busy) return;
        if (!pos) {
          ctx.ui.toast(t('chat.popup.needPosition'), { type: 'warning' });
          return;
        }
        busy = true;
        submitBtn.disabled = true;
        ctx.api.post('/chat/popups', { topic: text, duration_min: duration, lat: pos.lat, lng: pos.lng })
          .then(function (res) {
            ctx.ui.closePanel(FORM_PANEL_ID);
            if (opts.onCreated) opts.onCreated(res.popup);
            open(res.popup);
          })
          .catch(function (err) {
            ctx.ui.toastError(err, err && err.status === 409 ? t('chat.popup.alreadyOpen') : t('chat.popup.startFailed'));
          })
          .then(function () {
            busy = false;
            submitBtn.disabled = false;
          });
      },
    },
      h('p', { class: 'muted' }, t('chat.popup.formIntro')),
      h('label', { class: 'field' }, h('span', { class: 'field-label' }, t('chat.popup.topic')), topic),
      h('div', { class: 'field' },
        h('span', { class: 'field-label' }, t('chat.popup.duration')),
        h('div', { class: 'segmented', role: 'group', 'aria-label': t('chat.popup.duration') }, durationButtons)),
      h('p', { class: 'muted chat-popup-form-note' }, t('chat.popup.formPrivacy')),
      submitBtn);
    ctx.ui.openPanel({ id: FORM_PANEL_ID, title: t('chat.popup.formTitle'), content: form });
    window.setTimeout(function () { topic.focus(); }, 50);
  }

  return {
    open: open,
    openForm: openForm,
    onFrame: onFrame,
    onPositionChanged: updateBlocked,
    currentId: function () { return state.popup ? state.popup.id : null; },
    close: function () { if (view) ctx.ui.closePanel(PANEL_ID); },
  };
}
