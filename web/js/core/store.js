// core/store.js — single app state object with change subscriptions.
//
// Shared keys (ARCHITECTURE §5): me, friends, position, context, mode,
// lang, pickingLocation, peopleScope. Feature keys use a prefix, e.g. 'discover.category'.
//
// Persistence: every key in `store.persistKeys` is mirrored to localStorage.
// A feature that wants its own key persisted should do, during init():
//     store.persistKeys.add('discover.category');
//     store.restore(['discover.category']);   // load the saved value now

const STORAGE_PREFIX = 'stratum:';
// Keys no longer used; restore() removes their saved values.
const RETIRED_KEYS = ['showStrangerCapsules']; // replaced by peopleScope

/** UI language before the user picks one: Japanese when the browser's first language is Japanese (a phone set to
 *  Japanese), otherwise English. A language picked in the account menu is saved and always wins over this. */
function initialLang() {
  try {
    const nav = window.navigator || {};
    const first = (nav.languages && nav.languages.length ? nav.languages[0] : nav.language) || '';
    return String(first).toLowerCase().indexOf('ja') === 0 ? 'ja' : 'en';
  } catch (err) {
    return 'en';
  }
}

let state = {
  me: null, // the signed-in user (UserMe) or null; the session is an HttpOnly cookie

  friends: [],
  position: null,
  context: null,
  mode: 'discover',
  lang: initialLang(), // UI language: 'en' (default), 'zh-TW' or 'ja'
  pickingLocation: false,
  // Whose trails and capsules the Footprints map shows: 'all' (you, friends and strangers'
  // public capsules nearby), 'friends' or 'me'. Set by the Footprints bar, read by capsules.
  peopleScope: 'all',
};

const subscribers = new Set();
const persistKeys = new Set(['lang', 'position', 'mode', 'peopleScope']);

function storageGet(key) {
  try {
    const raw = window.localStorage.getItem(STORAGE_PREFIX + key);
    return raw === null ? undefined : JSON.parse(raw);
  } catch (err) {
    return undefined; // corrupted value or storage disabled
  }
}

function storageSet(key, value) {
  try {
    if (value === null || value === undefined) {
      window.localStorage.removeItem(STORAGE_PREFIX + key);
    } else {
      window.localStorage.setItem(STORAGE_PREFIX + key, JSON.stringify(value));
    }
  } catch (err) {
    /* quota exceeded / private mode: ignore, state still works in memory */
  }
}

/** Returns the whole state object. Treat it as read-only; use set(). */
function get() {
  return state;
}

/** Shallow-merge `partial` into state and notify subscribers of changed keys. */
function set(partial) {
  const changed = Object.keys(partial || {}).filter(function (k) {
    return state[k] !== partial[k];
  });
  if (!changed.length) return;
  state = Object.assign({}, state, partial);
  changed.forEach(function (k) {
    if (persistKeys.has(k)) storageSet(k, state[k]);
  });
  Array.from(subscribers).forEach(function (fn) {
    try {
      fn(state, changed);
    } catch (err) {
      console.error('[store] subscriber failed', err);
    }
  });
}

/** fn(state, changedKeys) on every change. Returns unsubscribe(). */
function subscribe(fn) {
  subscribers.add(fn);
  return function unsubscribe() {
    subscribers.delete(fn);
  };
}

/** Load persisted values from localStorage (all persistKeys, or only `keys`). */
function restore(keys) {
  if (!keys) RETIRED_KEYS.forEach(function (k) { storageSet(k, null); });
  const list = keys || Array.from(persistKeys);
  const partial = {};
  list.forEach(function (k) {
    const v = storageGet(k);
    if (v !== undefined) partial[k] = v;
  });
  set(partial);
}

export const store = { get, set, subscribe, restore, persistKeys };
