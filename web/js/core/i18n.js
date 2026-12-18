// core/i18n.js — message lookup with {var} interpolation.
//   registerMessages({ en: {...}, 'zh-TW': {...}, ja: {...} })  (each feature's i18n.js)
//   t('discover.writeReview', { name: 'x' })
// English is the default language; zh-TW (Traditional Chinese) and ja (Japanese) are the secondary ones.
// Every key must exist in all three. Lookup order: current lang → en → the key itself.
// Plurals (optional): when vars.n === 1 and "<key>_one" exists, it is used.

import { store } from './store.js';

export const DEFAULT_LANG = 'en';
export const LANGS = ['en', 'zh-TW', 'ja'];

const dicts = {};

export function registerMessages(messages) {
  Object.keys(messages || {}).forEach(function (lang) {
    if (!dicts[lang]) dicts[lang] = {};
    Object.assign(dicts[lang], messages[lang]);
  });
}

export function getLang() {
  const lang = store.get().lang;
  return LANGS.indexOf(lang) >= 0 ? lang : DEFAULT_LANG;
}

/** Persist the language and reload so every feature re-renders in it. */
export function setLang(lang) {
  if (LANGS.indexOf(lang) < 0 || lang === getLang()) return;
  store.set({ lang: lang });
  window.location.reload();
}

function lookup(lang, key) {
  const d = dicts[lang];
  return d && Object.prototype.hasOwnProperty.call(d, key) ? d[key] : undefined;
}

function interpolate(msg, vars) {
  if (!vars) return msg;
  return msg.replace(/\{(\w+)\}/g, function (match, name) {
    return Object.prototype.hasOwnProperty.call(vars, name) && vars[name] !== undefined && vars[name] !== null
      ? String(vars[name])
      : match;
  });
}

export function t(key, vars) {
  const lang = getLang();
  let msg;
  if (vars && vars.n === 1) msg = lookup(lang, key + '_one');
  if (msg === undefined) msg = lookup(lang, key);
  if (msg === undefined) msg = lookup(DEFAULT_LANG, key);
  if (msg === undefined) return key;
  return interpolate(msg, vars);
}

export const i18n = { t, registerMessages, getLang, setLang, LANGS, DEFAULT_LANG };
export default i18n;
