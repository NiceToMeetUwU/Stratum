// features/chat — owned by the chat feature: nearby group chat (discover mode).
//
// Files:  index.js     wiring: FAB + unread badge, panel lifecycle, events, API calls
//         view.js      panel DOM (status, role filter, message list, composer)
//         socket.js    /chat/ws client (backoff reconnect, ping, position updates)
//         messages.js  deduped chronological message list
//         i18n.js      en (default), zh-TW and ja strings ("chat." keys)
//
// Data flow: GET /chat/nearby fills the list when the panel opens (and when the
// position changes while it is open); the WebSocket streams new messages and the
// online count; POST /chat/messages sends. The POST response and the WS echo are
// the same message, deduped by id. After the socket reconnects, the list is
// fetched again (messages posted while it was down are never pushed); with the
// panel closed, the missed ones count as unread.
//
// Area anchor: the cached messages (and the unread badge) belong to the position
// they were loaded around (state.anchor). Small moves keep them; once the user is
// more than CHAT_RESET_DISTANCE_M from the anchor, the cache and the badge are
// cleared (panel open or closed) and the list reloads (now if open, else on open).
//
// Stale responses: every /chat/nearby request carries state.fetchSeq. The seq is
// bumped as soon as an input changes (account, position, panel close, area reset),
// so a late response for the old account / area is dropped.

import { registerChatMessages } from './i18n.js';
import { createMessageList } from './messages.js';
import { createChatSocket } from './socket.js';
import { createChatView } from './view.js';

