// features/chat/messages.js — in-memory list of ChatMessages (docs/API.md).
// Dedupes by id (the POST response and the WS echo carry the same message),
// keeps chronological order and caps memory use.

const MAX_MESSAGES = 200;

function byTime(a, b) {
  if (a.created_at === b.created_at) return 0;
  return a.created_at < b.created_at ? -1 : 1; // ISO strings sort chronologically
}

export function createMessageList() {
  let byId = new Map();
  let ordered = [];

  function rebuild() {
    ordered = Array.from(byId.values()).sort(byTime);
    if (ordered.length > MAX_MESSAGES) {
      ordered.slice(0, ordered.length - MAX_MESSAGES).forEach(function (m) { byId.delete(m.id); });
      ordered = ordered.slice(-MAX_MESSAGES);
    }
  }

  return {
    /** Add one message. Returns false if it was already known (duplicate). */
    add: function (message) {
      if (!message || !message.id || byId.has(message.id)) return false;
      byId.set(message.id, message);
      rebuild();
      return true;
    },
    /** Replace everything with `list` (+ `extra`, e.g. live messages that raced the fetch). */
    reset: function (list, extra) {
      byId = new Map();
      (list || []).concat(extra || []).forEach(function (m) {
        if (m && m.id && !byId.has(m.id)) byId.set(m.id, m);
      });
      rebuild();
    },
    clear: function () {
      byId = new Map();
      ordered = [];
    },
    size: function () {
      return ordered.length;
    },
    /** Every message, oldest first (the chat has no role filter: everyone talks in one thread). */
    list: function () {
      return ordered.slice();
    },
  };
}
