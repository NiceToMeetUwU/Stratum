// core/events.js — tiny pub/sub bus shared by all features.
// Standard events are listed in docs/ARCHITECTURE.md §5 (session:changed,
// position:changed, context:changed, mode:changed, map:pick, data:changed).

const handlers = new Map(); // name -> Set<fn>

/** Subscribe to an event. Returns an `off()` function. */
function on(name, fn) {
  if (!handlers.has(name)) handlers.set(name, new Set());
  handlers.get(name).add(fn);
  return function off() {
    const set = handlers.get(name);
    if (set) set.delete(fn);
  };
}

/** Subscribe for a single emission. Returns an `off()` function. */
function once(name, fn) {
  const off = on(name, function (payload) {
    off();
    fn(payload);
  });
  return off;
}

/** Emit an event. A failing handler is logged and never breaks the others. */
function emit(name, payload) {
  const set = handlers.get(name);
  if (!set) return;
  Array.from(set).forEach(function (fn) {
    try {
      fn(payload);
    } catch (err) {
      console.error('[events] handler for "' + name + '" failed', err);
    }
  });
}

export const events = { on, once, emit };
export default events;