const PANEL_ID = 'chat';
const RADIUS_M = 3000;
const FETCH_LIMIT = 50;
const MAX_CHARS = 500;
const REFETCH_DEBOUNCE_MS = 400;
const TICK_MS = 60000; // refresh "5 min ago" labels while open
// Moving farther than this from where the cached messages were loaded clears them.
const CHAT_RESET_DISTANCE_M = 10000;
// A live message farther than this from the current position belongs to a previous
// area (the server had not seen our new position yet): ignore it.
const LIVE_MAX_DISTANCE_M = RADIUS_M * 2;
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
    anchor: null, // {lat, lng} the cached messages were loaded around; null = empty cache
    cacheEpoch: 0, // bumps whenever the cache is thrown away (account switch, area reset)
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
      return s.me ? ctx.api.wsUrl('/chat/ws') : null;
    },
    getPosition: function () { return ctx.store.get().position; },
    radiusM: RADIUS_M,
    onMessage: onLiveMessage,
    onReconnect: catchUp,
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
  /**
   * Drop any in-flight /chat/nearby response (its inputs are no longer current).
   * loadState is left alone: callers start a new fetch, reset it, or (panel close)
   * rely on openPanel() fetching again.
   */
  function invalidateFetch() {
    state.fetchSeq += 1;
    state.liveDuringFetch = null;
  }

  /** Messages in `list` posted after everything cached, not by me: what a closed panel missed. */
  function countMissed(list) {
    const cached = messages.list('all', null);
    const newest = cached.length ? cached[cached.length - 1].created_at : '';
    const me = myId();
    return list.filter(function (m) {
      return m.created_at > newest && (!m.user || m.user.id !== me);
    }).length;
  }

  /** opts.countUnread: the panel is closed and the response may hold missed messages. */
  function fetchNearby(forceScroll, opts) {
    const pos = ctx.store.get().position;
    if (!pos) return;
    window.clearTimeout(refetchTimer);
    const seq = ++state.fetchSeq;
    const at = { lat: pos.lat, lng: pos.lng };
    state.liveDuringFetch = [];
    if (!messages.size()) {
      state.loadState = 'loading';
      render();
    }
    ctx.api.get('/chat/nearby', { lat: at.lat, lng: at.lng, radius_m: RADIUS_M, limit: FETCH_LIMIT })
      .then(function (res) {
        if (seq !== state.fetchSeq) return; // superseded: newer fetch, move, account switch or close
        const missed = opts && opts.countUnread && !view ? countMissed(res.messages) : 0;
        messages.reset(res.messages, state.liveDuringFetch);
        state.liveDuringFetch = null;
        state.anchor = at;
        state.areaLabel = res.area_label;
        state.online = res.online_count;
        state.loadState = 'ready';
        if (missed) {
          state.unread += missed;
          updateBadge();
        }
        if (!view) return;
        panel.setTitle(headerTitle());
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

  function scheduleRefetch() {
    window.clearTimeout(refetchTimer);
    refetchTimer = window.setTimeout(function () { if (view) fetchNearby(true); }, REFETCH_DEBOUNCE_MS);
  }

  /** Forget the cached messages and the unread badge (panel open or closed), and drop any in-flight fetch. */
  function clearCache() {
    invalidateFetch();
    window.clearTimeout(refetchTimer);
    messages.clear();
    state.cacheEpoch += 1;
    state.anchor = null;
    state.unread = 0;
    state.online = null; // the socket pushes a fresh presence count
    state.loadState = 'idle';
    updateBadge();
  }

  /**
   * The user left the area the cache was loaded for: clear the cache and reload right
   * away if the panel is open (showing the loading state, never old messages).
   */
  function resetArea() {
    clearCache();
    state.areaLabel = null; // the next fetch / context:changed names the new area
    if (!view) return;
    panel.setTitle(headerTitle());
    view.setOnline(null);
    fetchNearby(true); // empty cache -> renders the loading state first
  }

  function isFromAnotherArea(message) {
    const pos = ctx.store.get().position;
    if (!pos || typeof message.lat !== 'number' || typeof message.lng !== 'number') return false;
    return ctx.geo.distanceM(pos, message) > LIVE_MAX_DISTANCE_M;
  }

  function onLiveMessage(message) {
    if (isFromAnotherArea(message)) return;
    if (state.liveDuringFetch) state.liveDuringFetch.push(message);
    if (!messages.add(message)) return; // duplicate (e.g. our own POST already added it)
    if (!state.anchor) { // first message of an empty cache: it belongs to where we are now
      const pos = ctx.store.get().position;
      if (pos) state.anchor = { lat: pos.lat, lng: pos.lng };
    }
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
    if (view) fetchNearby(false);
    else if (state.anchor) fetchNearby(false, { countUnread: true });
  }

  function sendMessage(body) {
    const s = ctx.store.get();
    if (!s.me || !s.position) return Promise.reject(new Error('not ready'));
    const epoch = state.cacheEpoch;
    return ctx.api.post('/chat/messages', { body: body, lat: s.position.lat, lng: s.position.lng })
      .then(function (res) {
        if (epoch !== state.cacheEpoch) return; // account switched / area reset meanwhile
        if (messages.add(res.message) && !state.anchor) state.anchor = { lat: s.position.lat, lng: s.position.lng };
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
    invalidateFetch(); // a response arriving after close must not touch the cache
  }

  // ---- events -------------------------------------------------------------------
  ctx.events.on('session:changed', function () {
    clearCache(); // the previous account's messages, badge and in-flight /chat/nearby
    socket.connect(); // new session -> new socket
    if (!view) return;
    const s = ctx.store.get();
    view.setOnline(null);
    view.setRole(s.me, s.context);
    fetchNearby(true);
  });

  ctx.events.on('position:changed', function () {
    socket.sendPosition();
    const pos = ctx.store.get().position;
    if (state.anchor && pos && ctx.geo.distanceM(state.anchor, pos) > CHAT_RESET_DISTANCE_M) {
      resetArea();
      return;
    }
    // Small move: keep the cache and the badge; refresh the open list (debounced),
    // dropping the response of any fetch made for the previous position.
    if (view) {
      invalidateFetch();
      scheduleRefetch();
    }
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

  // session:changed already fired before features were initialised (main.js order).
  if (ctx.store.get().me) socket.connect();
}
