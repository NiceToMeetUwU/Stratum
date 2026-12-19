// features/chat/socket.js — WebSocket client for /chat/ws (docs/API.md).
//
//   const sock = createChatSocket({ url, getPosition, getRoomId, onRoom, onMessage, onPresence, onStatus, onReconnect });
//   sock.connect()        open (or re-open, e.g. after an account switch)
//   sock.sendPosition()   push the current position and room id (also sent on every (re)connect)
//   sock.joinPopup(id) · sock.leavePopup()   pop-up chat membership (re-joined after a reconnect)
//   opts.onPopupFrame(data)  popup_joined | popup_members | popup_message | popup_ended | popups_changed
//
// Reconnects with exponential backoff (1 s → 30 s, with jitter), pings every
// 25 s, and gives up on close code 4401 (no valid session).
// Status values passed to onStatus: 'idle' | 'connecting' | 'live' | 'offline' | 'unauthorized'.
// opts.onReconnect (optional) runs when the socket is live again after a drop (not after
// connect()): the server does not replay what was posted while it was down.

const PING_MS = 25000;
const BACKOFF_BASE_MS = 1000;
const BACKOFF_MAX_MS = 30000;
const CLOSE_UNAUTHORIZED = 4401;

export function createChatSocket(opts) {
  let ws = null;
  let generation = 0; // bumps on every open/close so stale socket callbacks are ignored
  let attempt = 0;
  let wanted = false; // true while we should stay connected
  let reconnectTimer = null;
  let pingTimer = null;
  let wasLive = false; // this connect() has been live before: the next open is a reconnect
  let popupId = null; // the pop-up chat to be in (re-joined on every open)

  function setStatus(status, info) {
    if (opts.onStatus) opts.onStatus(status, info || {});
  }

  function isOpen() {
    return !!ws && ws.readyState === WebSocket.OPEN;
  }

  function send(payload) {
    if (!isOpen()) return false;
    try {
      ws.send(JSON.stringify(payload));
      return true;
    } catch (err) {
      return false;
    }
  }

  function sendPosition() {
    const pos = opts.getPosition();
    if (!pos) return false;
    const frame = { type: 'position', lat: pos.lat, lng: pos.lng };
    const roomId = opts.getRoomId ? opts.getRoomId() : null;
    if (roomId) frame.room_id = roomId; // the server keeps it while we are near it
    return send(frame);
  }

  function clearTimers() {
    window.clearTimeout(reconnectTimer);
    window.clearInterval(pingTimer);
    reconnectTimer = null;
    pingTimer = null;
  }

  function closeSocket() {
    if (!ws) return;
    generation += 1; // its late events are stale now (e.g. onclose must not reconnect)
    try { ws.close(1000); } catch (err) { /* already closed */ }
    ws = null;
  }

  function handleFrame(raw) {
    let data;
    try {
      data = JSON.parse(raw);
    } catch (err) {
      return;
    }
    if (!data || typeof data !== 'object') return;
    if (data.type === 'message' && data.message && opts.onMessage) opts.onMessage(data.message);
    else if (data.type === 'presence' && opts.onPresence) opts.onPresence(data.online_count);
    else if (data.type === 'room' && data.room && opts.onRoom) opts.onRoom(data.room);
    else if (typeof data.type === 'string' && data.type.indexOf('popup') === 0 && opts.onPopupFrame) {
      if (data.type === 'popup_ended' && data.popup_id === popupId) popupId = null;
      opts.onPopupFrame(data);
    }
    // 'pong' needs no handling: the ping only keeps proxies from idling us out.
  }

  function scheduleReconnect() {
    const delay = Math.min(BACKOFF_MAX_MS, BACKOFF_BASE_MS * Math.pow(2, attempt)) + Math.floor(Math.random() * 500);
    attempt += 1;
    setStatus('offline', { retryInMs: delay });
    reconnectTimer = window.setTimeout(open, delay);
  }

  function open() {
    clearTimers();
    closeSocket();
    const url = opts.url();
    if (!url) {
      setStatus('idle');
      return;
    }
    const gen = ++generation;
    let sock;
    try {
      sock = new WebSocket(url);
    } catch (err) {
      scheduleReconnect();
      return;
    }
    ws = sock;
    setStatus('connecting');

    sock.onopen = function () {
      if (gen !== generation) return;
      attempt = 0;
      setStatus('live');
      sendPosition();
      if (popupId) send({ type: 'popup_join', popup_id: popupId });
      pingTimer = window.setInterval(function () { send({ type: 'ping' }); }, PING_MS);
      if (wasLive && opts.onReconnect) opts.onReconnect();
      wasLive = true;
    };
    sock.onmessage = function (ev) {
      if (gen === generation) handleFrame(ev.data);
    };
    sock.onclose = function (ev) {
      if (gen !== generation) return;
      ws = null;
      clearTimers();
      if (ev.code === CLOSE_UNAUTHORIZED) {
        wanted = false;
        setStatus('unauthorized');
      } else if (wanted) {
        scheduleReconnect();
      }
    };
    sock.onerror = function () { /* a close event always follows */ };
  }

  /** Retry right away (instead of waiting for the backoff) when the network/tab comes back. */
  function retrySoon() {
    if (!wanted || ws) return;
    attempt = 0;
    open();
  }

  window.addEventListener('online', retrySoon);
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible') retrySoon();
  });

  return {
    connect: function () {
      wanted = true;
      attempt = 0;
      wasLive = false; // a new session: its first open is not a reconnect
      popupId = null; // nor does it inherit the previous account's pop-up chat
      open();
    },
    sendPosition: sendPosition,
    joinPopup: function (id) {
      popupId = id;
      send({ type: 'popup_join', popup_id: id }); // if closed now, sent on the next open
    },
    leavePopup: function () {
      if (!popupId) return;
      popupId = null;
      send({ type: 'popup_leave' });
    },
  };
}
