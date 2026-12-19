// features/session/wall.js — the sign-in wall. Everyone signs in (ARCHITECTURE §4):
// without a session the app shows only this over the map, and session.init() waits
// for it, so no feature starts (or asks the server for anything) before sign-in.
// It offers the sign-in form (username accounts) and the language switch, both from
// signin.js, and in demo mode a small "Admin sign-in" button in the bottom-right corner
// that picks a demo account. If /auth/config can't
// be read it offers a retry and nothing else (fail closed).

/**
 * Show the wall until the store has a signed-in user. signin: createSignIn(...);
 * authConfig() → Promise<{demo_login, accounts, failed?}>. Resolves once signed in.
 */
export function signInWall(ctx, signin, authConfig) {
  const h = ctx.dom.h;
  const t = ctx.t;
  return new Promise(function (resolve) {
    const body = h('div', { class: 'session-wall-body' }, h('p', { class: 'muted' }, t('core.loading')));
    const el = h('div', { class: 'session-wall', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'session-wall-title' },
      h('div', { class: 'card session-wall-card' },
        h('h1', { id: 'session-wall-title', class: 'session-wall-title' }, t('session.wall.title')),
        h('p', { class: 'session-wall-lead' }, t('session.wall.lead')),
        body,
        signin.languageSection()));
    document.body.appendChild(el);

    function done() {
      if (!ctx.store.get().me) return; // e.g. a sign-in overtaken by a newer one: stay on the wall
      el.parentNode.removeChild(el);
      resolve();
    }

    authConfig().then(function (cfg) {
      ctx.dom.clear(body);
      if (cfg.accounts || cfg.demo_login) {
        body.appendChild(signin.authForm(done, 'login', { accounts: cfg.accounts }));
      }
      if (cfg.demo_login) {
        el.classList.add('session-wall--admin'); // room for the corner button below the card
        el.appendChild(signin.adminSignIn(done));
      }
      if (!cfg.accounts && !cfg.demo_login) {
        body.appendChild(h('p', { class: 'session-wall-note' }, t(cfg.failed ? 'session.wall.offline' : 'session.wall.closed')));
        body.appendChild(h('button', {
          type: 'button',
          class: 'btn btn--primary',
          'on:click': function () { window.location.reload(); },
        }, t('session.wall.retry')));
      }
      const first = body.querySelector('input, button');
      if (first) first.focus();
    });
  });
}
