// features/session/account.js — avatar button in the top bar and the account
// panel: current user card, demo account switcher, language toggle.

import { setLang, getLang } from '../../core/i18n.js';

const PANEL_ID = 'session-account';
// English first (default). `script` is the BCP 47 tag used to name the language in
// its own script (Intl.DisplayNames), so a reader can find it whatever the UI language.
const LANG_OPTIONS = [
  { id: 'en', script: 'en' },
  { id: 'zh-TW', script: 'zh-Hant' },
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

let demoAccounts = null; // cached /auth/demo-accounts result

export function createAccountUI(ctx, actions) {
  const h = ctx.dom.h;
  const t = ctx.t;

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

  function renderPanel(content) {
    ctx.dom.clear(content);
    content.appendChild(currentUserCard());
    const listHost = h('div', { class: 'session-accounts' }, h('p', { class: 'muted' }, t('core.loading')));
    content.appendChild(h('section', { class: 'session-section' },
      h('h3', { class: 'section-title' }, t('session.account.switchTitle')),
      h('p', { class: 'session-note' }, t('session.account.demoNote')),
      listHost
    ));
    content.appendChild(languageSection());
    loadAccounts().then(function (accounts) {
      renderAccountList(listHost, accounts, content);
    }).catch(function (err) {
      ctx.dom.clear(listHost);
      listHost.appendChild(h('p', { class: 'muted' }, t('session.account.loadFailed')));
      console.error(err);
    });
  }

  function currentUserCard() {
    const me = ctx.store.get().me;
    if (!me) return h('div', { class: 'card session-me' }, h('p', { class: 'muted' }, t('session.account.notSignedIn')));
    const typeEl = me.account_type === 'merchant'
      ? ctx.ui.roleBadge('merchant')
      : h('span', { class: 'chip' }, t('session.account.type.member'));
    return h('div', { class: 'card session-me', style: { '--avatar-color': me.color } },
      ctx.ui.avatar(me, 56),
      h('div', { class: 'session-me-info' },
        h('div', { class: 'session-me-name' }, me.display_name),
        h('div', { class: 'session-me-meta' }, typeEl, me.home_label ? h('span', { class: 'muted' }, t('session.account.home', { label: me.home_label })) : null),
        me.bio ? h('p', { class: 'session-me-bio' }, me.bio) : null
      )
    );
  }

  function loadAccounts() {
    if (demoAccounts) return Promise.resolve(demoAccounts);
    return ctx.api.get('/auth/demo-accounts').then(function (res) {
      demoAccounts = res.accounts || [];
      return demoAccounts;
    });
  }

  function renderAccountList(listHost, accounts, content) {
    ctx.dom.clear(listHost);
    const groups = [
      { key: 'session.account.members', items: accounts.filter(function (a) { return a.account_type !== 'merchant'; }) },
      { key: 'session.account.merchants', items: accounts.filter(function (a) { return a.account_type === 'merchant'; }) },
    ];
    groups.forEach(function (g) {
      if (!g.items.length) return;
      listHost.appendChild(h('h4', { class: 'session-group-title' }, t(g.key)));
      listHost.appendChild(h('ul', { class: 'session-account-list' }, g.items.map(function (u) {
        return h('li', null, accountRow(u, listHost, content));
      })));
    });
  }

  function accountRow(user, listHost, content) {
    const s = ctx.store.get();
    const isCurrent = !!(s.me && s.me.id === user.id);
    const isFriend = (s.friends || []).some(function (f) { return f.id === user.id; });
    return h('button', {
      type: 'button',
      class: 'session-account-row' + (isCurrent ? ' is-current' : ''),
      'aria-current': isCurrent ? 'true' : null,
      disabled: isCurrent,
      'on:click': function () { onSwitch(user, listHost, content); },
    },
      ctx.ui.avatar(user, 36),
      h('span', { class: 'session-account-name' }, user.display_name),
      isFriend ? h('span', { class: 'chip chip--soft' }, t('session.account.friendTag')) : null,
      isCurrent ? h('span', { class: 'chip chip--accent' }, t('session.account.currentTag')) : null
    );
  }

  function onSwitch(user, listHost, content) {
    ctx.dom.qsa('button', listHost).forEach(function (b) { b.disabled = true; });
    listHost.classList.add('is-busy');
    actions.switchAccount(user.id).then(function () {
      if (ctx.ui.currentPanel() === PANEL_ID) renderPanel(content);
    }).catch(function (err) {
      ctx.ui.toastError(err);
      if (ctx.ui.currentPanel() === PANEL_ID) renderPanel(content);
    });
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
