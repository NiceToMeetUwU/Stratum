// features/chat — owned by the chat feature: nearby group chat (discover mode).
//
// Files:  index.js     wiring: FAB + unread badge, panel lifecycle, events, API calls
//         view.js      panel DOM (status, role filter, message list, composer)
//         socket.js    /chat/ws client (backoff reconnect, ping, position updates)
//         messages.js  deduped chronological message list
//         i18n.js      zh-TW / en strings ("chat." keys)
//
// Data flow: GET /chat/nearby fills the list when the panel opens (and when the
// position changes while it is open); the WebSocket streams new messages and the
// online count; POST /chat/messages sends. The POST response and the WS echo are
// the same message, deduped by id.

import { registerChatMessages } from './i18n.js';
import { createMessageList } from './messages.js';
import { createChatSocket } from './socket.js';
import { createChatView } from './view.js';

const PANEL_ID = 'chat';
const RADIUS_M = 3000;
const FETCH_LIMIT = 50;
const MAX_CHARS = 500;
const REFETCH_DEBOUNCE_MS = 400;
const TICK_MS = 60000; // refresh "5 分鐘前" labels while open
const QUICK_PROMPT_KEYS = ['chat.quick.breakfast', 'chat.quick.crowd', 'chat.quick.cafe', 'chat.quick.secret'];

