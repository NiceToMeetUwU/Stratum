// features/chat — owned by the chat feature: area chat rooms (discover mode).
//
// Files:  index.js     wiring: FAB + unread badge, panel lifecycle, events, API calls
//         view.js      panel DOM (status, message list, composer)
//         socket.js    /chat/ws client (backoff reconnect, ping, position + room updates)
//         messages.js  deduped chronological message list
//         glow.js      the 💬 button's recency glow tiers
//         popups.js    pop-up chat bubbles on the map (+ their cards)
//         popup-chat.js  the pop-up chat panel and its start form
//         i18n.js      en (default), zh-TW and ja strings ("chat." keys)
//
// Rooms: the chat is the room of the ward or municipality the user is in (docs/API.md
// "chat"). GET /chat/rooms/current names it after every move (debounced, passing the
// current room so the server keeps it near borders); signed-in users also get "room"
// frames from the WebSocket. Changing room clears the cached messages and the unread
// badge, panel open or closed.
//
// Data flow: GET /chat/rooms/{id}/messages fills the list when the panel opens and
// when the room changes while it is open; the WebSocket streams the room's new
// messages and online count; POST /chat/messages sends (with the current room). The
// POST response and the WS echo are the same message, deduped by id. After the socket
// reconnects, the list is fetched again (messages posted while it was down are never
// pushed); with the panel closed, the missed ones count as unread.
//
// Pop-up chats (docs/API.md "Pop-up chats"): signed-in users see bubbles within 5 km in
// discover mode and can join one (one at a time, over the same socket). The area chat panel
// has the "Start a pop-up chat" button (or "Open my pop-up chat" while yours is running).
//
// Recency glow: the 💬 button glows by the age of the room's latest message (glow.js
// tiers: 10 min, 3 h, 24 h), panel open or closed. The time comes from a
// GET /chat/rooms/{id}/messages?limit=1 on entering a room, an account switch and a socket
// reconnect, then from every message the list fetch, the socket or our own POST brings.
// The tier is re-evaluated every 30 s; signed out, nothing glows.
//
// Stale responses: room lookups carry state.roomSeq, message fetches state.fetchSeq and
// latest-message fetches state.latestSeq; each is bumped as soon as an input changes
// (account, position, room, panel close), so a late response for an old account /
// position / room is dropped.

import { registerChatMessages } from './i18n.js';
import { createMessageList } from './messages.js';
import { createPopupChat } from './popup-chat.js';
import { createPopupBubbles, hasEnded } from './popups.js';
import { createChatSocket } from './socket.js';
import { createChatView } from './view.js';
import { glowTier } from './glow.js';

const PANEL_ID = 'chat';
const FETCH_LIMIT = 50;
const MAX_CHARS = 500;
const ROOM_DEBOUNCE_MS = 400;
const TICK_MS = 60000; // refresh "5 min ago" labels while open
const GLOW_TICK_MS = 30000; // the button's glow fades a tier as its latest message ages
const QUICK_PROMPT_KEYS = ['chat.quick.breakfast', 'chat.quick.crowd', 'chat.quick.cafe', 'chat.quick.secret'];

