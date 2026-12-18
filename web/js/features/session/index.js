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

// The session itself is an HttpOnly cookie (backend core/security.py): scripts never
// see the token. After a login the store is filled from GET /me, i.e. from whoever
// the cookie belongs to, so it always matches the session the server will use.
//
// Bumped as soon as a login / account switch starts. A slower, older login that
// resolves afterwards is dropped, and session:changed fires only for the winner.
let loginSeq = 0;

// Requests that set or clear the session cookie run one at a time, in the order the
// user acted: otherwise a slower, earlier response could land last and win (e.g. a
// sign-out deleting the cookie of the login that followed it).
let sessionRequests = Promise.resolve();
function sessionRequest(ctx, path, body) {
  const run = sessionRequests.then(function () { return ctx.api.post(path, body); });
  sessionRequests = run.catch(function () {}); // a failed request must not block the next
  return run;
}

/** Load /me and /me/friends (the cookie's account) into the store. */
async function loadProfile(ctx) {
  const results = await Promise.all([ctx.api.get('/me'), ctx.api.get('/me/friends')]);
  ctx.store.set({ me: results[0], friends: results[1].friends || [], context: null });
}

/**
 * After a login response (the server has set the new cookie): load the profile in
 * one store update. Resolves true when applied, false when a newer login superseded it.
 */
async function applySession(ctx, seq) {
  if (seq !== loginSeq) return false;
  const results = await Promise.all([ctx.api.get('/me'), ctx.api.get('/me/friends')]);
  if (seq !== loginSeq) return false;
  ctx.store.set({ me: results[0], friends: results[1].friends || [], context: null });
  return true;
}

/** Log in as demo user userId; false when superseded. */
async function demoLogin(ctx, userId) {
  const seq = ++loginSeq;
  await sessionRequest(ctx, '/auth/demo-login', { user_id: userId });
  return applySession(ctx, seq);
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
    await sessionRequest(ctx, '/auth/callback', { access_token: params.access_token });
    if (!(await applySession(ctx, seq))) return false;
    ctx.ui.toast(ctx.t('session.auth.confirmed'), { type: 'success' });
    return true;
  } catch (err) {
    ctx.ui.toastError(err, err.status === 401 ? ctx.t('session.auth.linkFailed') : null);
    return false;
  }
}

/**
 * Reuse the session cookie if it is still valid. Otherwise sign in as the default
 * demo user when the server allows demo login (demo mode); otherwise the user
 * stays signed out until they log in.
 */
async function ensureLogin(ctx) {
  forgetLegacyToken();
  if (await consumeAuthRedirect(ctx)) return;
  try {
    await loadProfile(ctx);
    return;
  } catch (err) {
    // 401 = no cookie, or an expired / unknown session; 404 = user gone.
    if (err.status !== 401 && err.status !== 404) throw err;
    ctx.store.set({ me: null, friends: [] });
  }
  const cfg = await loadAuthConfig(ctx);
  if (cfg.demo_login) await demoLogin(ctx, DEFAULT_DEMO_USER);
}

/** Older versions kept the token in localStorage; remove it (it is no longer used). */
function forgetLegacyToken() {
  try {
    window.localStorage.removeItem('stratum:token');
  } catch (err) {
    /* storage unavailable: nothing to clean up */
  }
}

/** Switch to another demo account and notify everyone (unless superseded). */
async function switchAccount(ctx, userId) {
  const applied = await demoLogin(ctx, userId);
  if (applied) announce(ctx);
}

/** Email + password sign-in. Rejects with the API error (shown by the form). */
async function login(ctx, email, password) {
  const seq = ++loginSeq;
  await sessionRequest(ctx, '/auth/login', { email: email, password: password });
  if (await applySession(ctx, seq)) announce(ctx);
  return true;
}

/** Create an account. Resolves 'signed_in' or 'confirm_email'. */
async function signup(ctx, email, password, displayName) {
  const seq = ++loginSeq;
  const res = await sessionRequest(ctx, '/auth/signup',
    { email: email, password: password, display_name: displayName });
  if (res && res.status === 'confirm_email') return 'confirm_email';
  if (await applySession(ctx, seq)) announce(ctx);
  return 'signed_in';
}

/** End this session on the server, then clear it locally. */
async function logout(ctx) {
  ++loginSeq; // a login still on its way must not apply after this
  try {
    await sessionRequest(ctx, '/auth/logout', {});
  } catch (err) {
    // Still clear locally: the session expires anyway.
    console.error(err);
  }
  // Always clear, also when a login was started meanwhile: the queue sends that login
  // only after this logout, so it applies (or fails) on top of the signed-out state.
  ctx.store.set({ me: null, friends: [], context: null });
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