export function init(ctx) {
  registerChatMessages();
  const t = ctx.t;
  const messages = createMessageList();

  const state = {
    filter: 'all',
    unread: 0,
    online: null,
    areaLabel: null,
    loadState: 'idle', // idle | loading | ready | error
    status: 'idle',
    statusInfo: {},
    fetchSeq: 0,
    liveDuringFetch: null, // WS messages that arrived while a fetch was in flight
  };
  let view = null; // non-null while the panel is open
  let panel = null;
  let tickTimer = null;
  let refetchTimer = null;

  const fab = ctx.ui.addFab({
    id: 'chat',
    icon: '💬',
    label: t('chat.fab'),
    modes: ['discover'],
    onClick: togglePanel,
  });

  const socket = createChatSocket({
    url: function () {
      const s = ctx.store.get();
      return s.token && s.me ? ctx.api.wsUrl('/chat/ws') : null;
    },
    getPosition: function () { return ctx.store.get().position; },
    radiusM: RADIUS_M,
    onMessage: onLiveMessage,
    onPresence: function (n) {
      state.online = n;
      if (view) view.setOnline(n);
    },
    onStatus: function (status, info) {
      state.status = status;
      state.statusInfo = info;
      if (view) view.setStatus(status, info);
    },
  });

  // ---- helpers ------------------------------------------------------------------
  function myId() {
    const me = ctx.store.get().me;
    return me ? me.id : null;
  }

  function radiusLabel() {
    return ctx.geo.formatDistance(RADIUS_M);
  }

  function headerTitle() {
    return state.areaLabel
      ? t('chat.header', { radius: radiusLabel(), area: state.areaLabel })
      : t('chat.headerNoArea', { radius: radiusLabel() });
  }

  function updateBadge() {
    fab.setBadge(state.unread);
    fab.el.setAttribute('aria-label', state.unread ? t('chat.fabUnread', { n: state.unread }) : t('chat.fab'));
  }

  function render(forceScroll) {
    if (!view) return;
    view.renderMessages({
      messages: messages.list(state.filter, myId()),
      total: messages.size(),
      myId: myId(),
      filter: state.filter,
      loadState: state.loadState,
      radiusLabel: radiusLabel(),
      forceScroll: !!forceScroll,
    });
  }

  // ---- data ---------------------------------------------------------------------
  function fetchNearby(forceScroll) {
    const pos = ctx.store.get().position;
    if (!pos) return;
    const seq = ++state.fetchSeq;
    state.liveDuringFetch = [];
    if (!messages.size()) {
      state.loadState = 'loading';
      render();
    }
    ctx.api.get('/chat/nearby', { lat: pos.lat, lng: pos.lng, radius_m: RADIUS_M, limit: FETCH_LIMIT })
      .then(function (res) {
        if (seq !== state.fetchSeq) return; // superseded by a newer fetch
        messages.reset(res.messages, state.liveDuringFetch);
        state.liveDuringFetch = null;
        state.areaLabel = res.area_label;
        state.online = res.online_count;
        state.loadState = 'ready';
        if (!view) return;
        panel.setTitle(headerTitle());
        view.setOnline(state.online);
        render(forceScroll);
      })
      .catch(function (err) {
        if (seq !== state.fetchSeq) return;
        state.liveDuringFetch = null;
        state.loadState = messages.size() ? 'ready' : 'error';
        ctx.ui.toastError(err, t('chat.loadFailed'));
        render();
      });
  }

  function scheduleRefetch() {
    window.clearTimeout(refetchTimer);
    refetchTimer = window.setTimeout(function () { if (view) fetchNearby(true); }, REFETCH_DEBOUNCE_MS);
  }

  function onLiveMessage(message) {
    if (state.liveDuringFetch) state.liveDuringFetch.push(message);
    if (!messages.add(message)) return; // duplicate (e.g. our own POST already added it)
    if (view) {
      render(message.user && message.user.id === myId());
    } else if (!message.user || message.user.id !== myId()) {
      state.unread += 1;
      updateBadge();
    }
  }

  function sendMessage(body) {
    const s = ctx.store.get();
    if (!s.me || !s.position) return Promise.reject(new Error('not ready'));
    return ctx.api.post('/chat/messages', { body: body, lat: s.position.lat, lng: s.position.lng })
      .then(function (res) {
        messages.add(res.message);
        render(true);
      })
      .catch(function (err) {
        ctx.ui.toastError(err, t('chat.sendFailed'));
        throw err;
      });
  }

  // ---- panel --------------------------------------------------------------------
  function togglePanel() {
    if (view) ctx.ui.closePanel(PANEL_ID);
    else openPanel();
  }

  function openPanel() {
    const s = ctx.store.get();
    if (s.context && s.context.area_label) state.areaLabel = s.context.area_label;
    const newView = createChatView(ctx, {
      initialFilter: state.filter, // index.js owns the filter; the view only mirrors it
      maxChars: MAX_CHARS,
      quickPrompts: QUICK_PROMPT_KEYS.map(function (k) { return t(k); }),
      onSend: sendMessage,
      onFilter: function (f) {
        state.filter = f;
        render(true);
      },
      onRetry: function () { fetchNearby(true); },
    });
    panel = ctx.ui.openPanel({ id: PANEL_ID, title: headerTitle(), content: newView.el, onClose: onPanelClosed });
    view = newView; // set after openPanel: it may close another panel synchronously

    state.unread = 0;
    updateBadge();
    fab.setActive(true);
    view.setOnline(state.online);
    view.setStatus(state.status, state.statusInfo);
    view.setRole(s.me, s.context);
    fetchNearby(true); // shows the loading state first when nothing is cached
    render(true);
    tickTimer = window.setInterval(function () { render(false); }, TICK_MS);
  }

  function onPanelClosed() {
    view = null;
    panel = null;
    fab.setActive(false);
    window.clearInterval(tickTimer);
    window.clearTimeout(refetchTimer);
  }

  // ---- events -------------------------------------------------------------------
  ctx.events.on('session:changed', function () {
    messages.clear();
    state.unread = 0;
    state.online = null;
    updateBadge();
    socket.connect(); // new token → new socket
    if (!view) return;
    const s = ctx.store.get();
    view.setOnline(null);
    view.setRole(s.me, s.context);
    fetchNearby(true);
  });

  ctx.events.on('position:changed', function () {
    socket.sendPosition();
    if (view) scheduleRefetch();
  });

  ctx.events.on('context:changed', function (payload) {
    const context = payload && payload.context;
    if (context && context.area_label) state.areaLabel = context.area_label;
    if (!view) return;
    panel.setTitle(headerTitle());
    view.setRole(ctx.store.get().me, context);
  });

  ctx.events.on('mode:changed', function (payload) {
    if (payload && payload.mode !== 'discover') ctx.ui.closePanel(PANEL_ID);
  });

  ctx.events.on('data:changed', function (payload) {
    if (payload && payload.kind === 'chat' && view) fetchNearby(false);
  });

  // session:changed already fired before features were initialised (main.js order).
  if (ctx.store.get().me) socket.connect();
}