export function init(ctx) {
  registerChatMessages();
  const t = ctx.t;
  const messages = createMessageList();

  const state = {
    unread: 0,
    online: null,
    room: null, // ChatRoom the user is in; null until the first lookup
    roomSeq: 0,
    loadState: 'idle', // idle | loading | ready | error
    status: 'idle',
    statusInfo: {},
    fetchSeq: 0,
    liveDuringFetch: null, // WS messages that arrived while a fetch was in flight
    cacheRoomId: null, // room the cached messages belong to; null = empty cache
    cacheEpoch: 0, // bumps whenever the cache is thrown away (account switch, room change)
    myPopup: null, // my active pop-up chat (ChatPopup), if I have one
    latestAt: null, // created_at (ms) of the room's newest known message, for the button's glow
    latestSeq: 0,
  };
  let view = null; // non-null while the panel is open
  let panel = null;
  let tickTimer = null;
  let roomTimer = null;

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
      return s.me ? ctx.api.wsUrl('/chat/ws') : null;
    },
    getPosition: function () { return ctx.store.get().position; },
    getRoomId: function () { return state.room ? state.room.id : null; },
    onRoom: setRoom,
    onMessage: onLiveMessage,
    onReconnect: catchUp,
    onPopupFrame: onPopupFrame,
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

  // ---- pop-up chats -----------------------------------------------------------------
  const popupChat = createPopupChat(ctx, {
    socket: socket,
    onEnded: function (id) {
      bubbles.remove(id);
      if (state.myPopup && state.myPopup.id === id) setMyPopup(null);
    },
    onCreated: function (popup) {
      setMyPopup(popup);
      bubbles.refresh();
    },
    onMembers: function (id, n) { bubbles.setMembers(id, n); },
  });
  const bubbles = createPopupBubbles(ctx, {
    onJoin: function (popup) { popupChat.open(popup); },
    onList: function (list) {
      const me = myId();
      const mine = list.filter(function (p) { return p.creator && p.creator.id === me; })[0];
      if (mine) setMyPopup(mine);
      else if (state.myPopup && hasEnded(state.myPopup)) setMyPopup(null);
    },
  });
  const popupButton = ctx.dom.h('button', {
    type: 'button',
    class: 'btn btn--sm chat-popup-start',
    'on:click': function () {
      // The pop-up chat (or its start form) gets "← <area> chat" back to this one.
      ctx.ui.openFrom({ label: headerTitle(), fn: openPanel }, function () {
        if (state.myPopup && !hasEnded(state.myPopup)) popupChat.open(state.myPopup);
        else popupChat.openForm();
      });
    },
  });

  function setMyPopup(popup) {
    state.myPopup = popup;
    updatePopupButton();
  }

  function updatePopupButton() {
    const mine = state.myPopup && !hasEnded(state.myPopup);
    popupButton.hidden = !ctx.store.get().me;
    popupButton.textContent = mine ? t('chat.popup.openMine') : t('chat.popup.startButton');
  }

  function onPopupFrame(data) {
    if (data.type === 'popups_changed') {
      bubbles.scheduleRefresh();
      return;
    }
    popupChat.onFrame(data);
  }

  /** Bubbles show in discover mode for signed-in users. */
  function updateBubbles() {
    const s = ctx.store.get();
    if (s.me && s.mode === 'discover') bubbles.show();
    else bubbles.hide();
  }

  // ---- helpers ------------------------------------------------------------------
  function myId() {
    const me = ctx.store.get().me;
    return me ? me.id : null;
  }

  function roomName() {
    if (!state.room) return '';
    const names = state.room.names || {};
    return names[ctx.i18n.getLang()] || names.en || '';
  }

  function headerTitle() {
    return state.room ? t('chat.roomHeader', { room: roomName() }) : t('chat.title');
  }

  function updateBadge() {
    fab.setBadge(state.unread);
    fab.el.setAttribute('aria-label', state.unread ? t('chat.fabUnread', { n: state.unread }) : t('chat.fab'));
  }

  // ---- recency glow -------------------------------------------------------------
  function updateGlow() {
    const tier = ctx.store.get().me ? glowTier(state.latestAt, Date.now()) : null;
    if (tier) fab.el.setAttribute('data-chat-glow', tier);
    else fab.el.removeAttribute('data-chat-glow');
  }

  /** A message of the current room was seen (fetched, pushed or posted). */
  function noteLatest(iso) {
    const at = Date.parse(iso);
    if (!(at > 0)) return;
    if (state.latestAt === null || at > state.latestAt) state.latestAt = at;
    updateGlow();
  }

  /** Forget the latest message time and drop an in-flight lookup (room or account changed). */
  function resetLatest() {
    state.latestSeq += 1;
    state.latestAt = null;
    updateGlow();
  }

  /** Ask for the room's newest message (one), even while the panel is closed. */
  function fetchLatest() {
    const s = ctx.store.get();
    const room = state.room;
    const seq = ++state.latestSeq;
    if (!s.me || !s.position || !room) return;
    ctx.api.get('/chat/rooms/' + encodeURIComponent(room.id) + '/messages', { lat: s.position.lat, lng: s.position.lng, limit: 1 })
      .then(function (res) {
        if (seq !== state.latestSeq) return; // account switched or room changed meanwhile
        const list = res.messages || [];
        if (list.length) noteLatest(list[list.length - 1].created_at);
      })
      .catch(function (err) {
        if (seq === state.latestSeq) console.error(err); // quiet: the glow is only a hint
      });
  }

  function render(forceScroll) {
    if (!view) return;
    view.renderMessages({
      messages: messages.list(),
      myId: myId(),
      loadState: state.loadState,
      roomLabel: roomName(),
      forceScroll: !!forceScroll,
    });
  }

  // ---- room ---------------------------------------------------------------------
  /** Look up the room for the current position (keeping the current one near borders). */
  function resolveRoom() {
    const pos = ctx.store.get().position;
    if (!pos) return;
    window.clearTimeout(roomTimer);
    const seq = ++state.roomSeq;
    const params = { lat: pos.lat, lng: pos.lng };
    if (state.room) params.current_room_id = state.room.id;
    ctx.api.get('/chat/rooms/current', params)
      .then(function (res) {
        if (seq === state.roomSeq) setRoom(res.room);
      })
      .catch(function (err) {
        if (seq !== state.roomSeq) return;
        if (view && !state.room) {
          state.loadState = 'error';
          render();
        }
        console.error(err);
      });
  }

  function scheduleRoomLookup() {
    state.roomSeq += 1; // a lookup for the previous position must not land
    window.clearTimeout(roomTimer);
    roomTimer = window.setTimeout(resolveRoom, ROOM_DEBOUNCE_MS);
  }

  /** Enter a room (from a lookup or a WebSocket "room" frame). */
  function setRoom(room) {
    if (!room || !room.id) return;
    const changed = !state.room || state.room.id !== room.id;
    state.room = room;
    if (!changed) return;
    state.roomSeq += 1; // an older lookup must not move us back
    clearCache();
    socket.sendPosition(); // tell the socket which room we are in
    fetchLatest(); // the new room's glow, panel open or closed
    if (!view) return;
    panel.setTitle(headerTitle());
    view.setOnline(null);
    fetchMessages(true); // empty cache -> renders the loading state first
  }

  // ---- messages -----------------------------------------------------------------
  /**
   * Drop any in-flight messages response (its inputs are no longer current).
   * loadState is left alone: callers start a new fetch, reset it, or (panel close)
   * rely on openPanel() fetching again.
   */
  function invalidateFetch() {
    state.fetchSeq += 1;
    state.liveDuringFetch = null;
  }

  /** Messages in `list` posted after everything cached, not by me: what a closed panel missed. */
  function countMissed(list) {
    const cached = messages.list();
    const newest = cached.length ? cached[cached.length - 1].created_at : '';
    const me = myId();
    return list.filter(function (m) {
      return m.created_at > newest && (!m.user || m.user.id !== me);
    }).length;
  }

  /** opts.countUnread: the panel is closed and the response may hold missed messages. */
  function fetchMessages(forceScroll, opts) {
    const pos = ctx.store.get().position;
    const room = state.room;
    if (!pos) return;
    if (!room) {
      state.loadState = 'loading';
      render();
      resolveRoom(); // setRoom() fetches once the room is known
      return;
    }
    const seq = ++state.fetchSeq;
    state.liveDuringFetch = [];
    if (!messages.size()) {
      state.loadState = 'loading';
      render();
    }
    ctx.api.get('/chat/rooms/' + encodeURIComponent(room.id) + '/messages', { lat: pos.lat, lng: pos.lng, limit: FETCH_LIMIT })
      .then(function (res) {
        if (seq !== state.fetchSeq) return; // superseded: newer fetch, room change, account switch or close
        const missed = opts && opts.countUnread && !view ? countMissed(res.messages) : 0;
        messages.reset(res.messages, state.liveDuringFetch);
        state.liveDuringFetch = null;
        if (res.messages.length) noteLatest(res.messages[res.messages.length - 1].created_at);
        state.cacheRoomId = room.id;
        state.online = res.online_count;
        state.loadState = 'ready';
        if (missed) {
          state.unread += missed;
          updateBadge();
        }
        if (!view) return;
        view.setOnline(state.online);
        render(forceScroll);
      })
      .catch(function (err) {
        if (seq !== state.fetchSeq) return;
        state.liveDuringFetch = null;
        state.loadState = messages.size() ? 'ready' : 'error'; // empty cache -> error + retry
        if (view) ctx.ui.toastError(err, t('chat.loadFailed')); // a closed panel's catch-up fails quietly
        render();
      });
  }

  /** Forget the cached messages and the unread badge (panel open or closed), and drop any in-flight fetch. */
  function clearCache() {
    invalidateFetch();
    messages.clear();
    state.cacheEpoch += 1;
    state.cacheRoomId = null;
    state.unread = 0;
    state.online = null; // the socket pushes a fresh presence count
    state.loadState = 'idle';
    updateBadge();
    resetLatest();
  }

  function onLiveMessage(message) {
    if (!state.room || message.room_id !== state.room.id) return; // another room (we just moved)
    if (state.liveDuringFetch) state.liveDuringFetch.push(message);
    noteLatest(message.created_at);
    if (!messages.add(message)) return; // duplicate (e.g. our own POST already added it)
    state.cacheRoomId = state.room.id;
    if (view) {
      render(message.user && message.user.id === myId());
    } else if (!message.user || message.user.id !== myId()) {
      state.unread += 1;
      updateBadge();
    }
  }

  /**
   * The socket is live again after a drop: reload what it missed. With the panel open the
   * list refreshes; closed, only a cache that exists is refreshed (opening the panel fetches
   * anyway), and the new messages count as unread.
   */
  function catchUp() {
    fetchLatest(); // messages posted while the socket was down were never pushed
    if (view) fetchMessages(false);
    else if (state.room && state.cacheRoomId === state.room.id) fetchMessages(false, { countUnread: true });
  }

  function sendMessage(body) {
    const s = ctx.store.get();
    if (!s.me || !s.position) return Promise.reject(new Error('not ready'));
    const epoch = state.cacheEpoch;
    const payload = { body: body, lat: s.position.lat, lng: s.position.lng };
    if (state.room) payload.room_id = state.room.id;
    return ctx.api.post('/chat/messages', payload)
      .then(function (res) {
        if (epoch !== state.cacheEpoch) return; // account switched / room changed meanwhile
        if (!state.room || res.message.room_id !== state.room.id) {
          resolveRoom(); // the server put it in another room: we have moved on
          return;
        }
        if (messages.add(res.message)) state.cacheRoomId = state.room.id;
        noteLatest(res.message.created_at);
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
    const newView = createChatView(ctx, {
      maxChars: MAX_CHARS,
      quickPrompts: QUICK_PROMPT_KEYS.map(function (k) { return t(k); }),
      onSend: sendMessage,
      onRetry: function () { fetchMessages(true); },
      headExtra: popupButton,
    });
    updatePopupButton();
    panel = ctx.ui.openPanel({ id: PANEL_ID, title: headerTitle(), content: newView.el, onClose: onPanelClosed });
    view = newView; // set after openPanel: it may close another panel synchronously
    ctx.events.emit('onboarding:moment', { id: 'chat' }); // first-time tip (features/onboarding)

    state.unread = 0;
    updateBadge();
    fab.setActive(true);
    view.setOnline(state.online);
    view.setStatus(state.status, state.statusInfo);
    view.setRole(s.me, s.context);
    fetchMessages(true); // shows the loading state first when nothing is cached
    render(true);
    tickTimer = window.setInterval(function () { render(false); }, TICK_MS);
  }

  function onPanelClosed() {
    view = null;
    panel = null;
    fab.setActive(false);
    window.clearInterval(tickTimer);
    invalidateFetch(); // a response arriving after close must not touch the cache
  }

  // ---- events -------------------------------------------------------------------
  ctx.events.on('session:changed', function () {
    clearCache(); // the previous account's messages, badge and in-flight fetch (the room stays)
    socket.connect(); // new session -> new socket
    popupChat.close();
    setMyPopup(null);
    bubbles.clear();
    updateBubbles();
    bubbles.refresh();
    fetchLatest(); // the room stays: no setRoom() to do it (signed out: no glow)
    if (!view) return;
    const s = ctx.store.get();
    view.setOnline(null);
    view.setRole(s.me, s.context);
    fetchMessages(true);
  });

  ctx.events.on('position:changed', function () {
    socket.sendPosition(); // signed in: the server may answer with a "room" frame
    scheduleRoomLookup(); // also for signed-out readers, who have no socket
    bubbles.scheduleRefresh();
    popupChat.onPositionChanged();
  });

  ctx.events.on('context:changed', function (payload) {
    if (!view) return;
    view.setRole(ctx.store.get().me, payload && payload.context);
  });

  ctx.events.on('mode:changed', function (payload) {
    if (payload && payload.mode !== 'discover') {
      ctx.ui.closePanel(PANEL_ID);
      popupChat.close();
    }
    updateBubbles();
  });

  // session:changed already fired before features were initialised (main.js order).
  if (ctx.store.get().me) socket.connect();
  updateBubbles();
  window.setInterval(updateGlow, GLOW_TICK_MS); // the app-long FAB lives as long as this
}
