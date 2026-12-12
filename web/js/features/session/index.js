// features/session — owned by the session feature.
// Demo login & account switching, the user position (marker + location
// simulator), and the context-based role badge (local / traveler / merchant).
//
// Files:  index.js   login + wiring
//         position.js user marker + setPosition()
//         simulator.js location simulator dock (dev tool)
//         role.js     /me/context polling + role chip in the top bar
//         account.js  avatar button + account panel (switch user, language)

import { registerSessionMessages } from './i18n.js';
import { createUserMarker } from './position.js';
import { createSimulator } from './simulator.js';
import { createRoleChip } from './role.js';
import { createAccountUI } from './account.js';

const DEFAULT_DEMO_USER = 'u_an';

/** Load /me and /me/friends into the store. */
async function loadProfile(ctx) {
  const results = await Promise.all([ctx.api.get('/me'), ctx.api.get('/me/friends')]);
  ctx.store.set({ me: results[0], friends: results[1].friends || [] });
}

async function demoLogin(ctx, userId) {
  const res = await ctx.api.post('/auth/demo-login', { user_id: userId });
  ctx.store.set({ token: res.token, me: res.user });
  await loadProfile(ctx);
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

/** Switch to another demo account and notify everyone. */
async function switchAccount(ctx, userId) {
  await demoLogin(ctx, userId);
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
  createRoleChip(ctx);
  createAccountUI(ctx, { switchAccount: function (userId) { return switchAccount(ctx, userId); } });
  createSimulator(ctx);

  ctx.events.emit('session:changed', { me: ctx.store.get().me });
}
