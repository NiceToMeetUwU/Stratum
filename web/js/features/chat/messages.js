// features/chat/messages.js — in-memory list of ChatMessages (docs/API.md).
// Dedupes by id (the POST response and the WS echo carry the same message),
// keeps chronological order and caps memory use.

const MAX_MESSAGES = 200;

// author_role values shown by each role filter.
const FILTER_ROLES = {
  local: ['local', 'merchant'],
  traveler: ['traveler'],
};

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
    has: function (id) {
      return byId.has(id);
    },
    size: function () {
      return ordered.length;
    },
    /**
     * filter: 'all' | 'local' | 'traveler'. Partner merchants count as locals
     * (they are the product's local recommenders). The user's own messages
     * (myId) are always kept so a question never vanishes from the thread.
     */
    list: function (filter, myId) {
      if (!filter || filter === 'all') return ordered.slice();
      const roles = FILTER_ROLES[filter] || [filter];
      return ordered.filter(function (m) {
        const mine = !!myId && !!m.user && m.user.id === myId;
        return mine || roles.indexOf(m.author_role) >= 0;
      });
    },
  };
}
