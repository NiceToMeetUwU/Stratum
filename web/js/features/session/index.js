// features/session — owned by the session feature.
// Sign-in (real accounts via /auth/login + /auth/signup; demo login only in demo
// mode), the user position (marker + location simulator), and the context-based role
// badge (local / traveler / merchant). Everyone signs in: without a session, init()
// shows the sign-in wall and returns only once someone is signed in, so features
// never run signed out. Signing out reloads the page into the wall.
//
// Files:  index.js   login + wiring
//         wall.js    the sign-in wall (no session = nothing else)
//         signin.js  email form + demo account list (wall and account panel)
//         position.js user marker, setPosition(), follow mode + locate button
//         simulator.js location simulator dock (developer accounts only)
//         device.js   real-GPS position of normal accounts
//         role.js     /me/context polling + role chip in the top bar
//         account.js  avatar button + account panel (switch user, language)
//         profile.js  signed-in parts of the account panel (profile, home area, friends)

import { registerSessionMessages } from './i18n.js';
import { createUserMarker, createFollow } from './position.js';
import { createSimulator } from './simulator.js';
import { createDeviceLocation } from './device.js';
import { createRoleChip } from './role.js';
import { createAccountUI } from './account.js';
import { createSignIn } from './signin.js';
import { signInWall } from './wall.js';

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

// False until init() finishes: a sign-in on the wall needs no toast or session:changed
// (init emits the first session:changed itself, after the features exist).
let booted = false;

// Whether the account the page booted with is a developer account (me.is_developer,
// ARCHITECTURE §4 "Developer accounts"): it decided between the simulator dock and
// real GPS. A later sign-in to an account with the other flag reloads the page.
let bootedAsDeveloper = false;

function isDeveloper(me) {
  return !!(me && me.is_developer);
}

function sessionRequest(ctx, path, body) {
  const run = sessionRequests.then(function () { return ctx.api.post(path, body); });
  sessionRequests = run.catch(function () {}); // a failed request must not block the next
  return run;
}

/**
 * Load /me and /me/friends (the cookie's account) in one store update, e.g. after a
 * login response set the new cookie. Resolves true when applied, false when a newer
 * login superseded it.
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
  if (!booted) return;
  const me = ctx.store.get().me;
  if (isDeveloper(me) !== bootedAsDeveloper) {
    // The tools differ (simulator or real GPS): start over with this account's set.
    window.location.reload();
    return;
  }
  ctx.events.emit('session:changed', { me: me });
  if (me) ctx.ui.toast(ctx.t('session.account.switched', { name: me.display_name }), { type: 'success' });
}

/** /auth/config: {demo_login, accounts}. Cached; on failure nothing is offered (fail closed). */
let authConfig = null;
async function loadAuthConfig(ctx) {
  if (authConfig) return authConfig;
  try {
    authConfig = await ctx.api.get('/auth/config');
  } catch (err) {
    return { demo_login: false, accounts: false, failed: true };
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
 * Reuse the session cookie if it is still valid (or trade an email-confirmation link
 * for a session). Otherwise the user stays signed out: init() shows the sign-in wall.
 */
async function ensureLogin(ctx) {
  forgetLegacyToken();
  if (await consumeAuthRedirect(ctx)) return;
  try {
    await applySession(ctx, ++loginSeq); // false: a login the user started meanwhile won
    return;
  } catch (err) {
    // 401 = no cookie, or an expired / unknown session; 404 = user gone.
    if (err.status !== 401 && err.status !== 404) throw err;
    ctx.store.set({ me: null, friends: [] });
  }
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

/** End this session on the server, then start over on the sign-in wall. */
async function logout(ctx) {
  ++loginSeq; // a login still on its way must not apply after this
  try {
    await sessionRequest(ctx, '/auth/logout', {});
  } catch (err) {
    // Reload anyway: a session the server still knows expires on its own.
    console.error(err);
  }
  // A fresh page is the only state that is surely signed out: no feature keeps
  // the previous account's data in memory.
  window.location.reload();
}

export async function init(ctx) {
  registerSessionMessages();

  const actions = {
    switchAccount: function (userId) { return switchAccount(ctx, userId); },
    login: function (email, password) { return login(ctx, email, password); },
    signup: function (email, password, name) { return signup(ctx, email, password, name); },
    logout: function () { return logout(ctx); },
    authConfig: function () { return loadAuthConfig(ctx); },
  };

  try {
    await ensureLogin(ctx);
  } catch (err) {
    ctx.ui.toastError(err, ctx.t('session.loginFailed')); // the wall offers sign-in again
  }
  if (!ctx.store.get().me) await signInWall(ctx, createSignIn(ctx, actions), actions.authConfig);

  createUserMarker(ctx);
  createFollow(ctx);
  createRoleChip(ctx);
  createAccountUI(ctx, actions);
  bootedAsDeveloper = isDeveloper(ctx.store.get().me);
  if (bootedAsDeveloper) createSimulator(ctx);
  else createDeviceLocation(ctx);

  booted = true;
  ctx.events.emit('session:changed', { me: ctx.store.get().me });
}
