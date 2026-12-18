// features/session — owned by the session feature.
// Demo login & account switching, the user position (marker + location
// simulator), and the context-based role badge (local / traveler / merchant).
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

/** Reuse the stored token if it is still valid, otherwise log in as u_an. */
async function ensureLogin(ctx) {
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
  await demoLogin(ctx, DEFAULT_DEMO_USER);
}

/** Switch to another demo account and notify everyone (unless superseded). */
async function switchAccount(ctx, userId) {
  const applied = await demoLogin(ctx, userId);
  if (!applied) return;
  const me = ctx.store.get().me;
  ctx.events.emit('session:changed', { me: me });
  ctx.ui.toast(ctx.t('session.account.switched', { name: me.display_name }), { type: 'success' });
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
  createAccountUI(ctx, { switchAccount: function (userId) { return switchAccount(ctx, userId); } });
  createSimulator(ctx);

  ctx.events.emit('session:changed', { me: ctx.store.get().me });
}
