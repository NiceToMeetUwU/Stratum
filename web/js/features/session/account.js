// features/session/account.js — avatar button in the top bar and the account
// panel: current user card, profile + home area + bio + friends (profile.js), the
// entries other features add with ui.addAccountItem (e.g. "My footprints", "For shop
// owners"), sign out, the demo account switcher (demo mode only; signin.js) and the
// language toggle. Signing in happens on the sign-in wall (wall.js).

import { setLang, getLang } from '../../core/i18n.js';
import { createProfileUI } from './profile.js';
import { createSignIn } from './signin.js';

const PANEL_ID = 'session-account';
// English first (default). `script` is the BCP 47 tag used to name the language in
// its own script (Intl.DisplayNames), so a reader can find it whatever the UI language.
const LANG_OPTIONS = [
  { id: 'en', script: 'en' },
  { id: 'zh-TW', script: 'zh-Hant' },
  { id: 'ja', script: 'ja' },
];

/** The language's own name ("English", Traditional Chinese in its own script), or null. */
function nativeLanguageName(tag) {
  try {
    if (typeof Intl === 'object' && typeof Intl.DisplayNames === 'function') {
      const name = new Intl.DisplayNames([tag], { type: 'language' }).of(tag);
      if (name && name !== tag) return name.charAt(0).toUpperCase() + name.slice(1);
    }
  } catch (err) {
    /* older browser: fall back to the translated name */
  }
  return null;
}

export function createAccountUI(ctx, actions) {
  const h = ctx.dom.h;
  const t = ctx.t;

  const profile = createProfileUI(ctx);
  const signin = createSignIn(ctx, actions);

  const button = h('button', {
    type: 'button',
    class: 'account-btn',
    'aria-haspopup': 'dialog',
    'aria-label': t('session.account.open'),
    'on:click': togglePanel,
  });
  const slot = ctx.dom.qs('#account-slot');
  if (slot) slot.appendChild(button);

  function renderButton() {
    ctx.dom.clear(button);
    button.appendChild(ctx.ui.avatar(ctx.store.get().me, 36));
  }

  function togglePanel() {
    if (ctx.ui.currentPanel() === PANEL_ID) ctx.ui.closePanel(PANEL_ID);
    else openPanel();
  }

  function openPanel() {
    const content = h('div', { class: 'session-account' });
    ctx.ui.openPanel({ id: PANEL_ID, title: t('session.account.title'), content: content });
    renderPanel(content);
  }

  function rerenderIfOpen(content) {
    if (ctx.ui.currentPanel() === PANEL_ID) renderPanel(content);
  }

  function renderPanel(content) {
    function rerender() { rerenderIfOpen(content); }
    ctx.dom.clear(content);
    content.appendChild(currentUserCard(rerender));
    if (ctx.store.get().me) {
      content.appendChild(profile.profileSection(rerender));
      entrySections().forEach(function (section) { content.appendChild(section); });
      content.appendChild(profile.friendsSection());
    }
    const authHost = h('div');
    const demoHost = h('div');
    content.appendChild(authHost);
    content.appendChild(demoHost);
    content.appendChild(languageSection());
    actions.authConfig().then(function (cfg) {
      // Sign out always; the email form only where real accounts exist.
      if (ctx.store.get().me || cfg.accounts) authHost.appendChild(authSection(content));
      if (cfg.demo_login) demoHost.appendChild(signin.demoSection(rerender));
    });
  }

  /** One section per group of the entries features registered (ui.addAccountItem). */
  function entrySections() {
    const groups = [];
    ctx.ui.accountItems(ctx.store.get()).forEach(function (item) {
      let group = groups.filter(function (g) { return g.title === item.group; })[0];
      if (!group) {
        group = { title: item.group, items: [] };
        groups.push(group);
      }
      group.items.push(item);
    });
    return groups.map(function (group) {
      return h('section', { class: 'session-section' },
        group.title ? h('h3', { class: 'section-title' }, group.title) : null,
        h('ul', { class: 'session-account-list' }, group.items.map(function (item) {
          return h('li', null, h('button', {
            type: 'button',
            class: 'session-account-row',
            'on:click': function () {
              ctx.ui.closePanel(PANEL_ID);
              item.onClick();
            },
          },
            h('span', { class: 'session-entry-icon', 'aria-hidden': 'true' }, item.icon),
            h('span', { class: 'session-account-name' }, item.label)));
        })));
    });
  }

  /** Signed in: sign out (accounts never switch in place). Signed out (a session that
   * ended while the app was open): the email form. */
  function authSection(content) {
    const section = h('section', { class: 'session-section session-auth' },
      h('h3', { class: 'section-title' }, t('session.auth.title')));
    if (ctx.store.get().me) {
      section.appendChild(h('div', { class: 'session-auth-actions' },
        h('button', { type: 'button', class: 'btn btn--sm', 'on:click': function (e) {
          e.target.disabled = true;
          actions.logout(); // reloads into the sign-in wall
        } }, t('session.auth.signOut'))));
    } else {
      section.appendChild(signin.authForm(function () { rerenderIfOpen(content); }, 'login'));
    }
    return section;
  }

  /** Avatar, name, account type and bio (edited in place); onDone re-renders the panel. */
  function currentUserCard(onDone) {
    const me = ctx.store.get().me;
    if (!me) return h('div', { class: 'card session-me' }, h('p', { class: 'muted' }, t('session.account.notSignedIn')));
    const typeEl = me.account_type === 'merchant'
      ? ctx.ui.roleBadge('merchant')
      : h('span', { class: 'chip' }, t('session.account.type.member'));
    return h('div', { class: 'card session-me', style: { '--avatar-color': me.color } },
      ctx.ui.avatar(me, 56),
      h('div', { class: 'session-me-info' },
        h('div', { class: 'session-me-name' }, me.display_name),
        h('div', { class: 'session-me-meta' }, typeEl), // home area: profile.js
        profile.bioControls(onDone)
      )
    );
  }

  function languageSection() {
    const current = getLang();
    return h('section', { class: 'session-section' },
      h('h3', { class: 'section-title' }, t('session.lang.title')),
      h('div', { class: 'segmented', role: 'group', 'aria-label': t('session.lang.title') }, LANG_OPTIONS.map(function (opt) {
        const active = opt.id === current;
        const translated = t('session.lang.name.' + opt.id);
        const native = nativeLanguageName(opt.script);
        return h('button', {
          type: 'button',
          class: 'segmented-btn' + (active ? ' is-active' : ''),
          'aria-pressed': active ? 'true' : 'false',
          lang: native ? opt.id : null,
          title: active ? translated : t('session.lang.switchTo', { name: translated }),
          'on:click': function () { setLang(opt.id); },
        }, native || translated);
      }))
    );
  }

  ctx.store.subscribe(function (state, changed) {
    if (changed.indexOf('me') >= 0) renderButton();
  });
  renderButton();
}
