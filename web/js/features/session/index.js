// features/session — owned by the session feature.
// Sign-in (real accounts via /auth/login + /auth/signup, demo login in development),
// account switching, the user position (marker + location simulator), and the
// context-based role badge (local / traveler / merchant).
//
// Files:  index.js   login + wiring
//         position.js user marker, setPosition(), follow mode + locate button
//         simulator.js location simulator dock (dev tool)
//         role.js     /me/context polling + role chip in the top bar
//         account.js  avatar button + account panel (switch user, language)

import { registerSessionMessages } from './i18n.js';
import { createUserMarker, createFollow } from './position.js';
import { createSimulator } from './simulator.js';
import { createRoleChip } from './role.js';
import { createAccountUI } from './account.js';

const DEFAULT_DEMO_USER = 'u_an';

// Bumped as soon as a login / account switch starts. A slower, older login that
// resolves afterwards is dropped, so the store can never end up with one account's
// token and another account's profile, and session:changed fires only for the winner.
let loginSeq = 0;

/** Load /me and /me/friends into the store (uses the stored token). */
async function loadProfile(ctx) {
  const results = await Promise.all([ctx.api.get('/me'), ctx.api.get('/me/friends')]);
  ctx.store.set({ me: results[0], friends: results[1].friends || [] });
}

/**
 * Log in as userId. The new account's friends are fetched with the new token
 * BEFORE the store changes, then token + me + friends are set in one update.
 * Resolves true when applied, false when a newer login superseded this one.
 */
async function demoLogin(ctx, userId) {
  const seq = ++loginSeq;
  const res = await ctx.api.post('/auth/demo-login', { user_id: userId });
  if (seq !== loginSeq) return false;
  const friends = await ctx.api.get('/me/friends', null, { token: res.token });
  if (seq !== loginSeq) return false;
  ctx.store.set({ token: res.token, me: res.user, friends: friends.friends || [], context: null });
  return true;
}

/**
 * Apply a {token, user} answer from /auth/login, /auth/signup or /auth/callback,
 * like demoLogin (friends fetched first, one store update). False when superseded.
 */
async function applySession(ctx, seq, res) {
  const friends = await ctx.api.get('/me/friends', null, { token: res.token });
  if (seq !== loginSeq) return false;
  ctx.store.set({ token: res.token, me: res.user, friends: friends.friends || [], context: null });
  return true;
}

function announce(ctx) {
  const me = ctx.store.get().me;
  ctx.events.emit('session:changed', { me: me });
  if (me) ctx.ui.toast(ctx.t('session.account.switched', { name: me.display_name }), { type: 'success' });
}

/** /auth/config: {demo_login, accounts}. Cached; on failure assume demo only. */
let authConfig = null;
async function loadAuthConfig(ctx) {
  if (authConfig) return authConfig;
  try {
    authConfig = await ctx.api.get('/auth/config');
  } catch (err) {
    return { demo_login: true, accounts: false };
  }
  return authConfig;
}

/**
 * Supabase sends the confirmation link back as #access_token=…&type=signup (or
 * #error=…). Trade it for our own session and remove it from the address bar.
 * Returns true when it signed someone in.
 */
async function consumeAuthRedirect(ctx) {
  const hash = window.location.hash || '';
  if (hash.indexOf('access_token=') < 0 && hash.indexOf('error=') < 0) return false;
  const params = {};
  hash.replace(/^#/, '').split('&').forEach(function (pair) {
    const i = pair.indexOf('=');
    if (i > 0) params[decodeURIComponent(pair.slice(0, i))] = decodeURIComponent(pair.slice(i + 1).replace(/\+/g, ' '));
  });
  // Never leave tokens in the URL (history, screenshots, shared links).
  window.history.replaceState(null, '', window.location.pathname + window.location.search);
  if (!params.access_token) {
    ctx.ui.toast(ctx.t('session.auth.linkFailed'), { type: 'error' });
    return false;
  }
  const seq = ++loginSeq;
  try {
    const res = await ctx.api.post('/auth/callback', { access_token: params.access_token }, { token: null });
    if (!(await applySession(ctx, seq, res))) return false;
    ctx.ui.toast(ctx.t('session.auth.confirmed'), { type: 'success' });
    return true;
  } catch (err) {
    ctx.ui.toastError(err, err.status === 401 ? ctx.t('session.auth.linkFailed') : null);
    return false;
  }
}

/**
 * Reuse the stored token if it is still valid. Otherwise sign in as the default
 * demo user when the server allows demo login (development); in production the
 * user stays signed out until they log in.
 */
async function ensureLogin(ctx) {
  if (await consumeAuthRedirect(ctx)) return;
  if (ctx.store.get().token) {
    try {
      await loadProfile(ctx);
      return;
    } catch (err) {
      // 401 = expired/unknown token (e.g. DB was reset), 404 = user gone.
      if (err.status !== 401 && err.status !== 404) throw err;
      ctx.store.set({ token: null, me: null, friends: [] });
    }
  }
  const cfg = await loadAuthConfig(ctx);
  if (cfg.demo_login) await demoLogin(ctx, DEFAULT_DEMO_USER);
}

/** Switch to another demo account and notify everyone (unless superseded). */
async function switchAccount(ctx, userId) {
  const applied = await demoLogin(ctx, userId);
  if (applied) announce(ctx);
}

/** Email + password sign-in. Rejects with the API error (shown by the form). */
async function login(ctx, email, password) {
  const seq = ++loginSeq;
  const res = await ctx.api.post('/auth/login', { email: email, password: password }, { token: null });
  if (seq !== loginSeq) return false;
  if (await applySession(ctx, seq, res)) announce(ctx);
  return true;
}

/** Create an account. Resolves 'signed_in' or 'confirm_email'. */
async function signup(ctx, email, password, displayName) {
  const seq = ++loginSeq;
  const res = await ctx.api.post('/auth/signup',
    { email: email, password: password, display_name: displayName }, { token: null });
  if (res && res.status === 'confirm_email') return 'confirm_email';
  if (seq !== loginSeq) return 'signed_in';
  if (await applySession(ctx, seq, res)) announce(ctx);
  return 'signed_in';
}

/** End this session on the server, then clear it locally. */
async function logout(ctx) {
  ++loginSeq;
  try {
    await ctx.api.post('/auth/logout', {});
  } catch (err) {
    // 401: already invalid. Anything else: still clear locally (the token expires anyway).
    if (err.status !== 401) console.error(err);
  }
  ctx.store.set({ token: null, me: null, friends: [], context: null });
  ctx.events.emit('session:changed', { me: null });
  ctx.ui.toast(ctx.t('session.auth.signedOut'), { type: 'success' });
}

export async function init(ctx) {
  registerSessionMessages();

  try {
    await ensureLogin(ctx);
  } catch (err) {
    // Keep booting: the map and simulator still work without a session.
    ctx.ui.toastError(err, ctx.t('session.loginFailed'));
  }

  createUserMarker(ctx);
  createFollow(ctx);
  createRoleChip(ctx);
  createAccountUI(ctx, {
    switchAccount: function (userId) { return switchAccount(ctx, userId); },
    login: function (email, password) { return login(ctx, email, password); },
    signup: function (email, password, name) { return signup(ctx, email, password, name); },
    logout: function () { return logout(ctx); },
    authConfig: function () { return loadAuthConfig(ctx); },
  });
  createSimulator(ctx);

  ctx.events.emit('session:changed', { me: ctx.store.get().me });
}
