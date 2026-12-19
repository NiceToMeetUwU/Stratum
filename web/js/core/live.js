// core/live.js — "something changed" pushes over WS /api/v1/live (docs/API.md "Live updates",
// ARCHITECTURE §5). Events are invalidation signals, never content: a view that gets one
// refetches through the REST API, which applies every visibility rule.
//
//   const off = ctx.live.subscribe('place:' + id, function (event) { ... });  // while a view is open
//   const off2 = ctx.live.onNearby(function (event) { ... });  // changes near store.position
//   off(); off2();
//
// Both handlers also receive {kind: 'resync'} after the socket comes back from a drop
// (the server does not replay what was published while it was down): refetch then.
// One socket for the whole app: it is open while someone is signed in (store.me), sends
// the subscribed topics and a coarse position (3 decimals, ~100 m) on every (re)connect,
// reconnects with backoff (1 s → 30 s), pings every 25 s and stops on 4401 (signed out)
// until the next session:changed.

import { store } from './store.js';
import { events } from './events.js';
import { api } from './api.js';

const PING_MS = 25000;
const BACKOFF_BASE_MS = 1000;
const BACKOFF_MAX_MS = 30000;
const CLOSE_UNAUTHORIZED = 4401;

const topicHandlers = new Map(); // topic -> Set<handler>
const nearbyHandlers = new Set();
let ws = null;
let generation = 0;  // bumps on every (re)open/close: stale socket callbacks are ignored
let attempt = 0;
let wasLive = false; // this session has been connected before: the next open is a resync
let reconnectTimer = null;
let pingTimer = null;
let lastSentPos = null;

function isOpen() {
  return !!ws && ws.readyState === WebSocket.OPEN;
}

function send(payload) {
  if (!isOpen()) return;
  try { ws.send(JSON.stringify(payload)); } catch (err) { /* reconnect handles it */ }
}

function sendTopics() {
  send({ type: 'subscribe', topics: Array.from(topicHandlers.keys()) });
}

function coarse(n) {
  return Math.round(n * 1000) / 1000;
}

function sendPosition(force) {
  const pos = store.get().position;
  if (!pos) return;
  const p = { lat: coarse(pos.lat), lng: coarse(pos.lng) };
  if (!force && lastSentPos && lastSentPos.lat === p.lat && lastSentPos.lng === p.lng) return;
  lastSentPos = p;
  send({ type: 'position', lat: p.lat, lng: p.lng });
}

function deliver(handlers, event) {
  Array.from(handlers).forEach(function (fn) {
    try { fn(event); } catch (err) { console.error('live handler failed', err); }
  });
}

function onFrame(text) {
  let data = null;
  try { data = JSON.parse(text); } catch (err) { return; }
  if (!data || data.type !== 'event' || !data.event) return;
  if (data.topic) {
    const set = topicHandlers.get(data.topic);
    if (set) deliver(set, data.event);
  } else {
    deliver(nearbyHandlers, data.event);
  }
}

function resyncAll() {
  const event = { kind: 'resync' };
  topicHandlers.forEach(function (set) { deliver(set, event); });
  deliver(nearbyHandlers, event);
}

function clearTimers() {
  window.clearTimeout(reconnectTimer);
  window.clearInterval(pingTimer);
  reconnectTimer = null;
  pingTimer = null;
}

function close() {
  generation += 1;
  clearTimers();
  if (ws) {
    try { ws.close(); } catch (err) { /* ignore */ }
  }
  ws = null;
}

function open() {
  close();
  if (!store.get().me || typeof WebSocket === 'undefined') return;
  const gen = generation;
  let socket;
  try {
    socket = new WebSocket(api.wsUrl('/live'));
  } catch (err) {
    scheduleReconnect(gen);
    return;
  }
  ws = socket;
  socket.onopen = function () {
    if (gen !== generation) return;
    attempt = 0;
    lastSentPos = null;
    sendTopics();
    sendPosition(true);
    pingTimer = window.setInterval(function () { send({ type: 'ping' }); }, PING_MS);
    if (wasLive) resyncAll();
    wasLive = true;
  };
  socket.onmessage = function (e) {
    if (gen === generation) onFrame(e.data);
  };
  socket.onclose = function (e) {
    if (gen !== generation) return;
    clearTimers();
    ws = null;
    if (e.code === CLOSE_UNAUTHORIZED) return; // signed out: wait for session:changed
    scheduleReconnect(gen);
  };
}

function scheduleReconnect(gen) {
  if (gen !== generation) return;
  const delay = Math.min(BACKOFF_MAX_MS, BACKOFF_BASE_MS * Math.pow(2, attempt));
  attempt += 1;
  reconnectTimer = window.setTimeout(function () {
    if (gen === generation) open();
  }, delay * (0.75 + Math.random() * 0.5));
}

function subscribe(topic, handler) {
  let set = topicHandlers.get(topic);
  const isNew = !set;
  if (!set) {
    set = new Set();
    topicHandlers.set(topic, set);
  }
  set.add(handler);
  if (isNew) sendTopics();
  return function unsubscribe() {
    const current = topicHandlers.get(topic);
    if (!current) return;
    current.delete(handler);
    if (!current.size) {
      topicHandlers.delete(topic);
      sendTopics();
    }
  };
}

function onNearby(handler) {
  nearbyHandlers.add(handler);
  return function off() { nearbyHandlers.delete(handler); };
}

/** Start following the session: called once by main.js after session.init(). */
function start() {
  events.on('session:changed', function () {
    wasLive = false; // a new account starts fresh: its views load anyway
    attempt = 0;
    open();
  });
  store.subscribe(function (state, changed) {
    if (changed.indexOf('position') >= 0) sendPosition(false);
  });
  open();
}

export const live = { subscribe: subscribe, onNearby: onNearby, start: start };
